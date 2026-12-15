"""No figure or name of a development case is written into engine code (requirement: fixes
are process-independent). A dev case's facts, its computed variables and the numbers of its
data never appear in what a model is shown (tool schemas, notes, error texts) or anywhere
else in the engine (final review 2, I3: a schema example was 0020's own formula)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEV = ROOT / "data" / "bench_dev"
CASES = sorted(DEV.glob("CASE-DEV-*")) if DEV.is_dir() else []
# Numbers of five digits or more: smaller ones (rates, counts, 1000) are too common to tell.
_NUMBER = re.compile(r"(?<![\w.])\d{5,}(?![\w.])")


def _names(process: dict) -> set[str]:
    names = set(process.get("facts") or {})
    for step in process.get("steps", []):
        if step.get("type") == "compute_amount":
            names.add(str(step["params"].get("var")))
    return {n for n in names if "_" in n and len(n) >= 8}


def _case_marks() -> tuple[set[str], set[str]]:
    numbers: set[str] = set()
    names: set[str] = set()
    for case in CASES:
        process = json.loads((case / "process.json").read_text(encoding="utf-8"))
        names |= _names(process)
        texts = [(case / "process.json").read_text(encoding="utf-8")]
        texts += [p.read_text(encoding="utf-8") for p in sorted((case / "data").glob("*.csv"))]
        for text in texts:
            numbers |= set(_NUMBER.findall(text))
    return numbers, names


def _engine_texts() -> dict[str, str]:
    """The engine, tools, prompts and governance code; ``tonomyx/bench`` (the harness that
    plays and scores cases, never shown to a model) is left out."""
    bench = ROOT / "tonomyx" / "bench"
    return {
        str(p.relative_to(ROOT)): p.read_text(encoding="utf-8")
        for p in sorted((ROOT / "tonomyx").rglob("*"))
        if p.suffix in {".py", ".sql", ".md", ".json"} and p.is_file()
        and bench not in p.parents
    }


@pytest.mark.skipif(not CASES, reason="no development cases in this checkout")
def test_no_dev_case_figure_or_name_is_in_engine_code() -> None:
    numbers, names = _case_marks()
    assert numbers and names  # the scan sees the cases
    found = []
    for path, text in _engine_texts().items():
        found += [(path, n) for n in sorted(set(_NUMBER.findall(text)) & numbers)]
        found += [(path, n) for n in sorted(names) if re.search(rf"\b{re.escape(n)}\b", text)]
    assert found == []
