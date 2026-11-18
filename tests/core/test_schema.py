"""The core schema: parsed from the packaged JSON, rendered as DDL in schema ``core``."""

from __future__ import annotations

import json
import re
import tomllib
from importlib.resources import files
from pathlib import Path
from typing import Any

import psycopg
import pytest

from tonomyx.core import CORE_SCHEMA_NAME, Column, load_core_schema, render_ddl
from tonomyx.core.db import PLATFORM_RULES_SQL, reset_core

REPO = Path(__file__).resolve().parents[2]
BENCH_SCHEMA = REPO / "data" / "bench_v1" / "core_schema.json"
PACKAGED_SCHEMA = REPO / "tonomyx" / "core" / "core_schema.json"

ELEVEN = {
    "partner",
    "item",
    "employee",
    "budget",
    "kb_article",
    "case_file",
    "document",
    "document_line",
    "approval",
    "payment",
    "event",
}


def test_core_schema_name() -> None:
    assert CORE_SCHEMA_NAME == "core"


def test_packaged_schema_is_the_bench_schema_byte_for_byte() -> None:
    assert PACKAGED_SCHEMA.read_bytes() == BENCH_SCHEMA.read_bytes()


def test_load_core_schema_has_the_eleven_tables() -> None:
    assert set(load_core_schema().tables) == ELEVEN


def test_columns_carry_type_key_nullability_and_reference() -> None:
    schema = load_core_schema()
    document = {c.name: c for c in schema.tables["document"]}
    assert document["doc_id"] == Column("doc_id", "text", pk=True, nullable=False, fk=None)
    assert document["source_doc_id"] == Column(
        "source_doc_id", "text", pk=False, nullable=True, fk="document.doc_id"
    )
    assert document["created_by"].nullable is False
    event_id = schema.tables["event"][0]
    assert (event_id.name, event_id.type, event_id.pk) == ("id", "int", True)


def test_schema_sections_are_parsed() -> None:
    schema = load_core_schema()
    assert "Approved" in schema.vocab["approval.status"]
    assert schema.event_kinds[0] == "DRAFTED" and "PAID" in schema.event_kinds
    assert schema.append_only == ("event",)
    assert schema.money_base["item"] == ("unit_price", "max_discount")
    assert schema.derived["document"] == ("vat_amount", "total_amount")


def test_unknown_column_type_is_rejected(tmp_path: Path) -> None:
    raw = json.loads(BENCH_SCHEMA.read_text(encoding="utf-8"))
    raw["tables"]["case_file"][1]["type"] = "varchar"
    bad = tmp_path / "core_schema.json"
    bad.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="varchar"):
        load_core_schema(bad)


def test_render_ddl_names_only_schema_core() -> None:
    ddl = render_ddl(load_core_schema())
    created = re.findall(r"CREATE TABLE (\S+)", ddl)
    # The eleven tables of the JSON, plus the platform's own core.money_source.
    assert sorted(created) == sorted(f"core.{t}" for t in ELEVEN | {"money_source"})
    assert "public." not in ddl
    # An append-only table's int key has no default: the platform's event trigger
    # draws it from the table's own sequence, so a caller cannot choose it.
    assert re.search(r"\bid integer NOT NULL\b", ddl)
    assert "CREATE SEQUENCE core.event_id_seq OWNED BY core.event.id;" in ddl
    assert "'Approved'" in ddl


def test_master_and_append_only_tables_in_triggers_match_the_schema() -> None:
    """platform_rules.sql names its tables; they must agree with the JSON."""
    raw = json.loads(PACKAGED_SCHEMA.read_text(encoding="utf-8"))
    masters = {t for t, kind in raw["classification"].items() if kind == "master"}
    rules = PLATFORM_RULES_SQL.read_text(encoding="utf-8")
    guarded = set(
        re.findall(r"pr5_master_\w+ BEFORE INSERT OR UPDATE OR DELETE ON core\.(\w+)", rules)
    )
    assert guarded == masters
    append_only = set(re.findall(r"pr6_append_only BEFORE UPDATE OR DELETE ON core\.(\w+)", rules))
    assert append_only == set(raw["append_only"])


def test_money_sources_in_triggers_match_the_master_money_bases() -> None:
    """Rule 3 accepts any money_base column of a master table; the SQL names them."""
    raw = json.loads(PACKAGED_SCHEMA.read_text(encoding="utf-8"))
    expected = {
        (table, column)
        for table, columns in raw["money_base"].items()
        if raw["classification"][table] == "master"
        for column in columns
    }
    rules = PLATFORM_RULES_SQL.read_text(encoding="utf-8")
    body = rules.split("CREATE FUNCTION core.master_money_value", 1)[1].split("$$;", 1)[0]
    named = set(re.findall(r"SELECT (\w+) FROM core\.(\w+)", body))
    assert {(t, c) for c, t in named} == expected


def test_package_ships_its_sql_and_json() -> None:
    """The wheel must carry the data files, not only the editable checkout."""
    package = files("tonomyx.core")
    assert package.joinpath("platform_rules.sql").is_file()
    assert package.joinpath("core_schema.json").is_file()
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    declared = data["tool"]["setuptools"]["package-data"]["tonomyx.core"]
    assert {"*.sql", "*.json"} <= set(declared)


def test_status_literals_in_triggers_belong_to_the_vocabulary() -> None:
    """A mistyped status literal in a trigger would silently never match."""
    vocab = {v for values in load_core_schema().vocab.values() for v in values}
    rules = re.sub(r"--[^\n]*", "", PLATFORM_RULES_SQL.read_text(encoding="utf-8"))
    compared = r"\bstatus\s*(?:=|IS\s+(?:NOT\s+)?DISTINCT\s+FROM)\s*'([^']*)'"
    listed = r"\bstatus\s+IN\s*\(([^)]*)\)"
    literals = set(re.findall(compared, rules)) | {
        s for group in re.findall(listed, rules) for s in re.findall(r"'([^']*)'", group)}
    assert literals, "expected the triggers to name status values"
    assert literals <= vocab


@pytest.mark.db
def test_ddl_creates_tables_in_core_only(
    core_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    rows = core_conn.execute(
        "SELECT table_schema, table_name FROM information_schema.tables WHERE table_name = ANY(%s)",
        (sorted(ELEVEN),),
    ).fetchall()
    assert {r["table_name"] for r in rows if r["table_schema"] == "core"} == ELEVEN
    # The test database may hold legacy canon tables in ``public`` (one named ``item``). None
    # of them, whatever its name, may carry the full column set of a core table: that would be
    # a core table created in the wrong schema.
    public: dict[str, set[str]] = {}
    for c in core_conn.execute(
        "SELECT table_name, column_name FROM information_schema.columns"
        " WHERE table_schema = 'public'"
    ):
        public.setdefault(c["table_name"], set()).add(c["column_name"])
    schema = load_core_schema()
    for name in sorted(ELEVEN):
        core_columns = {c.name for c in schema.tables[name]}
        assert [t for t, cols in public.items() if core_columns <= cols] == [], name
    assert core_conn.execute("SELECT to_regclass('core.money_source') AS t").fetchone() == {
        "t": "core.money_source"
    }


@pytest.mark.db
def test_reset_core_is_repeatable_and_empties_the_tables(
    seeded: psycopg.Connection[dict[str, Any]],
) -> None:
    reset_core(seeded)
    reset_core(seeded)
    row = seeded.execute("SELECT count(*) AS n FROM core.document").fetchone()
    assert row is not None and row["n"] == 0


@pytest.mark.db
def test_vocab_enforced(seeded: psycopg.Connection[dict[str, Any]]) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        seeded.execute("UPDATE core.document SET status = 'Finished' WHERE doc_id = 'PO-01'")
    seeded.rollback()


@pytest.mark.db
def test_foreign_keys_enforced(seeded: psycopg.Connection[dict[str, Any]]) -> None:
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        seeded.execute("UPDATE core.document SET source_doc_id = 'NO-SUCH' WHERE doc_id = 'PO-01'")
    seeded.rollback()
