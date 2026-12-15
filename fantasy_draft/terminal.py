"""Terminal presentation for a computed draft state."""

import re


class C:
    R = "\033[0m"; B = "\033[1m"; DIM = "\033[2m"
    GRN = "\033[32m"; YEL = "\033[33m"; CYN = "\033[36m"
    RED = "\033[31m"; MAG = "\033[35m"; BLU = "\033[34m"
    BGGRN = "\033[42;30m"; BGYEL = "\033[43;30m"

POS_COLOR = {"QB": C.MAG, "RB": C.GRN, "WR": C.CYN, "TE": C.YEL, "PICK": C.DIM}

def render(state, rules, *, color=True):
    total_slots = rules.teams * rules.rounds
    next_overall = state["next_pick"]
    on_clock = state["on_clock"]
    my_next = state["my_next_pick"]
    picks_away = state["picks_until_mine"]
    its_my_turn = on_clock == rules.my_slot
    mine = state["roster"]
    n = state["needs"]
    rec = state["recommendations"]
    avail = state["available"]
    slot_names = rules.slot_names
    out = []
    out.append(f"{C.B}{'='*72}{C.R}")
    out.append(f"{C.B}  FANTASY DRAFT ASSISTANT{C.R}   "
               f"{C.DIM}pick {state['picks_made']}/{total_slots}{C.R}")
    out.append(f"{C.B}{'='*72}{C.R}")

    # status line
    if on_clock is None:
        out.append(f"{C.GRN}Draft complete.{C.R}")
    elif its_my_turn:
        out.append(f"{C.BGGRN} ★ YOU ARE ON THE CLOCK — overall pick {next_overall} ★ {C.R}")
    else:
        who = slot_names.get(on_clock, f"slot {on_clock}")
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
          f"QB {n.get('QB', 0)}  RB {n.get('RB', 0)}  WR {n.get('WR', 0)}  TE {n.get('TE', 0)}  "
          f"FLEX {n['FLEX_OPEN']}")
    out.append(f"{C.DIM}{nd}{C.R}")

    # recommendation (research-backed strategy engine)

    out.append(f"\n{C.B}{C.GRN}>>> RECOMMENDED (strategy-weighted) <<<{C.R}")
    for i, p in enumerate(rec, 1):
        star = f"{C.BGYEL} TOP PICK {C.R}" if i == 1 else f"  {i}.    "
        pc = POS_COLOR.get(p["pos"], "")
        age = f"a{p['age']}" if p.get("age") else "  "
        out.append(f"{star} {pc}{p['pos']:<2}{C.R} {C.B}{p['name']:<22}{C.R} "
                   f"{p['team']:<4} {C.DIM}{age}  value {p['value']:>5}  ovr#{p['rank']}{C.R}")
    # explain the TOP pick
    if rec and rec[0].get("why"):
        out.append(f"   {C.GRN}why:{C.R} {C.DIM}" + " · ".join(rec[0]["why"][:3]) + C.R)

    # best available by position (so you can see scarcity)
    out.append(f"\n{C.B}BEST AVAILABLE BY POSITION:{C.R}")
    for pos in ["QB", "RB", "WR", "TE"]:
        ps = avail.get(pos, [])[:4]
        pc = POS_COLOR.get(pos, "")
        names = "  ".join(f"{p['name']}{C.DIM}({p['value']}){C.R}" for p in ps)
        out.append(f"  {pc}{pos}{C.R}: {names}")

    # tier / run alert: how many of each position went in last 8 picks
    recent = state["recent_picks"]
    runcount = {}
    for pk in recent:
        rp = ((pk.get("metadata") or {}).get("position") or "?").upper()
        runcount[rp] = runcount.get(rp, 0) + 1
    if recent:
        runs = "  ".join(f"{k}:{v}" for k, v in sorted(runcount.items(), key=lambda x:-x[1]))
        out.append(f"\n{C.DIM}Last {len(recent)} picks by pos:  {runs}{C.R}")

    out.append(f"{C.DIM}{'-'*72}{C.R}")
    result = "\n".join(out)
    if not color:
        result = re.sub(r"\033\[[0-9;]*m", "", result)
    return result
