"""The glossary and the case vocabulary are complete, unambiguous and well formed."""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from pathlib import Path

import pytest

from translation.vocab import (CAP_SUFFIX_EN, CAP_SUFFIX_VI, RULE_CATEGORIES, VALUE_CATEGORIES, case_vocab, identifier_map,
                               load_glossary, rename_cap, value_map)

ROOT = Path(__file__).resolve().parents[2]
SNAKE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")
ROLE_CODE = re.compile(r"^[A-Z]+(-[A-Z0-9]+)*$")
# Spellings of one role (GD/GĐ, CNTT/IT, PL/PC) deliberately share an English code.
SYNONYM_CATEGORIES = {"approver_role_code"}


def _rows(name: str) -> list[dict[str, str]]:
    with (ROOT / "translation" / "inventory" / name).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_every_scanned_identifier_has_a_glossary_row() -> None:
    known = {r.vi for r in load_glossary()}
    missing = [r["identifier"] for r in _rows("identifiers.csv") if r["identifier"] not in known]
    assert not missing


def test_platform_rows_added_after_the_scan_are_present() -> None:
    known = {(r.category, r.vi): r.en for r in load_glossary()}
    assert known[("table", "nguon_tien")] == "money_source"
    assert known[("column", "buoc")] == "step"
    assert known[("column", "ghi_chu")] == "note"
    assert known[("constant", "PLATFORM_RULES_VI")] == "PLATFORM_RULES_TEXT"
    assert identifier_map("nguon_tien") == {"case_id": "case_id", "ten": "name",
                                            "gia_tri": "value"}


def test_no_two_names_share_english_within_a_context() -> None:
    seen: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    clashes = []
    for r in load_glossary():
        if "same English" in r.notes:
            continue
        key = (r.category, r.context)
        if r.en in seen[key] and seen[key][r.en] != r.vi:
            clashes.append((r.context, seen[key][r.en], r.vi, r.en))
        seen[key][r.en] = r.vi
    assert not clashes


def test_every_en_is_non_empty_and_identifiers_are_snake_case() -> None:
    for r in load_glossary():
        assert r.en, r
        if r.category in VALUE_CATEGORIES | RULE_CATEGORIES:
            continue
        if r.category == "constant":
            assert re.fullmatch(r"[A-Z][A-Z0-9_]*", r.en), r
        else:
            assert SNAKE.match(r.en), r


def test_doc_types_and_industries_are_snake_case() -> None:
    for r in load_glossary():
        if r.category in {"doc_type", "industry", "department", "situation_tag"}:
            assert SNAKE.match(r.en), r


def test_case_vocabulary_has_english_for_every_row() -> None:
    rows = _rows("case_vocabulary.csv")
    assert rows
    assert all(r["en"] for r in rows)
    for r in rows:
        if r["category"] == "cap":
            assert r["en"].endswith("_max") == r["name"].endswith("_toi_da"), r
            assert SNAKE.match(r["en"]), r
        elif r["category"] == "approver_role_code":
            assert ROLE_CODE.match(r["en"]), r
        elif r["category"] in {"approval_type", "tolerance", "role_kind", "drafts_table",
                               "data_file"}:
            assert SNAKE.match(r["en"]), r
        elif r["category"] == "data_column":
            table, column = r["en"].split(".")
            assert SNAKE.match(table) and SNAKE.match(column), r


def test_case_vocabulary_is_one_to_one_within_a_category() -> None:
    for category, mapping in case_vocab().items():
        if category in SYNONYM_CATEGORIES:
            continue
        assert len(set(mapping.values())) == len(mapping), category


def test_one_vietnamese_abbreviation_maps_to_one_english_abbreviation() -> None:
    parts: dict[str, set[str]] = defaultdict(set)
    for vi, en in case_vocab()["approver_role_code"].items():
        vi_parts, en_parts = vi.split("-"), en.split("-")
        assert len(vi_parts) == len(en_parts), vi
        for a, b in zip(vi_parts, en_parts):
            parts[a].add(b)
    assert {a: b for a, b in parts.items() if len(b) > 1} == {}


def test_case_vocabulary_agrees_with_the_glossary() -> None:
    cv = case_vocab()
    assert cv["data_file"] == {k: v for k, v in identifier_map("core_schema.tables").items()
                               if k in cv["data_file"]}
    assert cv["role_kind"]["so"] == "digital"
    assert cv["tolerance"]["gio_cong"] == "work_hours"
    assert cv["approval_type"]["don_mua"] == value_map("chung_tu.loai_ct")["don_mua"]
    assert cv["data_column"]["doi_tac.ma_dt"] == "partner.partner_id"


def test_loaders_resolve_by_context() -> None:
    assert identifier_map("doi_tac")["loai"] == "type"
    assert identifier_map("roles.csv")["loai"] == "kind"
    assert "loai" not in identifier_map()
    assert identifier_map()["nguon_tien"] == "money_source"
    assert value_map("chung_tu.trang_thai")["Đã duyệt"] == "Approved"
    assert value_map("hang_hoa.loai")["hang"] == "goods"
    assert value_map("no.such.column") == {}


@pytest.mark.parametrize("name", ["so", "hang", "tai_san", "nhan_su", "loai", "trang_thai"])
def test_context_free_map_never_holds_an_ambiguous_name(name: str) -> None:
    assert name not in identifier_map()


def test_identifier_map_filters_by_category() -> None:
    assert identifier_map(category="actor_kind") == {
        "dieu_phoi": "coordinator", "so": "digital", "nguoi": "human", "ngoai": "external"}
    tool_args = identifier_map(category="tool_arg")
    assert tool_args["ma_ct"] == "doc_id" and tool_args["stk_nhan"] == "payee_account"
    assert identifier_map(category="department")["nhan_su"] == "hr"
    assert identifier_map(category="table")["nhan_su"] == "employee"
    assert identifier_map("doi_tac", category="column")["loai"] == "type"
    assert identifier_map(category="industry")["ban_le"] == "retail"


def test_cap_suffix_rule() -> None:
    assert (CAP_SUFFIX_VI, CAP_SUFFIX_EN) == ("_toi_da", "_max")
    assert rename_cap("chiet_khau_toi_da") == "chiet_khau_max"
    assert rename_cap("discount_max") == "discount_max"
    with pytest.raises(ValueError):
        rename_cap("han_muc_don_mua")
