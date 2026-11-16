"""Loader for the agreed Vietnamese -> English mapping (``glossary.csv``).

The glossary is the single source for the codemod and the case migration script. Names
that are only a context-free identifier (``loai``) have different English in different
places (``type`` in tables, ``kind`` in ``roles.csv``), so every lookup is by context.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
GLOSSARY = HERE / "glossary.csv"
CASE_VOCABULARY = HERE / "inventory" / "case_vocabulary.csv"

# Categories whose ``vi`` is a value (checked as data), not a name in code.
VALUE_CATEGORIES = frozenset({"vocab_value", "doc_type"})
# Rows that describe a rule, not a one-to-one rename.
RULE_CATEGORIES = frozenset({"cap_convention"})


@dataclass(frozen=True)
class GlossaryRow:
    category: str
    vi: str
    en: str
    context: str
    notes: str = ""


def load_glossary() -> list[GlossaryRow]:
    with GLOSSARY.open(newline="", encoding="utf-8") as f:
        return [GlossaryRow(r["category"], r["vi"], r["en"], r["context"], r["notes"])
                for r in csv.DictReader(f)]


def identifier_map(context: str | None = None) -> dict[str, str]:
    """Vietnamese identifier -> English identifier.

    With a ``context`` (a table name for columns, ``roles.csv``, ``policy.json``, ...),
    the rows of exactly that context. With none, every name that has a single English
    meaning in all contexts; names such as ``loai`` or ``trang_thai`` that differ by
    context are left out, so a blind replace cannot pick the wrong one.
    """
    rows = [r for r in load_glossary()
            if r.category not in VALUE_CATEGORIES | RULE_CATEGORIES]
    if context is not None:
        return {r.vi: r.en for r in rows if r.context == context}
    found: dict[str, set[str]] = {}
    for r in rows:
        found.setdefault(r.vi, set()).add(r.en)
    return {vi: next(iter(en)) for vi, en in found.items() if len(en) == 1}


def value_map(column: str) -> dict[str, str]:
    """Vocabulary value -> English value for a ``table.column`` such as ``chung_tu.trang_thai``."""
    return {r.vi: r.en for r in load_glossary()
            if r.category in VALUE_CATEGORIES and r.context == column}


def case_vocab() -> dict[str, dict[str, str]]:
    """Case-specific names (approval types, caps, role codes, ...) by category."""
    out: dict[str, dict[str, str]] = {}
    with CASE_VOCABULARY.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out.setdefault(r["category"], {})[r["name"]] = r["en"]
    return out
