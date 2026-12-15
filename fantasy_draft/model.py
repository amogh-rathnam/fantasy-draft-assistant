"""Draft rules and versioned snapshot format used by live mode and replay."""

from dataclasses import asdict, dataclass, field
import unicodedata

from .strategy import FLEX_POS, recommend


DEFAULT_STARTERS = {"QB": 1, "RB": 2, "WR": 3, "TE": 1}


def normalize(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    parts = ascii_name.lower().replace("'", "").replace(".", "").replace("-", " ").split()
    if parts and parts[-1] in {"jr", "sr", "ii", "iii", "iv", "v"}:
        parts.pop()
    return " ".join(parts)


@dataclass(frozen=True)
class DraftRules:
    manager: str
    my_slot: int
    teams: int = 12
    rounds: int = 21
    dynasty: bool = True
    quarterbacks: int = 1
    ppr: float = 1
    starters: dict[str, int] = field(default_factory=lambda: DEFAULT_STARTERS.copy())
    flex_slots: int = 2
    slot_names: dict[int, str] = field(default_factory=dict)

    def __post_init__(self):
        if not 2 <= self.teams <= 64 or not 1 <= self.rounds <= 100:
            raise ValueError("Unsupported draft size.")
        if not 1 <= self.my_slot <= self.teams:
            raise ValueError("Draft slot is outside the league.")
        if self.quarterbacks not in {1, 2} or self.ppr not in {0, 0.5, 1}:
            raise ValueError("Unsupported quarterback count or scoring format.")
        if self.flex_slots < 0 or any(count < 0 for count in self.starters.values()):
            raise ValueError("Roster limits must be nonnegative.")

    def slot_for_pick(self, overall: int) -> int:
        round_index, index = divmod(overall - 1, self.teams)
        return index + 1 if round_index % 2 == 0 else self.teams - index

    def own_picks(self) -> list[int]:
        return [
            round_index * self.teams + (
                self.my_slot if round_index % 2 == 0 else self.teams + 1 - self.my_slot
            )
            for round_index in range(self.rounds)
        ]


def player_name(pick: dict) -> str:
    meta = pick.get("metadata") or {}
    name = f"{meta.get('first_name') or ''} {meta.get('last_name') or ''}".strip()
    return name or str(meta.get("player_name") or "")


def analyze(rules: DraftRules, board: list[dict], picks: list[dict]) -> dict:
    total = rules.teams * rules.rounds
    by_pick = {
        pick["pick_no"]: pick
        for pick in picks
        if isinstance(pick.get("pick_no"), int) and 1 <= pick["pick_no"] <= total and player_name(pick)
    }
    order = [by_pick[overall] for overall in sorted(by_pick)]
    next_pick = next((overall for overall in range(1, total + 1) if overall not in by_pick), None)
    my_next = next((overall for overall in rules.own_picks() if overall not in by_pick), None)
    picks_away = (
        sum(overall not in by_pick for overall in range(next_pick, my_next))
        if next_pick is not None and my_next is not None else None
    )

    roster = []
    pos_counts = {}
    taken = set()
    taken_ids = set()
    unlinked = set()
    for pick in order:
        meta = pick.get("metadata") or {}
        name = player_name(pick)
        pos = str(meta.get("position") or "?").upper()
        player_key = (normalize(name), pos)
        taken.add(player_key)
        if pick.get("player_id") is not None:
            taken_ids.add(str(pick["player_id"]))
        else:
            unlinked.add(player_key)
        owner = pick.get("picked_by")
        if str(owner) == rules.manager or (not owner and pick.get("draft_slot") == rules.my_slot):
            roster.append({"name": name, "pos": pos, "round": pick.get("round")})
            pos_counts[pos] = pos_counts.get(pos, 0) + 1

    def is_available(player):
        keys = taken
        if player.get("sleeper_id"):
            if str(player["sleeper_id"]) in taken_ids:
                return False
            keys = unlinked
        return (player["norm"], player["pos"]) not in keys and (player["norm"], "?") not in keys

    remaining = sorted(filter(is_available, board), key=lambda player: player["rank"])
    needs = {pos: max(0, count - pos_counts.get(pos, 0)) for pos, count in rules.starters.items()}
    available_flex = sum(max(0, pos_counts.get(pos, 0) - rules.starters.get(pos, 0)) for pos in FLEX_POS)
    needs["FLEX_OPEN"] = max(0, rules.flex_slots - available_flex)
    context = {
        "by_pos": pos_counts,
        "needs": needs,
        "my_round": (my_next - 1) // rules.teams + 1 if my_next is not None else rules.rounds,
        "picks_away": picks_away,
    }
    available = {position: [p for p in remaining if p["pos"] == position] for position in sorted(rules.starters)}
    return {
        "picks_made": len(order),
        "next_pick": next_pick,
        "on_clock": rules.slot_for_pick(next_pick) if next_pick is not None else None,
        "my_next_pick": my_next,
        "picks_until_mine": picks_away,
        "roster": roster,
        "needs": needs,
        "recommendations": recommend(remaining, context, rules) if next_pick is not None else [],
        "available": available,
        "recent_picks": order[-8:],
    }


def snapshot(rules: DraftRules, board: list, picks: list) -> dict:
    return {"version": 1, "rules": asdict(rules), "board": board, "picks": picks}


def read_snapshot(data: dict) -> tuple[DraftRules, list, list]:
    if data.get("version") != 1:
        raise ValueError("Unsupported draft snapshot version.")
    rule_values = dict(data["rules"])
    rule_values["slot_names"] = {int(slot): name for slot, name in rule_values.get("slot_names", {}).items()}
    return DraftRules(**rule_values), data["board"], data["picks"]
