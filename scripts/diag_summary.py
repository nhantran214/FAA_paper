"""Summarise a dev diagnostic result file: per case, steps run, stop, last refusals.

    python scripts/diag_summary.py results/dev/<experiment>.jsonl [previous.jsonl]
"""
from __future__ import annotations

import json
import sys


def load(path: str) -> dict[str, dict]:
    with open(path, encoding="utf-8") as f:
        return {r["case_id"]: r for r in map(json.loads, f)}


def main(argv: list[str]) -> int:
    rows = load(argv[0])
    before = load(argv[1]) if len(argv) > 1 else {}
    print(f"perfect={sum(r['perfect'] for r in rows.values())}/{len(rows)}")
    for cid, r in sorted(rows.items()):
        was = f" (was {len(before[cid]['steps_run'])})" if cid in before else ""
        stop = r["stop"]
        print(f"{cid} ran {len(r['steps_run'])}{was} stop {stop.get('type')} {stop.get('step')}"
              f" inv {r['invariants_passed']}/{r['invariants_total']}"
              f"{' PERFECT' if r['perfect'] else ''}")
        for x in (r.get("refusals") or [])[-2:]:
            print("    ", str(x)[:200])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
