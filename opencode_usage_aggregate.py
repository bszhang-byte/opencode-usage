#!/usr/bin/env python3
"""
Aggregate opencode token usage from multiple users' JSON exports.

Usage:
  # Each user exports (any of these work):
  opencode db "select data, time_created from message" --format json > alice.json
  opencode export > alice_session.json     # single session
  python3 opencode_usage_aggregate.py alice.json

  # Aggregate several users:
  python3 opencode_usage_aggregate.py alice.json bob.json carol.json

  # Label by name:
  python3 opencode_usage_aggregate.py Alice=alice.json Bob=bob.json

  # Read the local opencode SQLite DB directly (this is the default):
  python3 opencode_usage_aggregate.py

  # Filter to the last N days (applies to DB and JSON exports):
  python3 opencode_usage_aggregate.py --days 7

  # Specify a different DB path:
  python3 opencode_usage_aggregate.py --db /path/to/opencode.db
"""
import json, sqlite3, sys, os, argparse, time
from pathlib import Path


def parse_data(row):
    """Extract a parsed data dict from a row, handling both dict and JSON-string."""
    data = None
    if isinstance(row, dict):
        data = row.get("data", row)
    elif isinstance(row, str):
        data = row
    # data may still be a JSON string
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception:
            return None
    return data if isinstance(data, dict) else None


def iter_assistant_tokens(data_list):
    """Yield (tokens_dict, has_error) for each assistant message."""
    for row in data_list:
        data = parse_data(row)
        if not data or data.get("role") != "assistant":
            continue
        has_error = "error" in data
        tokens = data.get("tokens") or {}
        yield tokens, has_error


def sum_tokens(data_list):
    s = {"input": 0, "output": 0, "reasoning": 0,
         "cache_read": 0, "cache_write": 0, "total": 0, "calls": 0, "errors": 0}
    for tokens, has_error in iter_assistant_tokens(data_list):
        s["calls"] += 1
        if has_error:
            s["errors"] += 1
            continue
        s["input"] += tokens.get("input", 0)
        s["output"] += tokens.get("output", 0)
        s["reasoning"] += tokens.get("reasoning", 0)
        cache = tokens.get("cache") or {}
        s["cache_read"] += cache.get("read", 0)
        s["cache_write"] += cache.get("write", 0)
        s["total"] += tokens.get("total", 0)
    return s


def filter_by_days(rows, days):
    """Keep rows whose time_created (ms epoch) falls within the last `days` days."""
    if not days:
        return rows
    cutoff_ms = (time.time() - days * 86400) * 1000
    kept = []
    for row in rows:
        tc = None
        if isinstance(row, dict):
            tc = row.get("time_created")
        if tc is None:
            # fall back to the timestamp embedded inside the data payload
            data = parse_data(row)
            if data and isinstance(data.get("time"), dict):
                tc = data["time"].get("created")
        if tc is not None and tc >= cutoff_ms:
            kept.append(row)
        # rows with no usable timestamp are dropped when a filter is active
    return kept


def load_json_export(path):
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    # opencode db --format json returns a list of rows like [{"data": "..."}] or [{"id":..., "data":...}]
    if isinstance(raw, list):
        return raw
    # opencode export returns a session object with a "messages" array
    if isinstance(raw, dict):
        if "messages" in raw:
            return raw["messages"]
        if "data" in raw:
            return [raw]
    return [raw]


def load_db(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute("SELECT data, time_created FROM message")]
    conn.close()
    return rows


def fmt(n):
    return f"{n:,}"


def main():
    ap = argparse.ArgumentParser(description="Aggregate opencode token usage across users.")
    ap.add_argument("inputs", nargs="*", help="JSON export files, optionally as Name=path")
    ap.add_argument("--db", nargs="?", const="__auto__",
                    help="read local opencode SQLite DB (default; optional path to a custom DB)")
    ap.add_argument("--days", type=int, default=None,
                    help="only count usage from the last N days (default: all time)")
    args = ap.parse_args()

    results = []

    # Default to the local opencode DB when no JSON inputs and no explicit --db path.
    use_db = args.db is not None or not args.inputs
    if use_db:
        db_path = args.db if (args.db and args.db != "__auto__") else os.path.expanduser("~/.local/share/opencode/opencode.db")
        if not os.path.exists(db_path):
            print(f"DB not found: {db_path}", file=sys.stderr)
            sys.exit(1)
        rows = load_db(db_path)
        rows = filter_by_days(rows, args.days)
        results.append((os.environ.get("USER", "local"), sum_tokens(rows)))

    for inp in args.inputs:
        if "=" in inp and not os.path.exists(inp):
            label, path = inp.split("=", 1)
            label = label or Path(path).stem
        else:
            label, path = Path(inp).stem, inp
        if not os.path.exists(path):
            print(f"skipping missing file: {path}", file=sys.stderr)
            continue
        rows = load_json_export(path)
        rows = filter_by_days(rows, args.days)
        results.append((label, sum_tokens(rows)))

    if not results:
        ap.print_help()
        sys.exit(1)

    window = f" (last {args.days} days)" if args.days else " (all time)"
    # Print table
    hdr = f"\nToken usage{window}\n{'User':<14} {'Calls':>7} {'Errors':>7} {'Input':>12} {'Output':>10} {'Reason':>10} {'CacheR':>12} {'CacheW':>10} {'Total':>14}"
    print(hdr)
    print("-" * len(hdr.splitlines()[-1]))
    tot = {"calls": 0, "errors": 0, "input": 0, "output": 0, "reasoning": 0,
           "cache_read": 0, "cache_write": 0, "total": 0}
    for label, s in results:
        print(f"{label:<14} {s['calls']:>7} {s['errors']:>7} {fmt(s['input']):>12} "
              f"{fmt(s['output']):>10} {fmt(s['reasoning']):>10} {fmt(s['cache_read']):>12} "
              f"{fmt(s['cache_write']):>10} {fmt(s['total']):>14}")
        for k in tot:
            tot[k] += s[k]
    print("-" * len(hdr.splitlines()[-1]))
    print(f"{'TOTAL':<14} {tot['calls']:>7} {tot['errors']:>7} {fmt(tot['input']):>12} "
          f"{fmt(tot['output']):>10} {fmt(tot['reasoning']):>10} {fmt(tot['cache_read']):>12} "
          f"{fmt(tot['cache_write']):>10} {fmt(tot['total']):>14}")

    print("\nNotes:")
    print("  - 'Total' per call = input + output + reasoning + cache.read (verified).")
    print("  - Each assistant message row is ONE API call's usage; sum all rows (do NOT")
    print("    take only the last row's total — that would undercount).")
    print("  - cache.read may or may not count against GLM's 5h quota. Verify with GLM's")
    print("    usage-query plugin (quota/limit endpoint).")
    print("  - Errored calls (e.g. 401) are counted in 'Errors' but add 0 tokens.")


if __name__ == "__main__":
    main()
