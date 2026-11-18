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


CAP_SUFFIX_VI = "_toi_da"
CAP_SUFFIX_EN = "_max"


def rename_cap(name: str) -> str:
    """Swap the cap suffix: ``<field>_toi_da`` -> ``<field>_max``.

    Only the suffix is renamed; translate the field part separately. A name that already
    ends in ``_max`` is returned unchanged. A cap that does not end in ``_toi_da``
    (``han_muc_don_mua``) is not handled here (a ``ValueError``): its English name comes from
    ``case_vocab()["cap"]``.
    """
    if name.endswith(CAP_SUFFIX_EN):
        return name
    if not name.endswith(CAP_SUFFIX_VI):
        raise ValueError(f"cap {name!r} does not end in {CAP_SUFFIX_VI!r}")
    return name[: -len(CAP_SUFFIX_VI)] + CAP_SUFFIX_EN


def identifier_map(context: str | None = None, category: str | None = None) -> dict[str, str]:
    """Vietnamese identifier -> English identifier.

    ``context`` selects the rows whose context equals it exactly (a table name for
    columns, ``roles.csv``, ``policy.json``, ...); ``category`` selects a glossary category
    (``actor_kind``, ``tool_arg``, ``industry``, ...), for categories whose context string
    is not a usable key. Both may be given.

    With neither, only names that are safe to replace blindly: a name with one English
    meaning and one role (category) across ALL rows, value rows included, and not an
    actor kind. So ``loai``, ``trang_thai``, ``hang``, ``tai_san``, ``nhan_su`` and
    ``so`` are absent. With a filter, a name that still has two meanings inside it is also left out.
    """
    rows = [r for r in load_glossary() if r.category not in RULE_CATEGORIES]
    scope = [r for r in rows
             if (context is None or r.context == context)
             and (category is None or r.category == category)]
    if context is None and category is None:
        scope = [r for r in scope if r.category != "actor_kind"]
        names = rows
    else:
        if category is None:
            scope = [r for r in scope if r.category not in VALUE_CATEGORIES]
        names = scope
    # Without a filter a name is also unsafe when it plays several roles (``trang_thai``
    # is a column, a step parameter and a tool argument): it is context-dependent.
    found: dict[str, set[object]] = {}
    for r in names:
        key = r.en if (context or category) else (r.category, r.en)
        found.setdefault(r.vi, set()).add(key)
    return {r.vi: r.en for r in scope if len(found[r.vi]) == 1}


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


# Role-code parts the approver rows of the case vocabulary do not show: the digital employee
# (``DE``) keeps its code, the coordinator (``DP``) is ``COORD``, and the outside parties are
# ``NCC`` -> ``SUP`` (supplier), ``NG`` -> ``EXT`` (external), ``KH`` -> ``CUS`` (customer).
ROLE_PART_EXTRAS = {"DE": "DE", "DP": "COORD", "NCC": "SUP", "NG": "EXT", "KH": "CUS"}


def role_part_map() -> dict[str, str]:
    """Vietnamese role-code part -> English part (``KT`` -> ``ACC``, ``MH`` -> ``PUR``).

    Derived from the ``approver_role_code`` rows of the case vocabulary, which use one English
    abbreviation per part, plus ``ROLE_PART_EXTRAS``. Numeric parts are not listed: they stay.
    """
    parts: dict[str, str] = dict(ROLE_PART_EXTRAS)
    for vi, en in case_vocab().get("approver_role_code", {}).items():
        vi_parts, en_parts = vi.split("-"), en.split("-")
        if len(vi_parts) != len(en_parts):
            continue
        for a, b in zip(vi_parts, en_parts, strict=True):
            if not a.isdigit():
                parts.setdefault(a, b)
    return parts


def rename_role_code(code: str) -> str | None:
    """The English role code: the whole code when the vocabulary lists it, else part by part
    (``DE-MH`` -> ``DE-PUR``). Numeric parts and parts that are already English stay.
    None when a part is unknown."""
    whole = case_vocab().get("approver_role_code", {})
    if code in whole:
        return whole[code]
    parts = role_part_map()
    english = set(parts.values())
    out = []
    for part in code.split("-"):
        if part.isdigit() or part in english:
            out.append(part)
        elif part in parts:
            out.append(parts[part])
        else:
            return None
    return "-".join(out)
