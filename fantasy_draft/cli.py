"""Inspect a Sleeper snake draft or replay a saved snapshot offline."""

import argparse
from importlib.resources import files
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import URLError

from .model import analyze, read_snapshot, snapshot
from .providers import draft_picks, draft_rules, load_ages, value_board
from .terminal import render


def present(rules, board, picks, output, color):
    current = analyze(rules, board, picks)
    if output == "json":
        print(json.dumps(current), flush=True)
    else:
        print(render(current, rules, color=color), flush=True)
    return current


def live(args, color):
    rules = draft_rules(args.draft, args.user)
    default_cache = Path("players_nfl.json")
    ages = load_ages(args.player_cache or (default_cache if default_cache.is_file() else None))
    board = value_board(rules, ages)
    last_picks = None
    refresh_at = time.monotonic() + 300
    while True:
        try:
            picks = draft_picks(args.draft)
        except (URLError, TimeoutError, ValueError) as error:
            if args.once:
                raise
            print(f"Draft feed unavailable: {error}", file=sys.stderr)
            time.sleep(args.interval)
            continue
        changed = picks != last_picks
        if time.monotonic() >= refresh_at:
            try:
                board = value_board(rules, ages)
                changed = True
            except (URLError, TimeoutError, ValueError) as error:
                print(f"Keeping the last value board: {error}", file=sys.stderr)
            refresh_at = time.monotonic() + 300
        if changed or args.once:
            if color and not args.once and args.format == "text":
                sys.stdout.write("\033[2J\033[H")
            current = present(rules, board, picks, args.format, color)
            last_picks = picks
            if args.save_snapshot:
                with args.save_snapshot.open("x", encoding="utf-8") as destination:
                    json.dump(snapshot(rules, board, picks), destination, indent=2)
            if args.once or current["next_pick"] is None:
                return
        time.sleep(args.interval)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="use the built-in fictional draft")
    mode.add_argument("--replay", type=Path, help="read a saved snapshot")
    mode.add_argument("--draft", help="Sleeper draft ID")
    parser.add_argument("--user", help="your Sleeper username or user ID")
    parser.add_argument("--once", action="store_true", help="print one live snapshot")
    parser.add_argument("--interval", type=int, default=8, help="live polling interval in seconds")
    parser.add_argument("--at", type=int, help="include picks through this overall number during replay")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--save-snapshot", type=Path, help="write a new local replay file with --once")
    parser.add_argument("--player-cache", type=Path, help="optional local Sleeper player data for age adjustments")
    args = parser.parse_args(argv)
    color = sys.stdout.isatty() and "NO_COLOR" not in os.environ
    try:
        if args.draft:
            if not re.fullmatch(r"[0-9]+", args.draft) or not args.user or args.interval < 1 or args.at is not None:
                parser.error("live mode needs a numeric --draft, --user, and a positive interval")
            if args.save_snapshot and not args.once:
                parser.error("--save-snapshot requires --once")
            live(args, color)
            return
        if args.user or args.save_snapshot or args.player_cache:
            parser.error("user, player cache, and snapshot saving are live-mode options")
        if args.at is not None and args.at < 0:
            parser.error("--at must be nonnegative")
        source = args.replay or files("fantasy_draft").joinpath("sample.snapshot.json")
        rules, board, picks = read_snapshot(json.loads(source.read_text(encoding="utf-8")))
        if args.at is not None:
            picks = [pick for pick in picks if pick["pick_no"] <= args.at]
        present(rules, board, picks, args.format, color)
    except (OSError, ValueError, TimeoutError, URLError, KeyError, TypeError, AttributeError) as error:
        parser.exit(1, f"Could not load draft: {error}\n")
    except KeyboardInterrupt:
        pass
