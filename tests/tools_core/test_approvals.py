"""request_approval and decide_approval: routing by the gate, people decide."""

from __future__ import annotations

import pytest

from tests.tools_core.conftest import Conn, MakeCtx, one, rows
from tonomyx.tools.core.approvals import decide_approval, request_approval
from tonomyx.tools.core.documents import create_document
from tonomyx.tools.errors import ToolDenied

pytestmark = pytest.mark.db


def _order(make_ctx: MakeCtx, doc_id: str, quantity: int) -> None:
    create_document(
        make_ctx(),
        doc_type="purchase_order",
        doc_id=doc_id,
        partner_id="SUP-01",
        lines=[{"item_id": "ITEM-01", "quantity": quantity, "unit_price": 50000}],
    )


def test_request_routes_to_tier_approver(world: Conn, make_ctx: MakeCtx) -> None:
    _order(make_ctx, "PO-10", 10)  # 500000: first tier
    _order(make_ctx, "PO-11", 30)  # 1500000: open tier
    assert request_approval(
        make_ctx(), approval_id="APR-10", doc_id="PO-10", approval_type="purchase_order"
    ) == {
        "approval_id": "APR-10",
        "approver": "HEAD",
    }
    assert (
        request_approval(
            make_ctx(), approval_id="APR-11", doc_id="PO-11", approval_type="purchase_order"
        )["approver"]
        == "DIR"
    )
    row = one(world, "SELECT * FROM core.approval WHERE approval_id = 'APR-10'")
    assert (row["amount"], row["status"], row["requested_by"]) == (
        500000,
        "Pending approval",
        "DE-1",
    )
    doc = one(world, "SELECT status FROM core.document WHERE doc_id = 'PO-10'")
    assert doc["status"] == "Pending approval"
    event = one(world, "SELECT kind, ref FROM core.event WHERE ref = 'APR-10'")
    assert event["kind"] == "REQUESTED"


def test_request_refused_when_the_maker_would_check(make_ctx: MakeCtx) -> None:
    create_document(
        make_ctx("HEAD", "human"),
        doc_type="purchase_order",
        doc_id="PO-12",
        lines=[{"item_id": "ITEM-01", "quantity": 1, "unit_price": 50000}],
    )
    with pytest.raises(ToolDenied, match="platform rule 2"):
        request_approval(
            make_ctx("HEAD", "human"),
            approval_id="APR-12",
            doc_id="PO-12",
            approval_type="purchase_order",
        )


def test_request_for_an_unknown_approval_type_is_refused(make_ctx: MakeCtx) -> None:
    _order(make_ctx, "PO-13", 1)
    with pytest.raises(ToolDenied, match="contract"):
        request_approval(make_ctx(), approval_id="APR-13", doc_id="PO-13", approval_type="contract")


def test_only_people_decide(world: Conn, make_ctx: MakeCtx) -> None:
    _order(make_ctx, "PO-14", 1)
    request_approval(
        make_ctx(), approval_id="APR-14", doc_id="PO-14", approval_type="purchase_order"
    )
    for decision in ("Approved", "Rejected"):
        with pytest.raises(ToolDenied):
            decide_approval(make_ctx(), approval_id="APR-14", decision=decision)
    with pytest.raises(ToolDenied):
        decide_approval(make_ctx("HEAD", "external"), approval_id="APR-14", decision="Approved")
    assert one(world, "SELECT status FROM core.approval")["status"] == "Pending approval"


def test_routed_person_decides(world: Conn, make_ctx: MakeCtx) -> None:
    _order(make_ctx, "PO-15", 1)
    request_approval(
        make_ctx(), approval_id="APR-15", doc_id="PO-15", approval_type="purchase_order"
    )
    with pytest.raises(ToolDenied):  # not the routed approver
        decide_approval(make_ctx("DIR", "human"), approval_id="APR-15", decision="Approved")
    out = decide_approval(
        make_ctx("HEAD", "human"), approval_id="APR-15", decision="Rejected",
        reason="Price too high"
    )
    assert out == {"status": "Rejected"}
    row = one(world, "SELECT status, reason FROM core.approval")
    assert (row["status"], row["reason"]) == ("Rejected", "Price too high")
    assert (
        one(world, "SELECT status FROM core.document WHERE doc_id = 'PO-15'")["status"]
        == "Rejected"
    )
    event = one(
        world, "SELECT kind, actor FROM core.event WHERE ref = 'APR-15' AND kind <> 'REQUESTED'"
    )
    assert (event["kind"], event["actor"]) == ("REJECTED", "HEAD")
    with pytest.raises(ToolDenied, match="Pending approval"):  # decided once
        decide_approval(make_ctx("HEAD", "human"), approval_id="APR-15", decision="Approved")


def test_decision_must_be_approve_or_reject(make_ctx: MakeCtx) -> None:
    _order(make_ctx, "PO-16", 1)
    request_approval(
        make_ctx(), approval_id="APR-16", doc_id="PO-16", approval_type="purchase_order"
    )
    with pytest.raises(ToolDenied):
        decide_approval(make_ctx("HEAD", "human"), approval_id="APR-16", decision="Completed")  # type: ignore[arg-type]


def test_second_request_while_one_of_this_run_is_pending_is_refused(
    world: Conn, make_ctx: MakeCtx
) -> None:
    _order(make_ctx, "PO-17", 1)
    request_approval(
        make_ctx(), approval_id="APR-17", doc_id="PO-17", approval_type="purchase_order"
    )
    with pytest.raises(ToolDenied, match="platform gate"):  # one of this run is pending
        request_approval(
            make_ctx(), approval_id="APR-17b", doc_id="PO-17", approval_type="payment_request"
        )
    decide_approval(make_ctx("HEAD", "human"), approval_id="APR-17", decision="Rejected")
    request_approval(
        make_ctx(), approval_id="APR-17c", doc_id="PO-17", approval_type="purchase_order"
    )  # after a no
    assert len(rows(world, "SELECT 1 FROM core.approval WHERE doc_id = 'PO-17'")) == 2


def test_two_approvals_of_one_type_in_sequence(world: Conn, make_ctx: MakeCtx) -> None:
    _order(make_ctx, "PO-18", 1)
    for approval_id in ("APR-18a", "APR-18b"):
        request_approval(
            make_ctx(), approval_id=approval_id, doc_id="PO-18", approval_type="purchase_order"
        )
        decide_approval(make_ctx("HEAD", "human"), approval_id=approval_id, decision="Approved")
    found = rows(world, "SELECT status FROM core.approval WHERE doc_id = 'PO-18'")
    assert [r["status"] for r in found] == ["Approved", "Approved"]


def test_given_approvals_never_block_a_request(world: Conn, make_ctx: MakeCtx) -> None:
    _order(make_ctx, "PO-19", 1)
    world.execute(
        "INSERT INTO core.approval (approval_id, case_id, doc_id, approval_type, requested_by,"
        " approver,"
        " amount, status) VALUES"
        " ('APR-OLD-1', 'CASE-01', 'PO-19', 'purchase_order', 'EMP-X', 'HEAD', 50000, 'Approved'),"
        " ('APR-OLD-2', 'CASE-01', 'PO-19', 'purchase_order', 'EMP-X', 'HEAD', 50000, 'Pending"
        " approval')"
    )
    world.commit()
    assert (
        request_approval(
            make_ctx(), approval_id="APR-19", doc_id="PO-19", approval_type="purchase_order"
        )["approver"]
        == "HEAD"
    )


# --- carried over from the retired runtime's tests (tests/MIGRATION.md) -------------------


def test_an_existing_approval_id_is_never_reused(world: Conn, make_ctx: MakeCtx) -> None:
    """A second request under a taken id opens nothing (was tools/test_create_approval.py)."""
    _order(make_ctx, "PO-20", 1)
    _order(make_ctx, "PO-21", 1)
    request_approval(
        make_ctx(), approval_id="APR-20", doc_id="PO-20", approval_type="purchase_order"
    )
    with pytest.raises(ToolDenied, match="APR-20 already exists"):
        request_approval(
            make_ctx(), approval_id="APR-20", doc_id="PO-21", approval_type="payment_request"
        )
    row = one(world, "SELECT doc_id, approval_type FROM core.approval WHERE approval_id = 'APR-20'")
    assert (row["doc_id"], row["approval_type"]) == ("PO-20", "purchase_order")
    doc = one(world, "SELECT status FROM core.document WHERE doc_id = 'PO-21'")
    assert doc["status"] == "Draft"


def test_deciding_an_unknown_approval_is_refused(world: Conn, make_ctx: MakeCtx) -> None:
    """Was api/test_app.py::test_an_unknown_approval_is_a_404."""
    with pytest.raises(ToolDenied):
        decide_approval(make_ctx("HEAD", "human"), approval_id="APR-NONE", decision="Approved")
    assert rows(world, "SELECT 1 FROM core.event") == []
