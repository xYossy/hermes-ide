"""Summarise the exec-turn run ledger (one JSON line per ``hermes exec`` run).

Reads ``<hermes home>/logs/exec-turns.jsonl`` by default and prints aggregate
spend and usage so a few days of real runs can be tuned. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

_SUM_FIELDS = (
    "input_tokens",
    "cache_read_tokens",
    "output_tokens",
    "api_calls",
    "cost_usd",
)


def default_path() -> Path:
    home = os.environ.get("HERMES_HOME")
    if not home:
        home = str(Path.home() / ".hermes")
    return Path(home) / "logs" / "exec-turns.jsonl"


def load_entries(path: Path) -> tuple[list[dict], int]:
    entries: list[dict] = []
    skipped = 0
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                skipped += 1
    return entries, skipped


def _number(entry: dict, key: str) -> float:
    value = entry.get(key, 0)
    return value if isinstance(value, (int, float)) else 0


def _day(entry: dict) -> str:
    ts = entry.get("ts", "")
    return ts.split("T", 1)[0] if isinstance(ts, str) and ts else "unknown"


def report(entries: list[dict], skipped: int) -> None:
    total = len(entries)
    print(f"total runs: {total}")
    if skipped:
        print(f"skipped bad lines: {skipped}")
    if total == 0:
        return

    print("runs per day:")
    for day, count in sorted(Counter(_day(e) for e in entries).items()):
        print(f"  {day}: {count}")

    resumed = sum(1 for e in entries if e.get("resumed") is True)
    print(f"resume rate: {resumed}/{total} ({resumed / total:.1%})")

    for field in _SUM_FIELDS:
        values = [_number(e, field) for e in entries]
        total_value = sum(values)
        print(f"{field}: sum={total_value:g} mean={total_value / total:g}")

    durations = [_number(e, "duration_ms") for e in entries]
    mean_seconds = (sum(durations) / total) / 1000.0
    print(f"duration_ms: mean={mean_seconds:.2f}s")

    print("top workdirs:")
    for workdir, count in Counter(e.get("workdir", "unknown") for e in entries).most_common(5):
        print(f"  {count}  {workdir}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--path",
        default=str(default_path()),
        help="ledger path (default: <hermes home>/logs/exec-turns.jsonl)",
    )
    args = parser.parse_args(argv)

    path = Path(args.path)
    if not path.exists():
        print(f"no ledger at {path} (nothing to report)")
        return 0

    entries, skipped = load_entries(path)
    report(entries, skipped)
    return 0


if __name__ == "__main__":
    sys.exit(main())
