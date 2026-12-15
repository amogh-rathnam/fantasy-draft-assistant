# Fantasy Draft Assistant

[![Checks](https://github.com/amogh-rathnam/fantasy-draft-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/amogh-rathnam/fantasy-draft-assistant/actions/workflows/ci.yml)

A Sleeper draft companion that turns live player values into roster-aware recommendations. It explains each top pick using factors such as unfilled positions, the drop to the next player in a tier, and how long you wait before picking again.

## Replay a draft offline

Requires Python 3.10+ and uses the standard library at runtime.

```sh
python -m pip install .
draft-assistant --demo --at 5
draft-assistant --demo --at 14
draft-assistant --demo --at 14 --format json
```

The fixture follows eight fictional teams through two rounds. At pick 5, the sample recommends Sam Reed because the roster needs a tight end, the next tight end is valued 22% lower, and the next turn is eight picks away. At pick 14, the sample has filled another roster spot and the recommendations are recomputed.

## Run live or save a replay

```sh
draft-assistant --draft DRAFT_ID --user SLEEPER_USERNAME
draft-assistant --draft DRAFT_ID --user SLEEPER_USERNAME \
  --once --save-snapshot league.snapshot.json
draft-assistant --replay league.snapshot.json --at 12
```

Supply the numeric ID from the Sleeper draft URL. The default interval is eight seconds. The clock projects future turns using the snake order. The roster uses the recorded owner of each completed pick, including traded picks. Snapshots can contain team identifiers and names. The repo ignores `*.snapshot.json` by default and includes an exception for its fictional fixture.

## Engineering

- **Provider adapters** load Sleeper settings and picks separately from FantasyCalc player values. A failed value refresh keeps the last working board.
- **Draft model** computes roster and clock state while handling duplicate or missing pick events. The same model accepts live data and versioned local snapshots.
- **Recommendation engine** scores available players deterministically and returns the reasons alongside each score.
- **Output** supports a terminal view or machine-readable JSON without terminal escape codes.

```sh
python -m unittest discover -s tests -v
```
