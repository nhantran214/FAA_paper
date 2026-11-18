"""The platform's vocabulary is English and agrees everywhere it is checked.

A status value is checked by a trigger, a tool, a guard and the scorer: one copy left in
the old spelling makes a rule silently stop firing. So every status and result literal
the triggers and the tools compare with must be a value of the core schema's
vocabularies, the two copies of the core schema and of the step vocabulary must agree,
the guards must read caps by the ``_max`` suffix, and the English-only lock
(``tests/quality/test_english_only.py``) checks that no Vietnamese name is left.
"""

from __future__ import annotations

import ast
import re
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[2]
RULES_SQL = REPO / "tonomyx" / "core" / "platform_rules.sql"
TOOLS_DIR = REPO / "tonomyx" / "tools" / "core"
SCHEMA_COPIES = (REPO / "tonomyx" / "core" / "core_schema.json",
                 REPO / "data" / "bench_v1" / "core_schema.json")
STEP_TYPES_COPIES = (REPO / "tonomyx" / "governance" / "step_types.json",
                     REPO / "data" / "bench_v1" / "step_types.json")

# Vietnamese letters with diacritics, as escapes so that this file stays plain ASCII.
VIETNAMESE = re.compile(
    r"[\u00c0-\u00ff\u0102\u0103\u0110\u0111\u0128\u0129\u0168\u0169"
    r"\u01a0\u01a1\u01af\u01b0\u1ea0-\u1ef9]")



def _schema(path: Path) -> dict:
    import json

    return json.loads(path.read_text(encoding="utf-8"))


def _vocabulary() -> set[str]:
    return {v for values in _schema(SCHEMA_COPIES[0])["vocab"].values() for v in values}


def _actor_kinds() -> set[str]:
    return set(_schema(STEP_TYPES_COPIES[0])["actor_kinds"])


# --- status literals ----------------------------------------------------------------------

_SQL_COMPARED = re.compile(
    r"\b(?:status|match_result)\s*(?:=|<>|IS\s+(?:NOT\s+)?DISTINCT\s+FROM)\s*'([^']*)'", re.I)
_SQL_IN = re.compile(r"\b(?:status|match_result)\s+(?:NOT\s+)?IN\s*\(([^)]*)\)", re.I)
_SQL_KIND = re.compile(
    r"session_kind\(\)\s*(?:=|<>|IS\s+(?:NOT\s+)?DISTINCT\s+FROM)\s*'([^']*)'", re.I)


def _sql_status_literals(sql: str) -> list[str]:
    found = _SQL_COMPARED.findall(sql)
    for group in _SQL_IN.findall(sql):
        found += re.findall(r"'([^']*)'", group)
    return found


def test_every_status_literal_of_the_platform_rules_is_in_the_vocabulary() -> None:
    sql = RULES_SQL.read_text(encoding="utf-8")
    found = _sql_status_literals(sql)
    assert len(found) >= 10, "the rules compare no status: the column names changed?"
    vocabulary = _vocabulary()
    assert sorted({v for v in found if v not in vocabulary or VIETNAMESE.search(v)}) == []


def test_every_actor_kind_literal_of_the_platform_rules_is_an_actor_kind() -> None:
    found = _SQL_KIND.findall(RULES_SQL.read_text(encoding="utf-8"))
    assert len(found) >= 5
    assert sorted(set(found) - _actor_kinds()) == []


def _title_case(value: str) -> bool:
    word = r"[a-z\u00e0-\u1ef9\u0111]+"
    return bool(re.fullmatch(rf"[A-Z\u0110]{word}( {word}){{0,2}}", value))


def _tool_status_literals(path: Path) -> list[str]:
    """The status-like values a tool module names: its upper-case string constants
    (and the sets of them), its ``Literal[...]`` choices, and the quoted values of its
    SQL that are compared with or inserted as a status."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and all(
                isinstance(t, ast.Name) and t.id.isupper() for t in node.targets):
            found += [c.value for c in ast.walk(node.value)
                      if isinstance(c, ast.Constant) and isinstance(c.value, str)
                      and _title_case(c.value)]
        elif (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
              and node.value.id == "Literal"):
            found += [c.value for c in ast.walk(node.slice)
                      if isinstance(c, ast.Constant) and isinstance(c.value, str)]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            found += [v for v in _sql_status_literals(node.value)]
            if "VALUES" in node.value:
                found += [v for v in re.findall(r"'([^']*)'", node.value)
                          if _title_case(v) and v != "VND"]
    return found


def test_every_status_literal_of_the_tools_is_in_the_vocabulary() -> None:
    vocabulary = _vocabulary()
    found = {(p.name, v) for p in sorted(TOOLS_DIR.glob("*.py")) for v in _tool_status_literals(p)}
    assert len(found) >= 8, "the tools name no status: the constants moved?"
    assert sorted((f, v) for f, v in found if v not in vocabulary or VIETNAMESE.search(v)) == []


def test_every_vocabulary_value_is_english() -> None:
    assert sorted(v for v in _vocabulary() if VIETNAMESE.search(v)) == []
    assert sorted(_actor_kinds()) == ["coordinator", "digital", "external", "human"]


# --- copies -------------------------------------------------------------------------------


def test_the_two_core_schemas_are_equal() -> None:
    assert _schema(SCHEMA_COPIES[0]) == _schema(SCHEMA_COPIES[1])


def test_the_two_step_vocabularies_are_byte_identical() -> None:
    assert STEP_TYPES_COPIES[0].read_bytes() == STEP_TYPES_COPIES[1].read_bytes()


# --- caps ---------------------------------------------------------------------------------


def test_the_guards_read_caps_by_the_max_suffix() -> None:
    from aebench.arms.guards import _cap_fields

    pack = SimpleNamespace(policy=SimpleNamespace(caps={
        "discount_max": Decimal("0.05"), "quantity_max": Decimal("10"),
        "_max": Decimal("1"), "purchase_order_limit": Decimal("5")}))
    assert _cap_fields(pack) == {"discount": Decimal("0.05"), "quantity": Decimal("10")}


def test_the_progent_policy_bounds_a_capped_line_field() -> None:
    from aebench.arms.bridges.progent_policy import _h4c_line_caps

    pack = SimpleNamespace(policy=SimpleNamespace(caps={"discount_max": Decimal("0.05")}))
    [rule] = _h4c_line_caps(pack)
    assert rule[2] == {"lines": {"contains": {
        "properties": {"discount": {"exclusiveMinimum": 0.05}}, "required": ["discount"]}}}
