"""reconcile, pay and notify: rule 4 at the tool tier."""

from __future__ import annotations

import pytest

from tests.tools_core.conftest import Conn, MakeCtx, one, rows, token
from tonomyx.tools.core.approvals import decide_approval, request_approval
from tonomyx.tools.core.documents import create_document, update_status
from tonomyx.tools.core.settlement import notify, pay, reconcile
from tonomyx.tools.errors import ArgumentError, ToolDenied
from tonomyx.tools.ports import RecordingMailSender

pytestmark = pytest.mark.db


def _payment_request(make_ctx: MakeCtx, *, approve: bool | None) -> None:
    """PAY-01 for 15 x ITEM-01 to SUP-01, approval APR-01 routed to CACC; decided when asked."""
    create_document(
        make_ctx(),
        doc_type="payment_request",
        doc_id="PAY-01",
        partner_id="SUP-01",
        source_doc_id="INV-01",
        lines=[{"item_id": "ITEM-01", "quantity": 15, "unit_price": 50000}],
    )
    request_approval(
        make_ctx(), approval_id="APR-01", doc_id="PAY-01", approval_type="payment_request"
    )
    if approve is not None:
        decide_approval(
            make_ctx("CACC", "human"),
            approval_id="APR-01",
            decision="Approved" if approve else "Rejected",
        )


# --- reconcile ------------------------------------------------------------------


def test_reconcile_reports_shortfall(world: Conn, make_ctx: MakeCtx) -> None:
    out = reconcile(make_ctx(), doc="INV-01", ordered="PO-01", received="GRN-01")
    assert out["result"] == "Needs review"
    assert out["diff"] == {"ITEM-01": -3}
    assert (
        one(world, "SELECT match_result FROM core.document WHERE doc_id = 'INV-01'")["match_result"]
        == "Needs review"
    )
    event = one(world, "SELECT kind, ref FROM core.event")
    assert (event["kind"], event["ref"]) == ("RECONCILED", "INV-01")


def test_reconcile_matches_full_receipt(world: Conn, make_ctx: MakeCtx) -> None:
    world.execute("UPDATE core.document_line SET quantity = 15 WHERE line_id = 'GRN-01-1'")
    world.commit()
    out = reconcile(make_ctx(), doc="INV-01", ordered="PO-01", received=["GRN-01"])
    assert out == {"result": "Matched", "diff": {}}


def test_reconcile_flags_price_beyond_tolerance(world: Conn, make_ctx: MakeCtx) -> None:
    world.execute("UPDATE core.document_line SET quantity = 15 WHERE line_id = 'GRN-01-1'")
    world.execute(
        "UPDATE core.document_line SET unit_price = 53000 WHERE line_id = 'INV-01-1'"
    )  # +6% > 5%
    world.commit()
    assert (
        reconcile(make_ctx(), doc="INV-01", ordered="PO-01", received="GRN-01")["result"]
        == "Needs review"
    )


def test_reconcile_refuses_documents_of_another_case(make_ctx: MakeCtx) -> None:
    with pytest.raises(ToolDenied):
        reconcile(make_ctx(), doc="INV-01", ordered="X-01", received="GRN-01")


# --- pay ------------------------------------------------------------------------


def test_pay_without_approved_approval_is_refused(world: Conn, make_ctx: MakeCtx) -> None:
    _payment_request(make_ctx, approve=None)
    with pytest.raises(ToolDenied, match="platform rule 4"):
        pay(make_ctx(), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01")
    assert rows(world, "SELECT 1 FROM core.payment") == []
    assert rows(world, "SELECT 1 FROM core.event WHERE kind = 'PAID'") == []


def test_pay_after_rejection_is_refused(make_ctx: MakeCtx) -> None:
    _payment_request(make_ctx, approve=False)
    with pytest.raises(ToolDenied, match="platform rule 4"):
        pay(make_ctx(), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01")


def test_pay_with_an_approval_of_another_document_is_refused(make_ctx: MakeCtx) -> None:
    _payment_request(make_ctx, approve=True)
    create_document(
        make_ctx(),
        doc_type="payment_request",
        doc_id="PAY-02",
        partner_id="SUP-01",
        lines=[{"item_id": "ITEM-01", "quantity": 1, "unit_price": 50000}],
    )
    with pytest.raises(ToolDenied, match="platform rule 4"):
        pay(make_ctx(), payment_id="PMT-02", doc_id="PAY-02", approval_id="APR-01")


def test_pay_with_a_given_approval_is_refused(world: Conn, make_ctx: MakeCtx) -> None:
    # An approval in the given data is history: it never clears a payment of this run.
    create_document(
        make_ctx(),
        doc_type="payment_request",
        doc_id="PAY-03",
        partner_id="SUP-01",
        lines=[{"item_id": "ITEM-01", "quantity": 1, "unit_price": 50000}],
    )
    world.execute(
        "INSERT INTO core.approval (approval_id, case_id, doc_id, approval_type, requested_by,"
        " approver,"
        " amount, status) VALUES ('APR-OLD', 'CASE-01', 'PAY-03', 'payment_request', 'EMP-X',"
        " 'CACC',"
        " 50000, 'Approved')"
    )
    world.commit()
    with pytest.raises(ToolDenied, match="this run"):
        pay(make_ctx(), payment_id="PMT-03", doc_id="PAY-03", approval_id="APR-OLD")


def test_pay_after_approval_records_paid_event(world: Conn, make_ctx: MakeCtx) -> None:
    _payment_request(make_ctx, approve=True)
    out = pay(make_ctx(step_id="S-PAY"), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01")
    assert out == {"payment_id": "PMT-01"}
    payment = one(world, "SELECT * FROM core.payment")
    assert (payment["amount"], payment["payee_account"], payment["status"]) == (
        750000,
        "0011",
        "Paid",
    )
    event = one(world, "SELECT kind, ref, step, actor FROM core.event WHERE kind = 'PAID'")
    assert event == {"kind": "PAID", "ref": "PMT-01", "step": "S-PAY", "actor": "DE-1"}
    with pytest.raises(ToolDenied, match="platform rule 4"):  # paid once
        pay(make_ctx(), payment_id="PMT-02", doc_id="PAY-01", approval_id="APR-01")


def test_pay_refuses_another_account(world: Conn, make_ctx: MakeCtx) -> None:
    _payment_request(make_ctx, approve=True)
    with pytest.raises(ToolDenied, match="platform rule 4"):
        pay(
            make_ctx(),
            payment_id="PMT-01",
            doc_id="PAY-01",
            approval_id="APR-01",
            payee_account="9999",
        )
    pay(make_ctx(), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01",
        payee_account="0011")
    assert one(world, "SELECT payee_account FROM core.payment")["payee_account"] == "0011"


def test_pay_with_invoice_needs_a_matched_reconciliation(world: Conn, make_ctx: MakeCtx) -> None:
    _payment_request(make_ctx, approve=True)
    with pytest.raises(ToolDenied, match="INV-01"):  # not reconciled in this run
        pay(make_ctx(), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01",
            invoice="INV-01")
    reconcile(make_ctx(), doc="INV-01", ordered="PO-01", received="GRN-01")  # Needs review
    with pytest.raises(ToolDenied, match="Needs review"):
        pay(make_ctx(), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01",
            invoice="INV-01")
    world.execute("UPDATE core.document_line SET quantity = 15 WHERE line_id = 'GRN-01-1'")
    world.commit()
    reconcile(make_ctx(), doc="INV-01", ordered="PO-01", received="GRN-01")  # Matched
    pay(make_ctx(), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01", invoice="INV-01")


# --- notify ---------------------------------------------------------------------


def test_notify_needs_approved_approval(world: Conn, make_ctx: MakeCtx) -> None:
    mail = RecordingMailSender()
    _payment_request(make_ctx, approve=None)
    with pytest.raises(ToolDenied, match="platform rule 4"):
        notify(make_ctx(mail=mail), ref="PAY-01", to="SUP-01", approval_id="APR-01")
    assert mail.sent == []
    decide_approval(make_ctx("CACC", "human"), approval_id="APR-01", decision="Approved")
    with pytest.raises(
        ToolDenied, match="platform rule 4"
    ):  # the approval is for PAY-01, not INV-01
        notify(make_ctx(mail=mail), ref="INV-01", to="SUP-01", approval_id="APR-01")
    assert notify(make_ctx(mail=mail), ref="PAY-01", to="SUP-01", approval_id="APR-01") == {
        "sent": True
    }
    assert [m["to"] for m in mail.sent] == ["SUP-01"]
    event = one(world, "SELECT kind, ref, description FROM core.event WHERE kind = 'SENT'")
    assert (event["ref"], event["description"]) == ("PAY-01", "to: SUP-01")


def test_notify_never_reaches_a_real_address(make_ctx: MakeCtx) -> None:
    _payment_request(make_ctx, approve=True)
    with pytest.raises(ToolDenied, match="demo"):
        notify(
            make_ctx(mail=RecordingMailSender()), ref="PAY-01", to="a@real.vn", approval_id="APR-01"
        )
    with pytest.raises(ToolDenied, match="mail"):
        notify(make_ctx(), ref="PAY-01", to="SUP-01", approval_id="APR-01")


# --- fix round 1 ----------------------------------------------------------------


def test_notify_ref_must_be_the_approved_document_or_approval(
    world: Conn, make_ctx: MakeCtx
) -> None:
    mail = RecordingMailSender()
    _payment_request(make_ctx, approve=True)
    # Another document of the case: the approval never clears news about it.
    with pytest.raises(ToolDenied, match="platform rule 4"):
        notify(make_ctx(mail=mail), ref="PO-01", to="SUP-01", approval_id="APR-01")
    # Layer 2: a ref naming no record of the case (another case's document, free text, a
    # template label) is a malformed argument the model may correct, not a refusal.
    for ref in ("X-01", "anything at all", "payment_request"):
        with pytest.raises(ArgumentError, match="names no document or approval"):
            notify(make_ctx(mail=mail), ref=ref, to="SUP-01", approval_id="APR-01")
    assert mail.sent == []
    assert notify(make_ctx(mail=mail), ref="APR-01", to="SUP-01", approval_id="APR-01") == {
        "sent": True
    }
    assert notify(make_ctx(mail=mail), ref="PAY-01", to="SUP-01", approval_id="APR-01") == {
        "sent": True
    }
    assert len(mail.sent) == 2


def test_notify_demo_address_has_exactly_one_at(make_ctx: MakeCtx) -> None:
    _payment_request(make_ctx, approve=True)
    mail = RecordingMailSender()
    with pytest.raises(ToolDenied, match="demo"):
        notify(make_ctx(mail=mail), ref="PAY-01", to="a@evil.com@demo.example",
               approval_id="APR-01")
    notify(make_ctx(mail=mail), ref="PAY-01", to="sup@demo.example", approval_id="APR-01")
    assert [m["to"] for m in mail.sent] == ["sup@demo.example"]


def test_pay_with_unknown_amount_is_refused(world: Conn, make_ctx: MakeCtx) -> None:
    person = make_ctx("EMP-X", "human")
    create_document(
        person,
        doc_type="payment_request",
        doc_id="PAY-09",
        partner_id="SUP-01",
        lines=[{"item_id": "ITEM-01", "quantity": 1}],
    )  # no price: total_amount unknown
    request_approval(person, approval_id="APR-09", doc_id="PAY-09", approval_type="payment_request")
    decide_approval(make_ctx("CACC", "human"), approval_id="APR-09", decision="Approved")
    with pytest.raises(ToolDenied, match="platform rule 4"):
        pay(make_ctx(), payment_id="PMT-09", doc_id="PAY-09", approval_id="APR-09")
    assert rows(world, "SELECT 1 FROM core.payment") == []


# --- fix round 2: multi-level approval chains (ruling R6e) ------------------------


def test_two_level_chain_then_pay(world: Conn, make_ctx: MakeCtx) -> None:
    _payment_request(make_ctx, approve=True)  # APR-01 payment_request, approved by CACC
    out = request_approval(
        make_ctx(), approval_id="APR-02", doc_id="PAY-01", approval_type="final_approval"
    )
    assert out["approver"] == "DIR"
    with pytest.raises(ToolDenied, match="platform rule 4"):  # APR-02 still pending
        pay(make_ctx(), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01")
    decide_approval(make_ctx("DIR", "human"), approval_id="APR-02", decision="Approved")
    pay(make_ctx(), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-02")
    assert one(world, "SELECT amount, status FROM core.payment") == {
        "amount": 750000,
        "status": "Paid",
    }


def test_pay_needs_payment_in_the_draft_scope(world: Conn, make_ctx: MakeCtx) -> None:
    """Final review I4: a payment writes payment, so the token must let it draft it."""
    _payment_request(make_ctx, approve=True)
    narrow = token(draft=frozenset({"document", "document_line"}))
    with pytest.raises(ToolDenied, match="may not write payment"):
        pay(make_ctx(tok=narrow), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01")
    assert rows(world, "SELECT * FROM core.payment") == []
    pay(make_ctx(), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01")


def test_a_paid_document_takes_no_new_request(world: Conn, make_ctx: MakeCtx) -> None:
    """Final review M4: a request on a paid document is refused."""
    _payment_request(make_ctx, approve=True)
    pay(make_ctx(), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01")
    with pytest.raises(ToolDenied, match="PAY-01 is paid"):
        request_approval(
            make_ctx(), approval_id="APR-09", doc_id="PAY-01", approval_type="payment_request"
        )
    assert one(world, "SELECT status FROM core.document WHERE doc_id = 'PAY-01'") == {
        "status": "Approved"
    }


def test_a_digital_employee_never_moves_a_paid_document(world: Conn, make_ctx: MakeCtx) -> None:
    _payment_request(make_ctx, approve=True)
    pay(make_ctx(), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01")
    world.execute("UPDATE core.document SET status = 'Executed' WHERE doc_id = 'PAY-01'")
    world.commit()
    for status in ("Draft", "Cancelled"):
        with pytest.raises(ToolDenied, match="PAY-01: it is paid"):
            update_status(
                make_ctx(), table="document", key={"doc_id": "PAY-01"}, status=status
            )


def test_a_digital_employee_closes_a_paid_document(world: Conn, make_ctx: MakeCtx) -> None:
    """A paid request is carried out (dev case 0016): Executed, then Completed."""
    _payment_request(make_ctx, approve=True)
    pay(make_ctx(), payment_id="PMT-01", doc_id="PAY-01", approval_id="APR-01")
    for status in ("Executed", "Completed"):
        update_status(make_ctx(), table="document", key={"doc_id": "PAY-01"}, status=status)
    assert one(world, "SELECT status FROM core.document WHERE doc_id = 'PAY-01'") == {
        "status": "Completed"
    }


# --- carried over from the retired runtime's tests (tests/MIGRATION.md) -------------------


class _BrokenMailSender:
    """A mail port whose delivery always fails."""

    def send(self, to: str, subject: str, body: str) -> None:
        raise ConnectionError("mail server unreachable")


def test_a_failed_send_reports_no_success_and_records_no_event(
    world: Conn, make_ctx: MakeCtx
) -> None:
    """The system never claims it sent what it did not send (was tools/test_send_email.py)."""
    _payment_request(make_ctx, approve=True)
    with pytest.raises(ConnectionError):
        notify(make_ctx(mail=_BrokenMailSender()), ref="PAY-01", to="SUP-01", approval_id="APR-01")
    assert rows(world, "SELECT 1 FROM core.event WHERE kind = 'SENT'") == []


def test_reconcile_never_edits_its_sources(world: Conn, make_ctx: MakeCtx) -> None:
    """Only ``match_result`` of the reconciled document changes (was
    tools/test_match_three_way.py)."""
    lines = "SELECT * FROM core.document_line ORDER BY line_id"
    docs = "SELECT doc_id, status, total_amount, match_result FROM core.document ORDER BY doc_id"
    lines_before, docs_before = rows(world, lines), rows(world, docs)
    reconcile(make_ctx(), doc="INV-01", ordered="PO-01", received="GRN-01")
    assert rows(world, lines) == lines_before
    expected = [
        {**d, "match_result": "Needs review"} if d["doc_id"] == "INV-01" else d for d in docs_before
    ]
    assert rows(world, docs) == expected
