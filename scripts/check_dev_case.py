"""Light checks of development cases (never test cases).

    python scripts/check_dev_case.py data/bench_dev/CASE-DEV-0001 [...]

A development case is a case of a development industry, or a new case of a paper industry
on the development bench (``data/bench_dev``, ``tonomyx.bench.cases.is_dev_bench_case``). It
is used to debug the pipeline, so it gets these automatic checks and a read by the lead,
not an expert review. For each case:

1. it is a development case (a test case is refused before anything but its meta is
   opened);
2. the engine loads its company pack, its instance and its answer side;
3. every final-state table and column is in the core schema or is a master table;
4. every invariant holds on the case's own expected final state (a consistent case passes
   all of them; a broken translation or a broken case does not), and one that is not a
   ``count`` selects at least one row there (a drifted key would make it hold vacuously);
5. every given row of a ``data/`` table keeps its id in ``expected/final_state/``, and the
   descriptive columns no process changes (``DESCRIPTIVE``: names, titles, descriptions)
   are the same in both, so a text translated two ways is caught;
6. no Vietnamese letter is left in any file.

Exit 0 when every case is clean, 1 otherwise.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tonomyx.bench.cases import (  # noqa: E402
    DEV_INDUSTRIES,
    answer_side,
    company_pack_from_case,
    instance_from_case,
    is_dev_bench_case,
    read_meta,
)
from tonomyx.bench.inputs import placeholder_inputs  # noqa: E402
from tonomyx.bench.score import check_invariant  # noqa: E402
from tonomyx.core.schema import load_core_schema  # noqa: E402
from tonomyx.tools.core.context import MASTER_TABLES  # noqa: E402
from translation.scan_vietnamese import VIETNAMESE  # noqa: E402

TEXT_SUFFIXES = {".json", ".csv", ".md"}
# Columns a process never changes: a given row has the same text in data/ and expected/.
DESCRIPTIVE: dict[str, tuple[str, ...]] = {
    "partner": ("name",),
    "item": ("name", "unit"),
    "employee": ("full_name",),
    "kb_article": ("title",),
    "case_file": ("title",),
    "document_line": ("description",),
}


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return [dict(r) for r in csv.DictReader(f)]


def _ragged(case_dir: Path) -> list[str]:
    """CSV rows whose cell count differs from the header (an unquoted comma splits a cell)."""
    found: list[str] = []
    for path in sorted(case_dir.rglob("*.csv")):
        with path.open(newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        if not rows:
            continue
        width = len(rows[0])
        for n, row in enumerate(rows[1:], start=2):
            if row and len(row) != width:
                found.append(f"{path.relative_to(case_dir).as_posix()} row {n} has {len(row)}"
                             f" cells, the header has {width}")
    return found


def _selects_nothing(inv: object, final_state: dict[str, list[dict[str, str]]]) -> bool:
    """Whether an invariant other than a ``count`` selects no row of the expected state (a
    ``sum`` compared with 0 may: nothing to add up)."""
    if not (isinstance(inv, dict) and isinstance(inv.get("assert"), dict)
            and isinstance(inv.get("table"), str)):
        return False
    a = inv["assert"]
    if "count" in a:
        return False
    if "sum" in a and all(str(v) in ("0", "0.0") for k, v in a.items() if k != "sum"):
        return False
    if "values_of" in a and not a.get("equals_set"):
        return False
    where = inv.get("where") or {}
    if not isinstance(where, dict):
        return False
    return not any(
        all(str(row.get(col) or "").strip() == str(want) for col, want in where.items())
        for row in final_state.get(inv["table"], [])
    )


def _drift(case_dir: Path, final_state: dict[str, list[dict[str, str]]]) -> list[str]:
    """Given rows that lost their id, and descriptive columns that differ, between data/
    and expected/final_state/."""
    problems: list[str] = []
    for path in sorted((case_dir / "data").glob("*.csv")):
        table = path.stem
        given = _rows(path)
        if table not in final_state or not given:
            continue
        key = next(iter(given[0]))
        expected = {row.get(key): row for row in final_state[table]}
        lost = sum(1 for row in given if row.get(key) not in expected)
        if lost:
            problems.append(f"expected/final_state/{table}.csv lacks {lost} given row(s) of"
                            f" data/{table}.csv")
        for col in DESCRIPTIVE.get(table, ()):
            differ = sum(1 for row in given if row.get(key) in expected and col in row
                         and (row.get(col) or "").strip()
                         != (expected[row.get(key)].get(col) or "").strip())
            if differ:
                problems.append(f"{table}.{col} differs between data/ and expected/ for"
                                f" {differ} given row(s)")
    return problems


def check(case_dir: Path) -> list[str]:
    problems: list[str] = []
    meta = read_meta(case_dir)
    industry = meta.get("industry")
    if industry not in DEV_INDUSTRIES and not is_dev_bench_case(case_dir):
        return [f"not a development case (industry {industry!r}, not on the dev bench);"
                " not checked"]
    case_id = str(meta.get("case_id") or case_dir.name)
    try:
        company_pack_from_case(case_dir)
    except Exception as exc:  # noqa: BLE001 - report every loader failure
        problems.append(f"company pack: {type(exc).__name__}: {exc}")
    try:
        instance_from_case(case_dir, placeholder_inputs(case_id))
    except Exception as exc:  # noqa: BLE001
        problems.append(f"instance: {type(exc).__name__}: {exc}")
    try:
        answer = answer_side(case_dir)
    except Exception as exc:  # noqa: BLE001
        problems.append(f"answer side: {type(exc).__name__}: {exc}")
        answer = None

    schema = load_core_schema()
    if answer is not None:
        for table, rows in answer.final_state.items():
            if table in MASTER_TABLES:
                continue
            if table not in schema.tables:
                problems.append(f"final state: table {table!r} is not in the core schema")
                continue
            known = {c.name for c in schema.tables[table]}
            extra = sorted({col for row in rows for col in row} - known)
            if extra:
                problems.append(f"final state: {table} has unknown columns {extra}")
        raw = answer.invariants
        invariants = raw.get("invariants", []) if isinstance(raw, dict) else list(raw or [])
        for n, inv in enumerate(invariants):
            ok, detail = check_invariant(inv, answer.final_state)
            name = inv.get("id") if isinstance(inv, dict) else None
            if not ok:
                problems.append(f"invariant {name or n} fails on the expected state: {detail}")
            elif _selects_nothing(inv, answer.final_state):
                problems.append(f"invariant {name or n} selects no row on the expected state"
                                " (a key or value drifted?)")
        problems += _drift(case_dir, answer.final_state)

    problems += _ragged(case_dir)
    for path in sorted(case_dir.rglob("*")):
        if path.suffix in TEXT_SUFFIXES and path.is_file():
            hits = len(VIETNAMESE.findall(path.read_text(encoding="utf-8")))
            if hits:
                problems.append(f"{path.relative_to(case_dir)}: {hits} Vietnamese letter(s)")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("case_dirs", nargs="+", type=Path)
    args = parser.parse_args(argv)
    dirty = 0
    for case_dir in args.case_dirs:
        problems = check(case_dir)
        print(f"{case_dir.name}: {'clean' if not problems else f'{len(problems)} problem(s)'}")
        for p in problems:
            print(f"  {p}")
        dirty += bool(problems)
    print(f"cases={len(args.case_dirs)} clean={len(args.case_dirs) - dirty}")
    return 1 if dirty else 0


if __name__ == "__main__":
    raise SystemExit(main())
