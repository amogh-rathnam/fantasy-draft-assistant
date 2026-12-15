"""Roster-aware recommendation scoring."""

FLEX_POS = frozenset({"RB", "WR", "TE"})

AGE_TILT = {
    "RB": [(23, 1.06), (25, 1.00), (26, 0.95), (27, 0.88), (28, 0.80), (99, 0.70)],
    "WR": [(24, 1.06), (26, 1.01), (28, 0.97), (30, 0.90), (99, 0.80)],
    "TE": [(25, 1.04), (29, 1.00), (31, 0.94), (99, 0.86)],
    "QB": [(26, 1.04), (31, 1.00), (33, 0.95), (99, 0.86)],
}

def age_tilt(pos, age):
    if age is None or pos not in AGE_TILT:
        return 1.0, None
    for cutoff, mult in AGE_TILT[pos]:
        if age <= cutoff:
            note = None
            if mult >= 1.05:
                note = f"young building block ({age})"
            elif mult <= 0.85:
                note = f"aging — short dynasty window ({age})"
            return mult, note
    return 1.0, None

def positional_tiers(avail):
    """Available players grouped by position, sorted by value (for cliffs)."""
    t = {}
    for p in avail:
        t.setdefault(p["pos"], []).append(p)
    for pos in t:
        t[pos].sort(key=lambda x: x["value"], reverse=True)
    return t

def score_player(p, ctx, rules):
    """Return (score, reasons[]) — market value * researched strategy tilts."""
    starters = rules.starters
    pos, age, v = p["pos"], p.get("age"), p["value"]
    by_pos, n = ctx["by_pos"], ctx["needs"]
    tiers = ctx["tiers"]
    my_round = ctx["my_round"]
    picks_away = ctx["picks_away"] or 0
    have = by_pos.get(pos, 0)
    mult = 1.0
    reasons = []

    # 1) ROSTER NEED — the lever market value doesn't have ---------------------
    if pos in starters and have < starters[pos]:
        deficit = starters[pos] - have
        mult *= 1 + 0.10 * deficit
        reasons.append(f"fills {pos} need ({have}/{starters[pos]} started)")
    if pos in FLEX_POS and n["FLEX_OPEN"] > 0 and have >= starters.get(pos, 0):
        mult *= 1 + 0.04 * n["FLEX_OPEN"]

    # 2) QB TIMING (1QB) — wait, but don't end up with none -------------------
    if pos == "QB" and rules.quarterbacks == 1:
        if have >= 1:
            mult *= 0.40                      # never stack QB in 1QB early
            reasons.append("already have your QB — fade")
        else:
            qbs = tiers.get("QB", [])
            top_left = qbs.index(p) if p in qbs else 99   # how many QBs ahead
            if my_round <= 5:
                mult *= 0.80                  # don't reach early; QB pool is deep
                reasons.append("1QB — fine to wait on QB")
            elif my_round >= 10:
                mult *= 1.15                  # late: secure a starter
                reasons.append("get your QB before you're left out")
            # scarcity: if few startable QBs left & you wait a while, nudge up
            if top_left <= 1 and picks_away >= rules.teams:
                mult *= 1.12
                reasons.append("QB tier thinning before your next pick")

    # 3) TE: ELITE OR PUNT ----------------------------------------------------
    if pos == "TE":
        tes = tiers.get("TE", [])
        idx = tes.index(p) if p in tes else 99
        te3 = tes[2]["value"] if len(tes) > 2 else 0
        elite = idx <= 1 and v >= 1.20 * te3   # clear gap to TE3 = real edge
        if have >= 1:
            mult *= 0.55                       # don't stack TE
        elif elite and n.get("TE", 0) > 0:
            mult *= 1.12
            reasons.append("elite TE — weekly positional edge")
        elif 2 <= idx <= 8:
            mult *= 0.82                        # the muddy middle: punt it
            reasons.append("muddy-middle TE — value better elsewhere")

    # 4) AGE / YOUTH ----------------------------------------------------------
    am, anote = age_tilt(pos, age) if rules.dynasty else (1.0, None)
    mult *= am
    if anote:
        reasons.append(anote)

    # 5) TIER CLIFF vs YOUR PICK CADENCE -------------------------------------
    # If this is a needed position and the player is the last before a real
    # value cliff AND you won't pick again for a while, grab him now.
    same = tiers.get(pos, [])
    idx = same.index(p) if p in same else 99
    if idx + 1 < len(same):
        nxt = same[idx + 1]["value"]
        gap = (v - nxt) / v if v else 0
        needed = (pos in starters and have < starters[pos]) or \
                 (pos in FLEX_POS and n["FLEX_OPEN"] > 0)
        if gap >= 0.10 and needed and picks_away >= rules.teams - 2:
            mult *= 1.10
            reasons.append(f"last of his tier — {int(gap*100)}% cliff after him, "
                           f"you wait {picks_away} picks")

    # 6) LATE-ROUND UPSIDE: skew young when filling the bench ------------------
    if rules.dynasty and my_round >= 11 and age is not None and age <= 23:
        mult *= 1.05

    return v * mult, reasons

def recommend(avail, ctx, rules, topn=6):
    tiers = positional_tiers(avail)
    ctx = dict(ctx, tiers=tiers)
    scored = []
    for p in avail:
        s, why = score_player(p, ctx, rules)
        scored.append(dict(p, score=s, why=why))
    scored.sort(key=lambda x: (-x["score"], x["rank"], x["norm"]))
    return scored[:topn]
