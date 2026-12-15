from dataclasses import replace
from importlib.resources import files
import json
import unittest
from unittest.mock import patch

from fantasy_draft.model import DraftRules, analyze, normalize, read_snapshot, snapshot
from fantasy_draft.providers import draft_rules
from fantasy_draft.terminal import render


class DraftTests(unittest.TestCase):
    def setUp(self):
        sample = json.loads(files("fantasy_draft").joinpath("sample.snapshot.json").read_text())
        self.rules, self.board, self.picks = read_snapshot(sample)

    def analyze(self, count):
        return analyze(self.rules, self.board, self.picks[:count])

    def test_snake_order_reverses_and_rounds_continue(self):
        self.assertEqual(self.rules.own_picks()[:4], [3, 14, 19, 30])
        self.assertEqual(self.rules.slot_for_pick(8), 8)
        self.assertEqual(self.rules.slot_for_pick(9), 8)
        self.assertEqual(self.rules.slot_for_pick(16), 1)
        self.assertEqual(self.rules.slot_for_pick(17), 1)

    def test_replay_updates_roster_and_excludes_taken_players(self):
        opening = self.analyze(0)
        after = self.analyze(8)
        self.assertEqual(opening["my_next_pick"], 3)
        self.assertEqual(after["my_next_pick"], 14)
        self.assertEqual(after["picks_until_mine"], 5)
        self.assertEqual(after["needs"]["WR"], 2)
        self.assertEqual([player["name"] for player in after["roster"]], ["Jules Boone"])
        drafted_ids = {pick["player_id"] for pick in self.picks[:8]}
        self.assertTrue(after["recommendations"])
        self.assertTrue(all(player["sleeper_id"] not in drafted_ids for player in after["recommendations"]))

    def test_explicit_pick_owner_beats_draft_slot(self):
        transferred = [dict(pick, picked_by="trade-recipient") for pick in self.picks[:3]]
        result = analyze(self.rules, self.board, transferred)
        self.assertEqual(result["roster"], [])

    def test_missing_and_duplicate_picks_do_not_shift_the_clock(self):
        picks = self.picks[:1] * 2 + self.picks[2:4]
        state = analyze(self.rules, self.board, picks)
        self.assertEqual((state["next_pick"], state["picks_made"]), (2, 3))
        self.assertEqual(state["my_next_pick"], 14)

    def test_snapshot_round_trip_is_deterministic(self):
        data = json.loads(json.dumps(snapshot(self.rules, self.board, self.picks)))
        replayed = read_snapshot(data)
        self.assertEqual(replayed[0].slot_names[3], "Spruce")
        self.assertEqual(analyze(*replayed), self.analyze(16))

    def test_completed_draft_has_no_recommendations(self):
        rules = replace(self.rules, rounds=2)
        state = analyze(rules, self.board, self.picks)
        self.assertIsNone(state["next_pick"])
        self.assertEqual(state["recommendations"], [])
        self.assertIn("Draft complete.", render(state, rules, color=False))

    def test_normalizes_only_trailing_suffixes(self):
        self.assertEqual(normalize("José J.R."), "jose")
        self.assertEqual(normalize("T. Irvine II"), "t irvine")
        self.assertEqual(normalize("David Irwin"), "david irwin")

    @patch("fantasy_draft.providers.get_json")
    def test_provider_uses_actual_league_settings(self, get_json):
        get_json.side_effect = [
            {"type": "snake", "league_id": "9", "draft_order": {"123": 4},
             "settings": {"rounds": 22, "teams": 10}},
            {"roster_positions": ["QB", "RB", "WR", "WR", "TE", "FLEX", "SUPER_FLEX"],
             "scoring_settings": {"rec": 0.5}, "settings": {"type": 2}},
            [{"user_id": "123", "display_name": "Test Manager"}],
        ]
        rules = draft_rules("9", "123")
        self.assertEqual((rules.teams, rules.rounds, rules.quarterbacks, rules.ppr), (10, 22, 2, 0.5))
        self.assertEqual(rules.starters["WR"], 2)
        self.assertEqual(rules.slot_names[4], "Test Manager")
        self.assertTrue(rules.dynasty)
