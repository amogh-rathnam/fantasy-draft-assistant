# Fantasy Draft Assistant

A terminal companion for Sleeper snake drafts. It tracks the draft clock, removes picked players from the board, and ranks available players using FantasyCalc values, roster needs, and positional scarcity.

## Try it offline

Requires Python 3.10+ and uses only the standard library. The demo uses fictional players and runs the same ranking and rendering as live mode.

```sh
python3 draft_assistant.py --demo
```

## Follow a live draft

```sh
python3 draft_assistant.py --draft DRAFT_ID --user YOUR_SLEEPER_USERNAME
```

Use the numeric ID from the Sleeper draft URL. For a one-time snapshot, add `--once`. The default polling interval is eight seconds. The assistant reads public draft and player-value data and does not submit picks. Optional age adjustments read a local Sleeper player cache named `players_nfl.json`.

The recommendation logic uses a baseline lineup of one QB, two RBs, three WRs, one TE, and two flex spots. Draft order and available league scoring details are discovered from Sleeper. Account names and historic drafts are not included.
