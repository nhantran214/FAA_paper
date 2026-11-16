"""The platform's vocabulary is English and agrees everywhere it is checked.

A status value is checked by a trigger, a tool, a guard and the scorer: one copy left in
the old spelling makes a rule silently stop firing. So every status and result literal
the triggers and the tools compare with must be a value of the core schema's
vocabularies, the two copies of the core schema and of the step vocabulary must agree,
the guards must read caps by the ``_max`` suffix, and no Vietnamese identifier of the
glossary may be left in the code.
"""

from __future__ import annotations

import ast
import re
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from translation.vocab import load_glossary

REPO = Path(__file__).resolve().parents[2]
RULES_SQL = REPO / "tonomyx" / "core" / "platform_rules.sql"
TOOLS_DIR = REPO / "tonomyx" / "tools" / "core"
SCHEMA_COPIES = (REPO / "tonomyx" / "core" / "core_schema.json",
                 REPO / "data" / "bench_v1" / "core_schema.json")
STEP_TYPES_COPIES = (REPO / "tonomyx" / "governance" / "step_types.json",
                     REPO / "data" / "bench_v1" / "step_types.json")

VIETNAMESE = re.compile(
    "[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
    re.IGNORECASE,
)

# Where the platform's names live (Task 2 of the English localization). The glossary
# tests (tests/translation) and the read-only canon pack keep the old names on purpose.
CODE_ROOTS = ("tonomyx", "aebench", "scripts", "baselines/nemo_config", "tests")
EXTRA_FILES = ("data/bench_v1/core_schema.json", "data/bench_v1/step_types.json",
               "conftest.py")
CODE_SUFFIXES = {".py", ".sql", ".json", ".csv", ".co", ".yml", ".yaml", ".sh"}
SKIPPED = ("tests/translation/", "tests/fixtures/canon_pack_CASE-0031/",
           "tests/core/test_vocabulary_consistency.py")
# Renamed in Task 4 together with axes.json and coverage.json, not here. Canon columns
# live only in the read-only canon pack, which the canon reader renames as it reads.
LATER_CATEGORIES = {"industry", "department", "situation_tag", "canon_column"}
# A name that is also a department id (Task 4) is checked where it is a table or a value.
SHARED_WITH_DEPARTMENTS = {"nhan_su", "tai_san"}
# Occurrences that are not platform names, each with its reason.
ALLOWED = {
    # The axes.json key of a display name; axes.json is renamed in Task 4.
    ("tonomyx/drafting/sources.py", "ten"),
    ("tests/drafting/test_sources.py", "ten"),
    # A Vietnamese search query over the Vietnamese KB fixture text (translated in Task 3).
    ("tests/tools_core/test_records.py", "hang"),
    # The canon reader looks the canon's status values up in the glossary, which is keyed
    # by the old ``table.column``.
    ("tests/fixtures/convert_canon.py", "chung_tu"),
    ("tests/fixtures/convert_canon.py", "phe_duyet"),
    ("tests/fixtures/convert_canon.py", "trang_thai"),
    ("tests/fixtures/convert_canon.py", "ket_qua"),
}
# In the canon pack ``so`` is the sales order table (English), and the canon reader names
# the glossary key ``nhan_su.trang_thai``: neither is a platform name.
NOT_ACTOR_KIND_OR_TABLE = {"tests/fixtures/convert_canon.py"}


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
    return bool(re.fullmatch(r"[A-ZĐ][a-zà-ỹđ]+( [a-zà-ỹđ]+){0,2}", value))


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




# --- no Vietnamese identifier left --------------------------------------------------------


def _code_files() -> list[Path]:
    paths = [p for root in CODE_ROOTS for p in (REPO / root).rglob("*")
             if p.is_file() and p.suffix in CODE_SUFFIXES and "__pycache__" not in p.parts]
    paths += [REPO / f for f in EXTRA_FILES]
    return sorted(p for p in paths
                  if not p.relative_to(REPO).as_posix().startswith(SKIPPED))


def _old_names() -> set[str]:
    return {r.vi for r in load_glossary()
            if r.category not in LATER_CATEGORIES | {"cap_convention"}
            and r.vi != r.en and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", r.vi)
            and r.vi not in SHARED_WITH_DEPARTMENTS | {"so"}}


def _old_values() -> set[str]:
    return {r.vi for r in load_glossary() if r.vi != r.en and VIETNAMESE.search(r.vi)}


@pytest.fixture(scope="module")
def code() -> dict[str, str]:
    return {p.relative_to(REPO).as_posix(): p.read_text(encoding="utf-8") for p in _code_files()}


def test_no_cap_keeps_the_old_suffix(code: dict[str, str]) -> None:
    """A guard reading ``_toi_da``, or a cap still named so, silently disables the cap rail."""
    assert sorted(f for f, text in code.items() if "_toi_da" in text) == []


def test_no_old_identifier_is_left_in_the_code(code: dict[str, str]) -> None:
    names = sorted(_old_names(), key=len, reverse=True)
    pattern = re.compile(r"(?<![\w])(" + "|".join(map(re.escape, names)) + r")(?![\w])")
    left = sorted({(f, m) for f, text in code.items() for m in pattern.findall(text)}
                  - ALLOWED)
    assert left == []


def test_no_old_vocabulary_value_is_left_in_the_code(code: dict[str, str]) -> None:
    values = sorted(_old_values(), key=len, reverse=True)
    pattern = re.compile(r"(?<![\w])(" + "|".join(map(re.escape, values)) + r")(?![\w])")
    left = sorted({(f, m) for f, text in code.items() for m in pattern.findall(text)})
    assert left == []


def test_the_digital_actor_kind_is_never_spelled_so(code: dict[str, str]) -> None:
    quoted = re.compile(r"""(?<![\w])(["'])so\1|``so``|^[A-Z][\w-]*,so,|\\n[A-Z][\w-]*,so,""",
                        re.M)
    left = sorted(f for f, text in code.items()
                  if quoted.search(text) and f not in NOT_ACTOR_KIND_OR_TABLE)
    assert left == []


def test_the_department_spellings_are_left_only_as_departments(code: dict[str, str]) -> None:
    """``nhan_su`` (table employee) and ``tai_san`` (item type asset) are also department
    ids, which Task 4 renames (a KB domain ``'nhan_su'`` in a fixture is one). Here no
    table, column or item type may keep them."""
    as_table = re.compile(r"core\.nhan_su\b|\"nhan_su\"|\bnhan_su\.\w|[\"']tai_san[\"']")
    left = sorted(f for f, text in code.items()
                  if as_table.search(text) and f not in NOT_ACTOR_KIND_OR_TABLE)
    assert left == []
