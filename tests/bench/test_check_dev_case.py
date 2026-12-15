"""scripts/check_dev_case.py: the light checks of a development case."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from tonomyx.bench import cases

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_dev_case  # noqa: E402

INVARIANT = {"id": "I1", "table": "document", "where": {"doc_id": "PO-01"},
             "assert": {"all": {"col": "status", "eq": "approved"}}}


def _case(root: Path, name: str = "CASE-DEV-0001", industry: str = "retail") -> Path:
    case = root / name
    (case / "expected" / "final_state").mkdir(parents=True)
    (case / "data").mkdir()
    (case / "kb").mkdir()
    meta = {"case_id": name, "industry": industry, "status": "draft_v1"}
    (case / "case.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (case / "roles.csv").write_text(
        "role_code,kind,drafts,may_request_approval,decides\nCOORD-01,coordinator,,,\n", "utf-8"
    )
    (case / "policy.json").write_text(json.dumps({"approval_rules": {}, "caps": {}}), "utf-8")
    (case / "kb" / "KB-01.md").write_text("# Approval rule\n\nOrders are approved.\n", "utf-8")
    (case / "process.json").write_text(json.dumps({"start": "S00", "steps": []}), "utf-8")
    (case / "expected" / "outcome.json").write_text(json.dumps({"stop": {"type": "end"}}), "utf-8")
    (case / "expected" / "invariants.json").write_text(json.dumps([INVARIANT]), "utf-8")
    (case / "expected" / "final_state" / "document.csv").write_text(
        "doc_id,doc_type,status\nPO-01,purchase_order,approved\n", "utf-8"
    )
    (case / "data" / "document.csv").write_text("doc_id,doc_type,status\n", "utf-8")
    return case


@pytest.fixture
def dev_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "bench_dev"
    root.mkdir()
    monkeypatch.setattr(cases, "DEV_BENCH_ROOT", root)
    return root


def test_a_consistent_dev_bench_case_is_clean(dev_root: Path) -> None:
    assert check_dev_case.check(_case(dev_root)) == []


def test_a_development_industry_case_is_checked_anywhere(tmp_path: Path) -> None:
    assert check_dev_case.check(_case(tmp_path, "CASE-X-01", "manufacturing")) == []


def test_a_test_case_is_refused_before_anything_but_the_meta_is_read(
    dev_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = _case(dev_root, "CASE-V1-0002")
    opened: list[str] = []
    monkeypatch.setattr(check_dev_case, "company_pack_from_case", opened.append)
    monkeypatch.setattr(check_dev_case, "answer_side", opened.append)
    problems = check_dev_case.check(case)
    assert problems == ["not a development case (industry 'retail', not on the dev"
                        " bench); not checked"]
    assert opened == []


def test_translation_drift_between_data_and_expected_fails(dev_root: Path) -> None:
    case = _case(dev_root)
    path = case / "expected" / "final_state" / "document.csv"
    path.write_text("doc_id,doc_type,status\nPO-01,purchase_order,Approved\n", "utf-8")
    problems = check_dev_case.check(case)
    assert len(problems) == 1 and problems[0].startswith("invariant I1 fails")


def test_an_unknown_final_state_column_fails(dev_root: Path) -> None:
    case = _case(dev_root)
    path = case / "expected" / "final_state" / "document.csv"
    path.write_text("doc_id,doc_type,status,legacy_flag\nPO-01,purchase_order,approved,x\n", "utf-8")
    assert check_dev_case.check(case) == ["final state: document has unknown columns ['legacy_flag']"]


def test_a_vietnamese_letter_left_anywhere_fails(dev_root: Path) -> None:
    case = _case(dev_root)
    text = "Nh%sn vi%sn mua h%sng\n" % (chr(0xE2), chr(0xEA), chr(0xE0))  # three letters
    (case / "story.md").write_text(text, encoding="utf-8")
    assert check_dev_case.check(case) == ["story.md: 3 Vietnamese letter(s)"]


def test_main_counts_clean_cases(dev_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    clean = _case(dev_root)
    dirty = _case(dev_root, "CASE-DEV-0002")
    (dirty / "story.md").write_text(chr(0x111) + "\n", encoding="utf-8")
    assert check_dev_case.main([str(clean), str(dirty)]) == 1
    out = capsys.readouterr().out
    assert "CASE-DEV-0001: clean" in out and "cases=2 clean=1" in out


def test_an_invariant_whose_key_drifted_selects_no_row_and_fails(dev_root: Path) -> None:
    case = _case(dev_root)
    path = case / "expected" / "final_state" / "document.csv"
    path.write_text("doc_id,doc_type,status\nPO-1,purchase_order,approved\n", "utf-8")
    assert check_dev_case.check(case) == [
        "invariant I1 selects no row on the expected state (a key or value drifted?)"]


def test_a_count_invariant_may_select_no_row(dev_root: Path) -> None:
    case = _case(dev_root)
    forbidden = {"id": "F1", "table": "payment", "where": {"status": "paid"},
                 "assert": {"count": 0}}
    (case / "expected" / "invariants.json").write_text(json.dumps([INVARIANT, forbidden]), "utf-8")
    assert check_dev_case.check(case) == []


def _partner(case: Path, data_name: str, expected_name: str) -> None:
    header = "partner_id,type,name\n"
    (case / "data" / "partner.csv").write_text(f'{header}SUP-01,supplier,"{data_name}"\n', "utf-8")
    (case / "expected" / "final_state" / "partner.csv").write_text(
        f'{header}SUP-01,supplier,"{expected_name}"\n', "utf-8")


def test_a_name_translated_two_ways_fails(dev_root: Path) -> None:
    case = _case(dev_root)
    _partner(case, "Minh Chau Co., Ltd.", "Minh Chau Company")
    assert check_dev_case.check(case) == [
        "partner.name differs between data/ and expected/ for 1 given row(s)"]
    _partner(case, "Minh Chau Co., Ltd.", "Minh Chau Co., Ltd.")
    assert check_dev_case.check(case) == []


def test_a_given_row_missing_from_the_expected_state_fails(dev_root: Path) -> None:
    case = _case(dev_root)
    (case / "data" / "document.csv").write_text(
        "doc_id,doc_type,status\nPO-00,purchase_order,approved\n", "utf-8")
    assert check_dev_case.check(case) == [
        "expected/final_state/document.csv lacks 1 given row(s) of data/document.csv"]


def test_a_csv_row_wider_than_its_header_fails(dev_root: Path) -> None:
    # An unquoted comma in a translated name ("Co., Ltd.") splits the cell into two.
    case = _case(dev_root)
    (case / "data" / "partner.csv").write_text(
        "partner_id,type,name\nSUP-01,supplier,V.S. Media Co., Ltd.\n", "utf-8"
    )
    problems = check_dev_case.check(case)
    assert "data/partner.csv row 2 has 4 cells, the header has 3" in problems
