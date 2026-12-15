"""Adapters for Sleeper draft data and FantasyCalc values."""

from collections import Counter
import json
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from .model import DEFAULT_STARTERS, DraftRules, normalize

SLEEPER = "https://api.sleeper.app/v1"
FANTASYCALC = "https://api.fantasycalc.com/values/current"


def get_json(url, *, attempts=3):
    for attempt in range(attempts):
        try:
            request = Request(url, headers={"User-Agent": "fantasy-draft-assistant/0.2", "Accept": "application/json"})
            with urlopen(request, timeout=12) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code != 429 and error.code < 500:
                raise
            if attempt == attempts - 1:
                raise
        except (URLError, TimeoutError):
            if attempt == attempts - 1:
                raise
        time.sleep(2**attempt)


def draft_rules(draft_id: str, user: str) -> DraftRules:
    if user.isdigit():
        manager = user
    else:
        profile = get_json(f"{SLEEPER}/user/{quote(user, safe='')}") or {}
        manager = str(profile.get("user_id") or "")
    if not manager:
        raise ValueError("Could not resolve the Sleeper user.")
    draft = get_json(f"{SLEEPER}/draft/{draft_id}")
    if not draft or draft.get("type") != "snake":
        raise ValueError("Provide the ID of an existing Sleeper snake draft.")
    order = draft.get("draft_order") or {}
    if manager not in order:
        raise ValueError("This Sleeper user has no assigned slot in the draft.")

    settings = draft.get("settings") or {}
    league_id = draft.get("league_id")
    try:
        league = (get_json(f"{SLEEPER}/league/{league_id}") or {}) if league_id else {}
    except (URLError, TimeoutError, ValueError):
        league = {}

    positions = Counter(league.get("roster_positions") or [])
    starters = {p: positions[p] for p in DEFAULT_STARTERS} if positions else DEFAULT_STARTERS.copy()
    qb = 2 if starters["QB"] >= 2 or positions["SUPER_FLEX"] or settings.get("slots_super_flex") else 1
    ppr = (league.get("scoring_settings") or {}).get("rec", 1)
    league_type = (league.get("settings") or {}).get("type")
    metadata = draft.get("metadata") or {}
    dynasty = league_type == 2 if league_type is not None else "dynasty" in str(metadata.get("scoring_type")).lower()

    names = {}
    if league_id:
        try:
            for profile in get_json(f"{SLEEPER}/league/{league_id}/users") or []:
                slot = order.get(str(profile["user_id"]))
                if slot is not None:
                    names[slot] = str(profile.get("display_name") or f"slot {slot}")
        except (URLError, TimeoutError, ValueError):
            pass

    return DraftRules(
        manager=manager, my_slot=order[manager], teams=settings.get("teams", 12),
        rounds=settings.get("rounds", 21), dynasty=dynasty, quarterbacks=qb,
        ppr=1 if ppr >= 0.75 else 0.5 if ppr >= 0.25 else 0,
        starters=starters, flex_slots=positions["FLEX"] if positions else 2, slot_names=names,
    )


def load_ages(path: Path | None) -> dict[str, int]:
    if path is None:
        return {}
    players = json.loads(path.read_text())
    return {
        normalize(f"{player.get('first_name') or ''} {player.get('last_name') or ''}"): player["age"]
        for player in players.values()
        if isinstance(player.get("age"), int)
    }


def value_board(rules: DraftRules, ages: dict) -> list[dict]:
    query = urlencode({
        "isDynasty": str(rules.dynasty).lower(), "numQbs": rules.quarterbacks,
        "numTeams": rules.teams, "ppr": rules.ppr,
    })
    board = []
    for row in get_json(f"{FANTASYCALC}?{query}"):
        player = row.get("player") or {}
        position = player.get("position")
        if position not in {"QB", "RB", "WR", "TE"} or not player.get("name"):
            continue
        name = player["name"]
        norm = normalize(name)
        board.append({
            "name": name, "norm": norm, "pos": position, "team": player.get("maybeTeam") or "FA",
            "value": row["value"], "rank": row["overallRank"], "age": ages.get(norm),
            "sleeper_id": player.get("sleeperId"),
        })
    if not board:
        raise ValueError("FantasyCalc returned an empty player board.")
    return board


def draft_picks(draft_id: str) -> list[dict]:
    return get_json(f"{SLEEPER}/draft/{draft_id}/picks")
