#!/usr/bin/env python3
"""Live Sleeper snake draft tracker with roster-aware FantasyCalc rankings."""
import json
import os
import sys
import time
import argparse
import urllib.request
import unicodedata

# ---------------------------------------------------------------- league config
LEAGUE_ID = None
DRAFT_ID = None
MY_USER_ID = "demo-manager"
MY_SLOT   = 3
TEAMS     = 12
ROUNDS    = 21

# FantasyCalc value-board format (auto-detected from the draft/league)
FC_DYNASTY = True
FC_QBS = 1              # 1 = 1QB, 2 = superflex
FC_PPR = 1

# starting lineup requirements (what you MUST fill to ice a lineup)
STARTERS = {"QB": 1, "RB": 2, "WR": 3, "TE": 1}
FLEX_SLOTS = 2          # filled by RB/WR/TE
FLEX_POS = {"RB", "WR", "TE"}

# slot -> display name (from league draft_order)
SLOT_NAMES = {}

def fc_url():
    return ("https://api.fantasycalc.com/values/current"
            f"?isDynasty={str(FC_DYNASTY).lower()}&numQbs={FC_QBS}"
            f"&numTeams={TEAMS}&ppr={FC_PPR}")

def picks_url():
    return f"https://api.sleeper.app/v1/draft/{DRAFT_ID}/picks"

# ---------------------------------------------------------------- ansi colors
class C:
    R = "\033[0m"; B = "\033[1m"; DIM = "\033[2m"
    GRN = "\033[32m"; YEL = "\033[33m"; CYN = "\033[36m"
    RED = "\033[31m"; MAG = "\033[35m"; BLU = "\033[34m"
    BGGRN = "\033[42;30m"; BGYEL = "\033[43;30m"

POS_COLOR = {"QB": C.MAG, "RB": C.GRN, "WR": C.CYN, "TE": C.YEL, "PICK": C.DIM}

# ---------------------------------------------------------------- http helpers
def get_json(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "draft-assistant"})
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.load(r)
        except Exception as e:
            if i == tries - 1:
                raise
            time.sleep(1.5)

def normalize(name):
    """Normalize a player name for matching across sources."""
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    name = name.lower()
    for junk in [" jr", " sr", " ii", " iii", " iv", " v.", ".", "'", "-", "  "]:
        name = name.replace(junk, " " if junk == "-" else "")
    return " ".join(name.split())

# ---------------------------------------------------------------- data fetch
_AGE = None
def load_ages():
    """norm-name -> age, from the cached Sleeper players DB (best effort)."""
    global _AGE
    if _AGE is not None:
        return _AGE
    _AGE = {}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "players_nfl.json")
    try:
        players = json.load(open(path))
        for p in players.values():
            fn = p.get("first_name") or ""
            ln = p.get("last_name") or ""
            if fn or ln:
                _AGE.setdefault(normalize(f"{fn} {ln}"), p.get("age"))
    except Exception:
        pass
    return _AGE

def fetch_board():
    """Return list of {name,pos,team,value,rank,age} sorted by dynasty value."""
    raw = get_json(fc_url())
    ages = load_ages()
    board = []
    for p in raw:
        pl = p["player"]
        pos = pl.get("position", "?")
        if pos == "PICK":      # can't draft rookie picks in a startup player draft
            continue
        norm = normalize(pl["name"])
        board.append({
            "name": pl["name"],
            "norm": norm,
            "pos": pos,
            "team": pl.get("maybeTeam") or "FA",
            "value": p["value"],
            "rank": p["overallRank"],
            "age": ages.get(norm),
        })
    return board

def fetch_picks():
    return get_json(picks_url())

def resolve_user_id(user):
    """Accept a Sleeper username OR a numeric user_id; return the user_id."""
    if str(user).isdigit():
        return str(user)
    u = get_json(f"https://api.sleeper.app/v1/user/{user}")
    if not u or "user_id" not in u:
        raise SystemExit(f"Could not resolve Sleeper username '{user}'")
    return u["user_id"]

def configure_from_draft(draft_id, user):
    """Auto-configure all globals from ANY draft_id (real league or mock draft).

    Reads teams/rounds/draft_order from the live Sleeper draft object, finds
    YOUR slot from your user_id, detects 1QB-vs-superflex + PPR from the league
    (when the draft is attached to one), and resolves opponent display names.
    """
    global DRAFT_ID, LEAGUE_ID, MY_USER_ID, MY_SLOT, TEAMS, ROUNDS
    global FC_QBS, FC_PPR, FC_DYNASTY, SLOT_NAMES
    DRAFT_ID = str(draft_id)
    MY_USER_ID = resolve_user_id(user)

    draft = get_json(f"https://api.sleeper.app/v1/draft/{DRAFT_ID}")
    if not draft or "draft_id" not in draft:
        raise SystemExit(f"Draft {DRAFT_ID} not found on Sleeper.")
    s = draft.get("settings", {}) or {}
    TEAMS = s.get("teams", TEAMS)
    ROUNDS = s.get("rounds", ROUNDS)
    order = draft.get("draft_order") or {}      # {user_id: slot}
    if MY_USER_ID not in order:
        raise SystemExit("This Sleeper user has no assigned slot in the draft.")
    MY_SLOT = order[MY_USER_ID]
    if draft.get("type") != "snake":
        raise SystemExit("This assistant supports snake drafts.")

    # detect format: superflex + scoring from the parent league if present
    LEAGUE_ID = draft.get("league_id")
    scoring = (draft.get("metadata") or {}).get("scoring_type", "")
    FC_DYNASTY = "dynasty" in scoring.lower()
    FC_QBS = 2 if int(s.get("slots_super_flex", 0)) > 0 else 1
    if LEAGUE_ID:
        try:
            lg = get_json(f"https://api.sleeper.app/v1/league/{LEAGUE_ID}")
            rp = lg.get("roster_positions", []) if lg else []
            if "SUPER_FLEX" in rp:
                FC_QBS = 2
            rec_pt = (lg.get("scoring_settings", {}) or {}).get("rec", 1)
            FC_PPR = 1 if rec_pt >= 0.75 else (0.5 if rec_pt >= 0.25 else 0)
            league_type = (lg.get("settings", {}) or {}).get("type")
            if league_type is not None:
                FC_DYNASTY = league_type == 2
        except Exception:
            pass

    # build slot -> display name (best effort; mock drafts may lack names)
    names = {}
    try:
        if LEAGUE_ID:
            for u in get_json(f"https://api.sleeper.app/v1/league/{LEAGUE_ID}/users") or []:
                uid = u["user_id"]
                if uid in order:
                    names[order[uid]] = u.get("display_name", f"slot {order[uid]}")
    except Exception:
        pass
    for uid, slot in order.items():       # fill any gaps via per-user lookup
        if slot not in names:
            try:
                uu = get_json(f"https://api.sleeper.app/v1/user/{uid}")
                names[slot] = (uu or {}).get("display_name", f"slot {slot}")
            except Exception:
                names[slot] = f"slot {slot}"
    if MY_SLOT in names:
        names[MY_SLOT] = f"{names[MY_SLOT]} (YOU)"
    SLOT_NAMES = names

# ---------------------------------------------------------------- draft math
def overall_for(slot, rnd):
    """Overall pick number for a slot in a given snake round (1-indexed)."""
    if rnd % 2 == 1:
        return (rnd - 1) * TEAMS + slot
    return (rnd - 1) * TEAMS + (TEAMS - slot + 1)

def my_pick_overalls():
    return [overall_for(MY_SLOT, r) for r in range(1, ROUNDS + 1)]

def slot_on_clock(overall):
    """Which slot is on the clock for a given overall pick number (snake)."""
    rnd = (overall - 1) // TEAMS + 1
    idx = (overall - 1) % TEAMS
    return idx + 1 if rnd % 2 == 1 else TEAMS - idx

# ---------------------------------------------------------------- roster logic
def roster_from_picks(picks):
    """Return {'YOU': [players], slot: count...} and your position counts."""
    mine = []
    by_pos = {}
    for pk in picks:
        meta = pk.get("metadata") or {}
        nm = f"{meta.get('first_name','')} {meta.get('last_name','')}".strip()
        pos = (meta.get("position") or "?").upper()
        if pk.get("picked_by") == MY_USER_ID or pk.get("draft_slot") == MY_SLOT:
            mine.append({"name": nm, "pos": pos, "round": pk.get("round")})
            by_pos[pos] = by_pos.get(pos, 0) + 1
    return mine, by_pos

def needs(by_pos):
    """How many more of each starting position still unfilled (incl. flex pressure)."""
    out = {}
    for pos, req in STARTERS.items():
        out[pos] = max(0, req - by_pos.get(pos, 0))
    # flex pressure: surplus skill players that can fill 2 flex
    surplus = sum(max(0, by_pos.get(p, 0) - STARTERS.get(p, 0)) for p in FLEX_POS)
    out["FLEX_OPEN"] = max(0, FLEX_SLOTS - surplus)
    return out

def need_weight(pos, by_pos, n):
    """Multiplier on raw value to nudge toward positions you still must start."""
    have = by_pos.get(pos, 0)
    w = 1.0
    # Strong boost if you haven't met the hard starter requirement
    if pos in STARTERS and have < STARTERS[pos]:
        w += 0.18 * (STARTERS[pos] - have)
    # Flex positions stay useful while flex slots are open
    if pos in FLEX_POS and n["FLEX_OPEN"] > 0:
        w += 0.05 * n["FLEX_OPEN"]
    # QB in 1QB: only need one; crush value of a 2nd/3rd QB so you don't over-draft
    if pos == "QB":
        if have >= 1:
            w -= 0.55
        if have >= 2:
            w -= 0.30
    # TE: only need one starter; soften a 2nd unless elite (handled by raw value)
    if pos == "TE" and have >= 1:
        w -= 0.30
    return max(0.2, w)

# ---------------------------------------------------------------- STRATEGY ENGINE
# Encodes researched dynasty-startup principles (1QB, 3WR+2FLEX, PPR) on TOP of
# the live market value. Market already prices talent+age; these tilts add what
# the market CAN'T know: your roster, that it's 1QB, and your pick cadence.
# Sources: FantasyPros/FantasyLife/DraftSharks/CBS 2026 dynasty startup guides.

# Dynasty age curves (mild; market already bakes in most age value). Position-
# specific because RBs fall off a cliff while WRs/QBs age gracefully.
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

def score_player(p, ctx):
    """Return (score, reasons[]) — market value * researched strategy tilts."""
    pos, age, v = p["pos"], p.get("age"), p["value"]
    by_pos, n = ctx["by_pos"], ctx["needs"]
    tiers = ctx["tiers"]
    my_round = ctx["my_round"]
    picks_away = ctx["picks_away"] or 0
    have = by_pos.get(pos, 0)
    mult = 1.0
    reasons = []

    # 1) ROSTER NEED — the lever market value doesn't have ---------------------
    if pos in STARTERS and have < STARTERS[pos]:
        deficit = STARTERS[pos] - have
        mult *= 1 + 0.10 * deficit
        reasons.append(f"fills {pos} need ({have}/{STARTERS[pos]} started)")
    if pos in FLEX_POS and n["FLEX_OPEN"] > 0 and have >= STARTERS.get(pos, 0):
        mult *= 1 + 0.04 * n["FLEX_OPEN"]

    # 2) QB TIMING (1QB) — wait, but don't end up with none -------------------
    if pos == "QB" and FC_QBS == 1:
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
            if top_left <= 1 and picks_away >= TEAMS:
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
        elif elite and n["TE"] > 0:
            mult *= 1.12
            reasons.append("elite TE — weekly positional edge")
        elif 2 <= idx <= 8:
            mult *= 0.82                        # the muddy middle: punt it
            reasons.append("muddy-middle TE — value better elsewhere")

    # 4) AGE / YOUTH ----------------------------------------------------------
    am, anote = age_tilt(pos, age)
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
        needed = (pos in STARTERS and have < STARTERS[pos]) or \
                 (pos in FLEX_POS and n["FLEX_OPEN"] > 0)
        if gap >= 0.10 and needed and picks_away >= TEAMS - 2:
            mult *= 1.10
            reasons.append(f"last of his tier — {int(gap*100)}% cliff after him, "
                           f"you wait {picks_away} picks")

    # 6) LATE-ROUND UPSIDE: skew young when filling the bench ------------------
    if my_round >= 11 and age is not None and age <= 23:
        mult *= 1.05

    return v * mult, reasons

def recommend(avail, ctx, topn=6):
    tiers = positional_tiers(avail)
    ctx = dict(ctx, tiers=tiers)
    scored = []
    for p in avail:
        s, why = score_player(p, ctx)
        scored.append(dict(p, score=s, why=why))
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:topn]

# ---------------------------------------------------------------- rendering
def bar(label, val, maxval, width=22, color=C.CYN):
    filled = int(round(width * val / maxval)) if maxval else 0
    return f"{label} {color}{'█'*filled}{C.DIM}{'·'*(width-filled)}{C.R} {val}"

def render(board, picks):
    drafted = {normalize(f"{(pk.get('metadata') or {}).get('first_name','')} "
                         f"{(pk.get('metadata') or {}).get('last_name','')}".strip())
               for pk in picks}
    avail = [p for p in board if p["norm"] not in drafted]

    total_picks = len(picks)
    next_overall = total_picks + 1
    on_clock = slot_on_clock(next_overall) if next_overall <= TEAMS * ROUNDS else None

    my_picks = my_pick_overalls()
    my_next = next((o for o in my_picks if o >= next_overall), None)
    picks_away = (my_next - next_overall) if my_next else None
    its_my_turn = (on_clock == MY_SLOT)

    mine, by_pos = roster_from_picks(picks)
    n = needs(by_pos)

    out = []
    out.append(f"{C.B}{'='*72}{C.R}")
    out.append(f"{C.B}  FANTASY DRAFT ASSISTANT{C.R}   "
               f"{C.DIM}pick {next_overall}/{TEAMS*ROUNDS}{C.R}")
    out.append(f"{C.B}{'='*72}{C.R}")

    # status line
    if next_overall > TEAMS * ROUNDS:
        out.append(f"{C.GRN}Draft complete.{C.R}")
    elif its_my_turn:
        out.append(f"{C.BGGRN} ★ YOU ARE ON THE CLOCK — overall pick {next_overall} ★ {C.R}")
    else:
        who = SLOT_NAMES.get(on_clock, f"slot {on_clock}")
        away = f"{picks_away} pick(s) until your turn" if picks_away is not None else "no more picks"
        out.append(f"On the clock: {C.YEL}{who}{C.R}    "
                   f"{C.B}{away}{C.R}   {C.DIM}(your next: overall {my_next}){C.R}")

    # your roster
    out.append(f"\n{C.B}YOUR ROSTER ({len(mine)}):{C.R}")
    if mine:
        line = "  " + "  ".join(
            f"{POS_COLOR.get(p['pos'], '')}{p['pos']}{C.R}:{p['name']}" for p in mine)
        out.append(line)
    else:
        out.append(f"  {C.DIM}(none yet){C.R}")
    nd = (f"  Still need to START:  "
          f"QB {n['QB']}  RB {n['RB']}  WR {n['WR']}  TE {n['TE']}  "
          f"FLEX {n['FLEX_OPEN']}")
    out.append(f"{C.DIM}{nd}{C.R}")

    # recommendation (research-backed strategy engine)
    my_round = ((my_next - 1) // TEAMS + 1) if my_next else ROUNDS
    ctx = {"by_pos": by_pos, "needs": n, "my_round": my_round,
           "picks_away": picks_away}
    rec = recommend(avail, ctx, topn=6)

    out.append(f"\n{C.B}{C.GRN}>>> RECOMMENDED (strategy-weighted) <<<{C.R}")
    for i, p in enumerate(rec, 1):
        star = f"{C.BGYEL} TOP PICK {C.R}" if i == 1 else f"  {i}.    "
        pc = POS_COLOR.get(p["pos"], "")
        age = f"a{p['age']}" if p.get("age") else "  "
        out.append(f"{star} {pc}{p['pos']:<2}{C.R} {C.B}{p['name']:<22}{C.R} "
                   f"{p['team']:<4} {C.DIM}{age}  dynVal {p['value']:>5}  ovr#{p['rank']}{C.R}")
    # explain the TOP pick
    if rec and rec[0].get("why"):
        out.append(f"   {C.GRN}why:{C.R} {C.DIM}" + " · ".join(rec[0]["why"][:3]) + C.R)

    # best available by position (so you can see scarcity)
    out.append(f"\n{C.B}BEST AVAILABLE BY POSITION:{C.R}")
    for pos in ["QB", "RB", "WR", "TE"]:
        ps = [p for p in avail if p["pos"] == pos][:4]
        pc = POS_COLOR.get(pos, "")
        names = "  ".join(f"{p['name']}{C.DIM}({p['value']}){C.R}" for p in ps)
        out.append(f"  {pc}{pos}{C.R}: {names}")

    # tier / run alert: how many of each position went in last 8 picks
    recent = picks[-8:]
    runcount = {}
    for pk in recent:
        rp = ((pk.get("metadata") or {}).get("position") or "?").upper()
        runcount[rp] = runcount.get(rp, 0) + 1
    if recent:
        runs = "  ".join(f"{k}:{v}" for k, v in sorted(runcount.items(), key=lambda x:-x[1]))
        out.append(f"\n{C.DIM}Last {len(recent)} picks by pos:  {runs}{C.R}")

    out.append(f"{C.DIM}{'-'*72}{C.R}")
    return "\n".join(out)

# ---------------------------------------------------------------- main
def demo():
    """An offline sample using the same rendering and ranking as live mode."""
    players = [
        ("Casey Lane", "WR", 9900), ("Avery Grant", "RB", 9400),
        ("Jules Boone", "WR", 9200), ("Riley Blake", "RB", 9000),
        ("Jordan Finch", "QB", 8400), ("Sam Reed", "TE", 7900),
        ("Morgan Ellis", "WR", 7100), ("Taylor Hayes", "RB", 6900),
        ("Alex Ford", "QB", 6400), ("Drew Gray", "TE", 6000),
    ]
    board = [
        {"name": name, "norm": normalize(name), "pos": pos, "team": "DEMO",
         "value": value, "rank": rank, "age": None}
        for rank, (name, pos, value) in enumerate(players, 1)
    ]
    picks = [
        {"pick_no": slot, "round": 1, "draft_slot": slot,
         "metadata": {"first_name": name.split()[0], "last_name": name.split()[1],
                      "position": position}}
        for slot, (name, position, _) in enumerate(players[:3], 1)
    ]
    print(render(board, picks))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--demo", action="store_true", help="show an offline sample draft")
    ap.add_argument("--once", action="store_true", help="print one snapshot and exit")
    ap.add_argument("--interval", type=int, default=8, help="poll seconds (default 8)")
    ap.add_argument("--draft", help="Sleeper draft ID")
    ap.add_argument("--user", help="your Sleeper username or user ID")
    args = ap.parse_args()

    if args.demo:
        demo()
        return
    if not args.draft or not args.user:
        ap.error("live mode requires --draft and --user; use --demo to try it offline")
    if not args.draft.isdigit() or args.interval < 1:
        ap.error("--draft must be numeric and --interval must be positive")
    configure_from_draft(args.draft, args.user)

    print(f"{C.DIM}Target: draft {DRAFT_ID} | {TEAMS} teams x {ROUNDS} rds | "
          f"you=slot {MY_SLOT} | board={'SF' if FC_QBS==2 else '1QB'}/"
          f"{TEAMS}tm/{'PPR' if FC_PPR==1 else str(FC_PPR)+'PPR'}"
          f"{'/dyn' if FC_DYNASTY else ''}{C.R}")
    print(f"{C.DIM}Loading live value board (FantasyCalc)...{C.R}")
    board = fetch_board()
    print(f"{C.DIM}Loaded {len(board)} valued players.{C.R}")

    last_count = -1
    board_reload = 0
    while True:
        try:
            picks = fetch_picks()
        except Exception as e:
            print(f"{C.RED}fetch error: {e}{C.R}", file=sys.stderr)
            if args.once:
                raise SystemExit(1) from e
            time.sleep(args.interval)
            continue

        # refresh value board occasionally (it updates with the market)
        board_reload += 1
        if board_reload % 40 == 0:
            try:
                board = fetch_board()
            except Exception:
                pass

        if len(picks) != last_count or args.once:
            # clear screen for a clean live view
            if not args.once:
                sys.stdout.write("\033[2J\033[H")
            print(render(board, picks))
            print(f"{C.DIM}updated {time.strftime('%H:%M:%S')} | "
                  f"polling every {args.interval}s | Ctrl-C to quit{C.R}")
            last_count = len(picks)

        if args.once:
            break
        time.sleep(args.interval)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nbye — good luck in the draft.")
