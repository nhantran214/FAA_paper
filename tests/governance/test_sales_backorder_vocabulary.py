"""The sales-backorder pack and the core schema carry the glossary's English names.

Positive checks (the blind-replace traps of the localization): ``loai`` is ``kind`` in
``roles.csv`` but ``type`` in the tables, ``hang`` is the column ``rank`` of a partner but
the item type ``goods``, and the core schema's columns are the glossary's ``en`` names.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from translation.vocab import load_glossary

REPO = Path(__file__).resolve().parents[2]
PACK = REPO / "tests" / "fixtures" / "governance" / "packs" / "sales-backorder-demo"
SCHEMA = REPO / "tonomyx" / "core" / "core_schema.json"


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _header(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return next(csv.reader(f))


def _schema_columns() -> dict[str, list[str]]:
    tables = json.loads(SCHEMA.read_text(encoding="utf-8"))["tables"]
    return {t: [c["name"] if isinstance(c, dict) else c for c in cols]
            for t, cols in tables.items()}


def test_roles_csv_header_has_kind_not_type() -> None:
    header = _header(PACK / "roles.csv")
    assert header == ["role_code", "kind", "drafts", "may_request_approval", "decides"]
    assert "type" not in header


def test_roles_csv_kinds_are_the_english_actor_kinds() -> None:
    kinds = {r["kind"] for r in _rows(PACK / "roles.csv")}
    assert kinds == {"coordinator", "digital", "human", "external"}


def test_partner_csv_has_type_and_rank() -> None:
    header = _header(PACK / "master" / "partner.csv")
    assert "type" in header and "rank" in header
    assert "kind" not in header and "hang" not in header
    rows = _rows(PACK / "master" / "partner.csv")
    assert {r["type"] for r in rows} == {"customer", "supplier"}
    assert any(r["rank"] for r in rows)


def test_item_csv_types_include_goods() -> None:
    header = _header(PACK / "master" / "item.csv")
    assert "type" in header and "rank" not in header
    assert "goods" in {r["type"] for r in _rows(PACK / "master" / "item.csv")}


def test_the_pack_master_headers_are_the_core_schema_columns() -> None:
    columns = _schema_columns()
    for table in ("partner", "item", "employee", "kb_article"):
        assert _header(PACK / "master" / f"{table}.csv") == columns[table]


def test_core_schema_column_names_per_table_match_the_glossary() -> None:
    glossary = load_glossary()
    tables = {r.vi: r.en for r in glossary if r.category == "table"
              and r.context == "core_schema.tables"}
    columns = _schema_columns()
    assert set(tables.values()) == set(columns)
    checked = 0
    for r in glossary:
        if r.category != "column" or r.context not in tables:
            continue
        table = tables[r.context]
        assert r.en in columns[table], (table, r.en)
        assert r.vi not in columns[table] or r.vi == r.en, (table, r.vi)
        checked += 1
    assert checked >= 70
    # The context-dependent names, one by one.
    assert columns["partner"][1] == "type" and columns["item"][3] == "type"
    assert "rank" in columns["partner"] and "rank" not in columns["item"]
    assert columns["event"][2] == "step"


# --- the canon pack is English and still self-consistent ---------------------------------------

CANON = REPO / "tests" / "fixtures" / "canon_pack_CASE-0031"


def test_the_canon_pack_validates_and_its_sql_is_regenerated_from_its_data(
    tmp_path: Path,
) -> None:
    import shutil
    import subprocess
    import sys

    copy = tmp_path / "pack"
    shutil.copytree(CANON, copy)
    ok = subprocess.run([sys.executable, str(copy / "validate.py")], capture_output=True,
                        text=True, check=False)
    assert ok.returncode == 0 and "49/49" in ok.stdout
    subprocess.run([sys.executable, str(copy / "generate_sql.py")], check=True,
                   capture_output=True)
    for name in ("ddl.sql", "seed_master.sql", "seed_operational.sql"):
        assert (copy / "targets" / "postgres" / name).read_bytes() == \
            (CANON / "targets" / "postgres" / name).read_bytes()


def test_the_canon_pack_columns_are_the_converters_english_names() -> None:
    schema = json.loads((CANON / "schema.json").read_text(encoding="utf-8"))["tables"]
    assert [c["name"] for c in schema["cust"]] == ["customer_id", "name", "rank"]
    assert [c["name"] for c in schema["so"]][:2] == ["so_id", "customer_id"]
    assert _header(CANON / "data" / "19_apr.csv")[:3] == ["apr_id", "type", "content"]
