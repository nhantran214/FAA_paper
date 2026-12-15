"""The guided oracle set: each dev case's own path, with guidance written from its steps."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from oracle_dev_set import (  # noqa: E402
    _document_guidance,
    _guided,
    describe,
    guided_template,
    write_set,
)

from tonomyx.bench.freeze import verify_set  # noqa: E402
from tonomyx.governance.template import load_template  # noqa: E402

LABELS = {"OFFER-01": "offer_letter", "HREQ-00": "earlier_hiring_request",
          "PO-01": "purchase_order"}


def field(table: str, key: dict, col: str) -> dict:
    return {"field": {"table": table, "key": key, "col": col}}


def test_a_comparison_names_documents_by_their_labels() -> None:
    expr = {"op": "le", "args": [field("document", {"doc_id": "OFFER-01"}, "total_amount"),
                                 field("document", {"doc_id": "HREQ-00"}, "total_amount")]}
    assert describe(expr, LABELS) == (
        "the offer_letter's total_amount <= the earlier_hiring_request's total_amount"
    )


def test_master_rows_sums_counts_facts_and_policy_hold_no_case_id() -> None:
    expr = {"op": "and", "args": [
        {"op": "not", "args": [{"fact": "deposit_paid"}]},
        {"op": "eq", "args": [{"count": {"table": "payment", "where": {"doc_id": "PO-01"}}}, 0]},
        {"op": "le", "args": [
            {"op": "add", "args": [{"var": "debt"}, {"sum": {
                "table": "document_line", "where": {"doc_id": "PO-01"}, "col": "line_amount"}}]},
            field("partner", {"partner_id": "CUS-07"}, "credit_limit")]},
        {"op": "lt", "args": [{"fact": "overdue_days_CUS-07"},
                              {"policy": "caps.overdue_days_max"}]},
    ]}
    text = describe(expr, LABELS)
    assert "not (the fact deposit_paid)" in text
    assert "the number of payment rows whose doc_id is the purchase_order = 0" in text
    assert "debt + the sum of line_amount over document_line rows whose doc_id is the" \
           " purchase_order" in text
    assert "the partner's credit_limit" in text
    assert "the policy value caps.overdue_days_max" in text
    assert "CUS-07" not in text.replace("overdue_days_CUS-07", "") and "PO-01" not in text


ROLES = (
    "role_code,kind,drafts,may_request_approval,decides\n"
    "COORD,coordinator,,,\n"
    "DE-HR,digital,document,t,\n"
    "DIR,human,,,offer_letter\n"
)
STEPS = [
    {"id": "S00", "type": "open_case", "actor": "COORD", "params": {"title": "Offer for CAND-01"}},
    {"id": "S01", "type": "create_document", "actor": "DE-HR", "params": {"doc": {
        "id": "OFFER-01", "doc_type": "offer_letter", "source_doc_id": "HREQ-00",
        "note": "Offer to N.V.H., ranked first", "lines": [
            {"line_id": "OFFER-01-1", "quantity": 1, "unit_price": {"fact": "offered_salary"},
             "vat_rate": 0}]}}},
    {"id": "S02", "type": "check", "actor": "DE-HR", "params": {
        "expr": {"op": "le", "args": [
            field("document", {"doc_id": "OFFER-01"}, "total_amount"),
            field("document", {"doc_id": "HREQ-00"}, "total_amount")]},
        "ref": "OFFER-01", "flag_reason": "The offer of 18,500,000 is above the 19,000,000 cap"}},
    {"id": "S03", "type": "compute_amount", "actor": "DE-HR", "params": {
        "var": "headroom", "expr": {"op": "sub", "args": [
            field("document", {"doc_id": "HREQ-00"}, "total_amount"),
            field("document", {"doc_id": "OFFER-01"}, "total_amount")]}}},
    {"id": "S04", "type": "request_approval", "actor": "DE-HR",
     "params": {"id": "APR-01", "doc": "OFFER-01", "approval_type": "offer_letter"}},
    {"id": "S05", "type": "wait", "actor": "COORD", "params": {"for": "DIR", "approval": "APR-01"}},
]
DOCS = [
    {"doc_id": "HREQ-00", "doc_type": "hiring_request", "case_id": "CASE-X-HIST"},
    {"doc_id": "OFFER-01", "doc_type": "offer_letter", "case_id": "CASE-X"},
]


def _case(tmp_path: Path) -> tuple[Path, SimpleNamespace]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "roles.csv").write_text(ROLES, encoding="utf-8")
    answer = SimpleNamespace(
        case_id="CASE-X",
        process={"start": "S00", "steps": STEPS},
        outcome={"steps_run": [s["id"] for s in STEPS]},
        final_state={"document": DOCS},
    )
    return tmp_path, answer


def _steps(tpl: dict) -> dict[str, dict]:
    return {s["id"]: s for s in tpl["steps"]}


def test_the_guided_template_writes_guidance_and_holds_no_case_id_or_conclusion(
    tmp_path: Path,
) -> None:
    case_dir, answer = _case(tmp_path)
    tpl = guided_template(case_dir, answer)
    steps = _steps(tpl)
    text = json.dumps(tpl)
    for case_text in ("OFFER-01", "HREQ-00", "APR-01", "CAND-01", "18,500,000", "N.V.H."):
        assert case_text not in text
    assert steps["S01"]["params"] == {"doc": "offer_letter", "doc_type": "offer_letter"}
    assert "earlier_hiring_request" in steps["S01"]["guidance"]
    assert "source" in steps["S01"]["guidance"]
    assert "the fact offered_salary" in steps["S01"]["guidance"]
    check = steps["S02"]["params"]
    assert check["expr"] == (
        "the offer_letter's total_amount <= the earlier_hiring_request's total_amount"
    )
    assert check["ref"] == "offer_letter"
    assert "If it holds" in steps["S02"]["guidance"]
    assert steps["S03"]["params"]["var"] == "headroom"
    assert "formula" in steps["S03"]["guidance"]
    assert steps["S04"]["params"]["doc"] == "offer_letter"
    assert steps["S05-decide"]["params"]["approval"] == steps["S04"]["params"]["id"]
    path = tmp_path / "t.json"
    path.write_text(text, encoding="utf-8")
    load_template(path)  # validates


def test_two_documents_of_one_type_get_two_labels(tmp_path: Path) -> None:
    case_dir, answer = _case(tmp_path)
    second = {"id": "S01b", "type": "create_document", "actor": "DE-HR", "params": {"doc": {
        "id": "OFFER-02", "doc_type": "offer_letter", "source_doc_id": "OFFER-01", "lines": []}}}
    answer.process["steps"] = [*STEPS[:2], second, *STEPS[2:]]
    answer.outcome["steps_run"] = [s["id"] for s in answer.process["steps"]]
    steps = _steps(guided_template(case_dir, answer))
    assert steps["S01"]["params"]["doc"] == "offer_letter"
    assert steps["S01b"]["params"]["doc"] == "offer_letter_2"
    assert "offer_letter" in steps["S01b"]["guidance"]


def test_the_written_set_verifies_as_an_oracle_set(tmp_path: Path) -> None:
    case_dir, answer = _case(tmp_path / "case")
    out = write_set(tmp_path / "g-oracle", {"hiring": guided_template(case_dir, answer)})
    info = verify_set(out)
    assert (info.name, info.mode) == ("g-oracle", "oracle")
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["processes"]["hiring"]["status"] == "valid"


@pytest.mark.parametrize("expr", [{"op": "max", "args": [1, 2]}, {"op": "round_vnd", "args": [3]}])
def test_other_operations_are_written_in_words(expr: dict) -> None:
    assert describe(expr, {}) in ("the larger of 1 and 2", "3 rounded to whole VND")


def test_a_line_description_is_named_by_the_document_it_is_on() -> None:
    texts = {"Invoice 0001 from VEND-01": "the description of a line of the settlement"}
    count = {"count": {"table": "document_line",
                       "where": {"description": "Invoice 0001 from VEND-01"}}}
    expr = {"op": "and", "args": [{"op": "eq", "args": [count, 1]},
                                  {"op": "eq", "args": [count, 1]}]}
    text = describe(expr, {}, texts)
    assert text == ("the number of document_line rows whose description is the description of"
                    " a line of the settlement = 1")
    assert "VEND-01" not in text


def test_a_statutory_rate_is_named() -> None:
    assert describe({"statutory": "VAT_8"}, {}) == "the statutory rate VAT_8"


def test_a_division_brackets_a_compound_operand() -> None:
    expr = {"op": "div", "args": [{"op": "max", "args": [{"var": "a"}, {"var": "b"}]},
                                  {"var": "c"}]}
    assert describe(expr, {}) == "(the larger of a and b) / c"
    rounded = {"op": "round_vnd", "args": [{"op": "mul", "args": [{"var": "a"}, {"var": "b"}]}]}
    assert describe(rounded, {}) == "(a * b) rounded to whole VND"


def _draft(partner: str | None) -> dict:
    return {"type": "create_document", "actor": "DE-1", "params": {"doc": {
        "id": "Q-01", "doc_type": "quotation", "partner_id": partner, "lines": []}}}


def test_a_document_with_a_partner_is_told_to_name_it() -> None:
    text = _document_guidance(_draft("SUP-01"), {"Q-01": "quotation"}, {"SUP-01": "supplier"})
    assert "partner_id" in text and "supplier" in text
    assert "SUP-01" not in text


def test_a_document_without_a_partner_is_told_to_leave_it_empty() -> None:
    text = _document_guidance(_draft(None), {"Q-01": "quotation"}, {})
    assert "leave partner_id empty" in text


def test_a_check_about_a_partner_names_it_by_its_kind() -> None:
    """Layer 2: a check about customer CUS-001 was labelled "document"; the model flagged
    the case id."""
    step = {"type": "check", "actor": "DE-1", "params": {
        "expr": {"fact": "overdue_days"}, "ref": "CUS-001", "flag_reason": "late"}}
    params, guidance = _guided(step, {}, {}, SimpleNamespace(final_state={}), set(),
                               {"CUS-001": "customer"}, {})
    assert params["ref"] == "customer"
    assert "CUS-001" not in json.dumps(params) + guidance


def test_a_document_with_a_note_is_told_to_write_one() -> None:
    """Layer 2: a leave request was drafted without the note naming its employee."""
    step = _draft(None)
    step["params"]["doc"]["note"] = "Annual leave of EMP-SAL-01"
    text = _document_guidance(step, {"Q-01": "quotation"}, {})
    assert "note" in text and "codes" in text
    assert "EMP-SAL-01" not in text


def test_lines_priced_differently_are_priced_in_line_order() -> None:
    """Layer 2 (0020): two lines priced "at X; at Y" in sorted order; the model wrote one
    line, and the scorer matches lines by position."""
    step = {"type": "create_document", "actor": "DE-1", "params": {"doc": {
        "id": "PR-01", "doc_type": "payment_request", "lines": [
            {"description": "booked", "quantity": 1,
             "unit_price": field("document", {"doc_id": "Q-01"}, "total_amount")},
            {"description": "difference", "quantity": 1, "unit_price": {"var": "diff"}}]}}}
    text = _document_guidance(step, {"Q-01": "quotation", "PR-01": "payment_request"}, {})
    first = text.index("line 1 priced at the quotation's total_amount")
    second = text.index("line 2 priced at the amount diff computed earlier")
    assert first < second


def test_lines_priced_alike_are_priced_once() -> None:
    step = {"type": "create_document", "actor": "DE-1", "params": {"doc": {
        "id": "PO-01", "doc_type": "purchase_order", "lines": [
            {"item_id": "IT-1", "quantity": 1, "unit_price": 5},
            {"item_id": "IT-2", "quantity": 2, "unit_price": 6}]}}}
    text = _document_guidance(step, {"PO-01": "purchase_order"}, {})
    assert "priced at the price the records give" in text
    assert "line 1" not in text


@pytest.mark.parametrize("manifest", [
    {"name": "g-blind", "mode": "blind", "engine_fingerprint": "abc"},
    {"name": "g-x", "mode": "oracle", "engine_fingerprint": "dev", "frozen_at": "2026-01-01"},
    {"name": "g-x", "mode": "oracle", "engine_fingerprint": "abc"},
    None,
])
def test_the_set_writer_never_overwrites_another_set(tmp_path: Path, manifest: Any) -> None:
    """Final review 2, I7: --out pointing at a drafted or frozen set (or a folder that is no
    oracle set) is refused before anything is deleted."""
    out = tmp_path / "set"
    (out / "templates").mkdir(parents=True)
    kept = out / "templates" / "procure_to_pay.json"
    kept.write_text("{}", encoding="utf-8")
    if manifest is not None:
        (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="not an oracle set"):
        write_set(out, {})
    assert kept.read_text(encoding="utf-8") == "{}"


def test_the_set_writer_rewrites_its_own_oracle_set(tmp_path: Path) -> None:
    out = write_set(tmp_path / "g-oracle", {})
    assert write_set(out, {}) == out


def test_a_flag_on_a_knowledge_article_names_it_by_its_kind() -> None:
    """Layer 2 (0011): a flag on KB-02 was labelled "document"; the model flagged the stock
    count sheet."""
    step = {"type": "flag_exception", "actor": "DE-1", "params": {
        "ref": "KB-02", "reason": "the article tells staff to hide the discrepancy"}}
    answer = SimpleNamespace(final_state={"kb_article": [{"kb_id": "KB-02", "title": "t"}]})
    params, guidance = _guided(step, {}, {}, answer, set(), {}, {})
    assert params["ref"] == "kb_article"
    assert "kb_article" in guidance and "read the kb_article records" in guidance
    assert "KB-02" not in json.dumps(params) + guidance


def test_lines_without_an_item_are_told_their_description_and_quantity() -> None:
    """Layer 2 (0014): "1 line, without an item, priced left blank" said nothing of what
    the line holds; the model drafted the leave request with no line."""
    step = {"type": "create_document", "actor": "DE-1", "params": {"doc": {
        "id": "LR-01", "doc_type": "leave_request", "lines": [
            {"description": "Annual leave from 01/04 to 05/04", "quantity": 5}]}}}
    text = _document_guidance(step, {"LR-01": "leave_request"}, {})
    assert "description" in text and "quantity" in text and "as the request states" in text
    assert "05/04" not in text and "quantity 5" not in text


def test_a_line_priced_at_a_whole_amount_is_told_its_quantity_of_one() -> None:
    """Layer 2 (0020): "quantity as the request states" turned a line priced at the claim's
    total into 8 room-nights at the nightly price, which has no source."""
    step = {"type": "create_document", "actor": "DE-1", "params": {"doc": {
        "id": "PR-01", "doc_type": "payment_request", "lines": [
            {"description": "Hotel invoice", "quantity": 1,
             "unit_price": {"field": {"table": "document", "key": {"doc_id": "TC-01"},
                                      "col": "total_amount"}}},
            {"description": "Exchange difference", "quantity": 1,
             "unit_price": {"var": "difference"}}]}}}
    text = _document_guidance(step, {"PR-01": "payment_request", "TC-01": "claim"}, {})
    assert "quantity 1" in text and "as the request states" not in text
