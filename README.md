# opencode-usage

Aggregate [opencode](https://opencode.ai) token usage from multiple users and time windows.

opencode stores per-call token counts (input / output / reasoning / cache read / cache write) in a local SQLite database. This script aggregates them so a team sharing a single GLM Coding Plan can see per-user and total usage.

## Features

- Reads the local opencode SQLite DB by default (no args needed)
- `--days N` filters to the last N days
- Accepts multiple JSON exports for cross-user aggregation
- Breaks down tokens: input, output, reasoning, cache read, cache write, total

## Usage

```bash
# Read the local opencode DB (default)
python3 opencode_usage_aggregate.py

# Last 7 days
python3 opencode_usage_aggregate.py --days 7

# Aggregate multiple users' exports
opencode db "select data, time_created from message" --format json > alice.json
opencode db "select data, time_created from message" --format json > bob.json
python3 opencode_usage_aggregate.py alice.json bob.json --days 3
```

## Output

A table with per-user and total token counts:

```
Token usage (all time)
User             Calls  Errors        Input     Output     Reason       CacheR     CacheW          Total
--------------------------------------------------------------------------------------------------------
fan2006             26       2       82,650      4,958      5,739      230,208          0        323,555
--------------------------------------------------------------------------------------------------------
TOTAL               26       2       82,650      4,958      5,739      230,208          0        323,555
```

## Notes

- `Total` per call = input + output + reasoning + cache.read.
- Each assistant message row is one API call's usage; all rows are summed.
- `cache.read` may or may not count against GLM's 5-hour credit quota. Token counts reflect processed volume, not necessarily credit consumption. Verify with GLM's `usage-query` plugin.
- Errored calls (e.g. 401) are counted in `Errors` but add 0 tokens.
- This is **not** real-time server-side quota monitoring — it aggregates local usage records.
