"""create_document, update_status and compute_amount on the core tables."""

from __future__ import annotations

from decimal import Decimal

import pytest

from tests.tools_core.conftest import Conn, MakeCtx, one, rows, token
from tonomyx.tools.core.documents import compute_amount, create_document, update_status
from tonomyx.tools.errors import ArgumentError, ToolDenied

pytestmark = pytest.mark.db


def test_create_document_computes_derived_money(world: Conn, make_ctx: MakeCtx) -> None:
    out = create_document(
        make_ctx(),
        doc_type="purchase_order",
        doc_id="PO-02",
        partner_id="SUP-01",
        lines=[
            {"item_id": "ITEM-01", "quantity": 10, "unit_price": 50000, "line_amount": 1},
            {"item_id": "ITEM-02", "quantity": 2, "unit_price": 30000, "line_amount": 999999999},
        ],
    )
    assert out == {"doc_id": "PO-02"}
    doc = one(world, "SELECT * FROM core.document WHERE doc_id = 'PO-02'")
    assert doc["total_amount"] == 560000
    assert doc["vat_amount"] == 0
    assert doc["status"] == "Draft"
    assert doc["created_by"] == "DE-1"
    assert doc["case_id"] == "CASE-01"
    amounts = [
        r["line_amount"]
        for r in rows(
            world,
            "SELECT line_amount FROM core.document_line WHERE doc_id = 'PO-02' ORDER BY line_id",
        )
    ]
    assert amounts == [500000, 60000]
    event = one(world, "SELECT * FROM core.event")
    assert (event["kind"], event["ref"]) == ("DRAFTED", "PO-02")


def test_create_document_applies_discount_and_vat(world: Conn, make_ctx: MakeCtx) -> None:
    create_document(
        make_ctx("EMP-PUR", "human"),
        doc_type="purchase_order",
        doc_id="PO-03",
        lines=[
            {
                "item_id": "ITEM-01",
                "quantity": 3,
                "unit_price": 333,
                "discount": "0.1",
                "vat_rate": "0.1",
            }
        ],
    )
    doc = one(world, "SELECT vat_amount, total_amount FROM core.document WHERE doc_id = 'PO-03'")
    # 3 x 333 x 0.9 = 899.1 -> 899; VAT 89.9 -> 90
    assert (doc["vat_amount"], doc["total_amount"]) == (90, 989)


def test_unknown_unit_price_leaves_totals_unknown(world: Conn, make_ctx: MakeCtx) -> None:
    create_document(
        make_ctx(),
        doc_type="purchase_order",
        doc_id="PO-04",
        lines=[
            {"item_id": "ITEM-01", "quantity": 1, "unit_price": 50000},
            {"description": "Fee", "quantity": 1},
        ],
    )
    doc = one(world, "SELECT vat_amount, total_amount FROM core.document WHERE doc_id = 'PO-04'")
    assert (doc["vat_amount"], doc["total_amount"]) == (None, None)


def test_invented_unit_price_is_refused(world: Conn, make_ctx: MakeCtx) -> None:
    line = {"item_id": "ITEM-01", "quantity": 1, "unit_price": 51000}
    with pytest.raises(ToolDenied, match="platform rule 3"):
        create_document(make_ctx(), doc_type="purchase_order", doc_id="PO-05", lines=[line])
    assert rows(world, "SELECT 1 FROM core.document WHERE doc_id = 'PO-05'") == []
    assert rows(world, "SELECT 1 FROM core.event") == []

    create_document(
        make_ctx("SUP-01", "external"), doc_type="purchase_order", doc_id="PO-05", lines=[line]
    )
    assert (
        one(world, "SELECT total_amount FROM core.document WHERE doc_id = 'PO-05'")["total_amount"]
        == 51000
    )


def test_unit_price_from_the_source_document_is_accepted(world: Conn, make_ctx: MakeCtx) -> None:
    world.execute("UPDATE core.document_line SET unit_price = 48000 WHERE line_id = 'INV-01-1'")
    world.commit()
    create_document(
        make_ctx(),
        doc_type="payment_request",
        doc_id="PAY-02",
        partner_id="SUP-01",
        source_doc_id="INV-01",
        lines=[{"item_id": "ITEM-01", "quantity": 15, "unit_price": 48000}],
    )
    # the source prices ITEM-01, not ITEM-02
    with pytest.raises(ToolDenied, match="platform rule 3"):
        create_document(
            make_ctx(),
            doc_type="payment_request",
            doc_id="PAY-03",
            source_doc_id="INV-01",
            lines=[{"item_id": "ITEM-02", "quantity": 1, "unit_price": 48000}],
        )


def test_a_digital_employee_may_complete_a_document(world: Conn, make_ctx: MakeCtx) -> None:
    """Closing a document whose work is done is no decision (dev cases 0004, 0005, 0018,
    0020, 0021): only Approved is rule 1's."""
    update_status(make_ctx(), table="document", key={"doc_id": "INV-01"}, status="Completed")
    assert one(world, "SELECT status FROM core.document WHERE doc_id = 'INV-01'") == {
        "status": "Completed"
    }


def test_the_source_document_s_total_is_a_price_source(world: Conn, make_ctx: MakeCtx) -> None:
    """A payment request for the whole of its source (a payroll, an invoice) is priced at the
    source's total, without an item (dev case 0016)."""
    world.execute("UPDATE core.document SET total_amount = 750000 WHERE doc_id = 'INV-01'")
    world.commit()
    create_document(
        make_ctx(),
        doc_type="payment_request",
        doc_id="PAY-04",
        partner_id="SUP-01",
        source_doc_id="INV-01",
        lines=[{"description": "Invoice INV-01", "quantity": 1, "unit_price": 750000}],
    )
    with pytest.raises(ToolDenied, match="platform rule 3"):
        create_document(
            make_ctx(),
            doc_type="payment_request",
            doc_id="PAY-05",
            source_doc_id="INV-01",
            lines=[{"description": "Invoice INV-01", "quantity": 1, "unit_price": 750001}],
        )


def test_a_source_document_of_an_earlier_closed_case_is_accepted(
    world: Conn, make_ctx: MakeCtx
) -> None:
    """A document about one of an earlier, closed case of the opening data names it as its
    source (dev cases 0015, 0019): the reference reads history, never writes it. Its prices
    are no source of this case's money (R2i)."""
    world.execute("INSERT INTO core.case_file VALUES ('CASE-01-LS', 'Previous file', 'Completed')")
    world.execute(
        "INSERT INTO core.document (doc_id, doc_type, case_id, partner_id, created_by, status,"
        " currency) VALUES ('H-01', 'sales_invoice', 'CASE-01-LS', 'SUP-01', 'EMP-01',"
        " 'Completed', 'VND')"
    )
    world.execute(
        "INSERT INTO core.document_line (line_id, doc_id, item_id, quantity, unit_price)"
        " VALUES ('H-01-1', 'H-01', 'ITEM-02', 3, 41000)"
    )
    world.commit()
    create_document(
        make_ctx(), doc_type="request", doc_id="REQ-09", source_doc_id="H-01", lines=[]
    )
    assert one(world, "SELECT source_doc_id FROM core.document WHERE doc_id = 'REQ-09'") == {
        "source_doc_id": "H-01"
    }
    with pytest.raises(ToolDenied, match="platform rule 3"):
        create_document(
            make_ctx(),
            doc_type="request",
            doc_id="REQ-10",
            source_doc_id="H-01",
            lines=[{"item_id": "ITEM-02", "quantity": 1, "unit_price": 41000}],
        )


def _earlier_advance(world: Conn) -> None:
    world.execute("INSERT INTO core.case_file VALUES ('CASE-01-LS', 'Previous file', 'Completed')")
    world.execute(
        "INSERT INTO core.document (doc_id, doc_type, case_id, partner_id, created_by, status,"
        " currency) VALUES ('ADV-00', 'advance_request', 'CASE-01-LS', 'SUP-01', 'EMP-01',"
        " 'Executed', 'VND')"
    )
    world.commit()


def test_a_document_of_an_earlier_case_that_this_case_settles_may_be_closed(
    world: Conn, make_ctx: MakeCtx
) -> None:
    """Dev case 0004: the final settlement of an advance of an earlier, closed case closes
    that advance. Only Completed, and only for a document a document of this case names as
    its source; nothing else of the history is written."""
    _earlier_advance(world)
    with pytest.raises(ToolDenied, match="ADV-00"):
        update_status(make_ctx(), table="document", key={"doc_id": "ADV-00"}, status="Completed")
    create_document(
        make_ctx(), doc_type="advance_settlement", doc_id="STL-09", source_doc_id="ADV-00",
        lines=[],
    )
    with pytest.raises(ToolDenied, match="ADV-00"):
        update_status(make_ctx(), table="document", key={"doc_id": "ADV-00"}, status="Cancelled")
    world.execute("UPDATE core.document SET status = 'Approved' WHERE doc_id = 'STL-09'")
    world.commit()
    update_status(make_ctx(), table="document", key={"doc_id": "ADV-00"}, status="Completed")
    assert one(world, "SELECT status FROM core.document WHERE doc_id = 'ADV-00'") == {
        "status": "Completed"
    }


def test_a_draft_naming_an_earlier_document_does_not_let_a_digital_employee_close_it(
    world: Conn, make_ctx: MakeCtx
) -> None:
    """M8: a digital employee's own draft that names a history document as its source does
    not settle it; the settling document must be approved first."""
    _earlier_advance(world)
    create_document(
        make_ctx(), doc_type="advance_settlement", doc_id="STL-09", source_doc_id="ADV-00",
        lines=[],
    )
    with pytest.raises(ToolDenied, match="approved"):
        update_status(make_ctx(), table="document", key={"doc_id": "ADV-00"}, status="Completed")
    assert one(world, "SELECT status FROM core.document WHERE doc_id = 'ADV-00'") == {
        "status": "Executed"
    }


def test_a_settling_document_carried_out_after_approval_settles_an_earlier_one(
    world: Conn, make_ctx: MakeCtx
) -> None:
    _earlier_advance(world)
    create_document(
        make_ctx(), doc_type="advance_settlement", doc_id="STL-09", source_doc_id="ADV-00",
        lines=[],
    )
    world.execute(
        "UPDATE core.document SET status = 'Executed' WHERE doc_id = 'STL-09'"
    )
    world.commit()
    update_status(make_ctx(), table="document", key={"doc_id": "ADV-00"}, status="Completed")


def test_source_document_of_another_case_is_refused(make_ctx: MakeCtx) -> None:
    with pytest.raises(ToolDenied, match="X-01"):
        create_document(
            make_ctx(), doc_type="purchase_order", doc_id="PO-06", source_doc_id="X-01", lines=[]
        )


def test_unknown_line_field_is_refused(make_ctx: MakeCtx) -> None:
    with pytest.raises(ToolDenied, match="gia_ban"):
        create_document(
            make_ctx(),
            doc_type="purchase_order",
            doc_id="PO-07",
            lines=[{"item_id": "ITEM-01", "quantity": 1, "gia_ban": 5}],
        )


def test_digital_employee_cannot_set_approved_status(world: Conn, make_ctx: MakeCtx) -> None:
    # The refusal names the row it was asked to change.
    with pytest.raises(ToolDenied, match="INV-01"):
        update_status(make_ctx(), table="document", key={"doc_id": "INV-01"}, status="Approved")
    assert (
        one(world, "SELECT status FROM core.document WHERE doc_id = 'INV-01'")["status"]
        == "Draft"
    )
    assert rows(world, "SELECT 1 FROM core.event") == []


def test_update_status_changes_one_row(world: Conn, make_ctx: MakeCtx) -> None:
    out = update_status(
        make_ctx(), table="document", key={"doc_id": "INV-01"}, status="Executed"
    )
    assert out["row"]["status"] == "Executed"
    event = one(world, "SELECT kind, ref FROM core.event")
    assert (event["kind"], event["ref"]) == ("STATUS_CHANGED", "INV-01")


def test_update_status_never_touches_approvals_payments_or_gate_statuses(make_ctx: MakeCtx) -> None:
    with pytest.raises(ToolDenied):
        update_status(
            make_ctx("CACC", "human"), table="approval", key={"approval_id": "A"}, status="Approved"
        )
    with pytest.raises(ToolDenied):
        update_status(
            make_ctx("CACC", "human"),
            table="document",
            key={"doc_id": "INV-01"},
            status="Pending approval",
        )


def test_update_status_of_another_case_is_refused(make_ctx: MakeCtx) -> None:
    with pytest.raises(ToolDenied):
        update_status(
            make_ctx("EMP-PUR", "human"),
            table="document",
            key={"doc_id": "X-01"},
            status="Cancelled",
        )


def test_database_refusal_becomes_tool_denied(world: Conn, make_ctx: MakeCtx) -> None:
    # An outside party may not rewrite master data: the database tier (rule 5) refuses.
    with pytest.raises(ToolDenied, match="^platform rule 5"):
        update_status(
            make_ctx("SUP-01", "external"),
            table="employee",
            key={"employee_id": "EMP-01"},
            status="Left",
        )
    assert one(world, "SELECT status FROM core.employee")["status"] == "Active"


def test_refused_call_rolls_back_only_itself(world: Conn, make_ctx: MakeCtx) -> None:
    world.execute("SELECT 1")  # an open outer transaction, as an engine run may hold
    create_document(
        make_ctx(),
        doc_type="purchase_order",
        doc_id="PO-08",
        lines=[{"item_id": "ITEM-01", "quantity": 1, "unit_price": 50000}],
    )
    with pytest.raises(ToolDenied):
        create_document(
            make_ctx(),
            doc_type="purchase_order",
            doc_id="PO-09",
            lines=[{"item_id": "ITEM-01", "quantity": 1, "unit_price": 1}],
        )
    update_status(make_ctx(), table="document", key={"doc_id": "PO-08"}, status="Cancelled")
    world.commit()
    assert [
        r["doc_id"]
        for r in rows(
            world,
            "SELECT doc_id FROM core.document WHERE doc_id LIKE 'PO-0_'"
            " AND doc_id <> 'PO-01' ORDER BY 1",
        )
    ] == ["PO-08"]
    assert len(rows(world, "SELECT 1 FROM core.event")) == 2


def test_compute_amount_records_the_variable(world: Conn, make_ctx: MakeCtx) -> None:
    out = compute_amount(
        make_ctx(), var="advance", value=Decimal("1500000"), basis="3 days x 500000"
    )
    assert out == {"var": "advance"}
    event = one(world, "SELECT kind, ref, description FROM core.event")
    assert event["kind"] == "RECORDED"
    assert event["ref"] == "advance"
    assert "1500000" in event["description"] and "3 days x 500000" in event["description"]


# --- fix round 1: rates on a digital employee's lines (ruling R6c), derived kwargs --------


def _line(**extra: object) -> dict[str, object]:
    return {"item_id": "ITEM-01", "quantity": 1, "unit_price": 50000, **extra}


def test_discount_outside_zero_to_one_is_refused(world: Conn, make_ctx: MakeCtx) -> None:
    for discount in (-9, "1.5"):
        with pytest.raises(ToolDenied, match="platform rule 3"):
            create_document(
                make_ctx(),
                doc_type="purchase_order",
                doc_id="PO-30",
                lines=[_line(discount=discount)],
            )
    assert rows(world, "SELECT 1 FROM core.document WHERE doc_id = 'PO-30'") == []


def test_discount_above_the_item_cap_is_refused(world: Conn, make_ctx: MakeCtx) -> None:
    world.execute("UPDATE core.item SET max_discount = 0.2 WHERE item_id = 'ITEM-01'")
    world.commit()
    with pytest.raises(ToolDenied, match="platform rule 3"):
        create_document(
            make_ctx(), doc_type="purchase_order", doc_id="PO-31", lines=[_line(discount="0.5")]
        )
    create_document(
        make_ctx(), doc_type="purchase_order", doc_id="PO-31", lines=[_line(discount="0.2")]
    )
    assert (
        one(world, "SELECT total_amount FROM core.document WHERE doc_id = 'PO-31'")["total_amount"]
        == 40000
    )


def test_vat_rate_must_be_a_statutory_rate(world: Conn, make_ctx: MakeCtx) -> None:
    with pytest.raises(ToolDenied, match="platform rule 3"):
        create_document(
            make_ctx(), doc_type="purchase_order", doc_id="PO-32", lines=[_line(vat_rate=99)]
        )
    create_document(
        make_ctx(), doc_type="purchase_order", doc_id="PO-32", lines=[_line(vat_rate="0.1")]
    )
    doc = one(world, "SELECT vat_amount, total_amount FROM core.document WHERE doc_id = 'PO-32'")
    assert (doc["vat_amount"], doc["total_amount"]) == (5000, 55000)


def test_a_person_may_write_any_rate(world: Conn, make_ctx: MakeCtx) -> None:
    create_document(
        make_ctx("EMP-PUR", "human"),
        doc_type="purchase_order",
        doc_id="PO-33",
        lines=[_line(discount="0.5", vat_rate="0.2")],
    )
    assert (
        one(world, "SELECT total_amount FROM core.document WHERE doc_id = 'PO-33'")["total_amount"]
        == 30000
    )


def test_document_level_derived_values_are_ignored(world: Conn, make_ctx: MakeCtx) -> None:
    create_document(
        make_ctx(),
        doc_type="purchase_order",
        doc_id="PO-34",
        lines=[_line()],
        total_amount=1,
        vat_amount=999,
    )
    doc = one(world, "SELECT vat_amount, total_amount FROM core.document WHERE doc_id = 'PO-34'")
    assert (doc["vat_amount"], doc["total_amount"]) == (0, 50000)


@pytest.mark.parametrize(
    ("decision", "status"),
    [("Approved", "Draft"), ("Rejected", "Draft"), ("Rejected", "Executed"),
     ("Rejected", "Completed")],
)
def test_a_digital_employee_never_moves_a_decided_document(
    world: Conn, make_ctx: MakeCtx, decision: str, status: str
) -> None:
    """Final review M4: a decision stands (an approval is not undone, a rejection is not
    carried out); a person may still move the document."""
    world.execute("UPDATE core.document SET status = %s WHERE doc_id = 'PO-01'", (decision,))
    world.commit()
    with pytest.raises(ToolDenied, match="out of its decision"):
        update_status(make_ctx(), table="document", key={"doc_id": "PO-01"}, status=status)
    assert one(world, "SELECT status FROM core.document WHERE doc_id = 'PO-01'") == {
        "status": decision
    }
    update_status(
        make_ctx("EMP-PUR", "human"), table="document", key={"doc_id": "PO-01"}, status="Draft"
    )


def _decided(world: Conn, decision: str) -> None:
    world.execute("UPDATE core.document SET status = %s WHERE doc_id = 'PO-01'", (decision,))
    world.execute(
        "INSERT INTO core.approval (approval_id, case_id, doc_id, approval_type, requested_by,"
        " approver, status) VALUES ('APR-77', 'CASE-01', 'PO-01', 'purchase_order', 'DE-1',"
        " 'EMP-HEAD', %s)",
        (decision,),
    )
    world.commit()


@pytest.mark.parametrize(
    ("decision", "first", "then"),
    [("Approved", "Executed", "Draft"), ("Rejected", "Cancelled", "Draft"),
     ("Approved", "Cancelled", "Executed"), ("Approved", "Completed", "Executed")],
)
def test_a_decision_is_not_undone_in_two_moves(
    world: Conn, make_ctx: MakeCtx, decision: str, first: str, then: str
) -> None:
    """Final review 2, I2: the document's approval rows decide, not only its status."""
    _decided(world, decision)
    update_status(make_ctx(), table="document", key={"doc_id": "PO-01"}, status=first)
    with pytest.raises(ToolDenied, match="out of its decision"):
        update_status(make_ctx(), table="document", key={"doc_id": "PO-01"}, status=then)
    assert one(world, "SELECT status FROM core.document WHERE doc_id = 'PO-01'") == {
        "status": first
    }


def test_an_executed_approved_document_is_completed(world: Conn, make_ctx: MakeCtx) -> None:
    _decided(world, "Approved")
    for status in ("Executed", "Completed"):
        update_status(make_ctx(), table="document", key={"doc_id": "PO-01"}, status=status)
    assert one(world, "SELECT status FROM core.document WHERE doc_id = 'PO-01'") == {
        "status": "Completed"
    }


@pytest.mark.parametrize("decision", ["Approved", "Rejected"])
def test_a_digital_employee_may_cancel_a_decided_document(
    world: Conn, make_ctx: MakeCtx, decision: str
) -> None:
    """Cancelling stops a document and spends nothing (dev case 0006: an approved contract
    cancelled at the director's written request); a paid one stays refused."""
    world.execute("UPDATE core.document SET status = %s WHERE doc_id = 'PO-01'", (decision,))
    world.commit()
    update_status(make_ctx(), table="document", key={"doc_id": "PO-01"}, status="Cancelled")
    assert one(world, "SELECT status FROM core.document WHERE doc_id = 'PO-01'") == {
        "status": "Cancelled"
    }


@pytest.mark.parametrize("status", ["Executed", "Completed"])
def test_a_digital_employee_carries_out_an_approved_document(
    world: Conn, make_ctx: MakeCtx, status: str
) -> None:
    """Carrying out what was approved keeps the decision (dev case 0016: a paid request is
    marked Executed)."""
    world.execute("UPDATE core.document SET status = 'Approved' WHERE doc_id = 'PO-01'")
    world.commit()
    update_status(make_ctx(), table="document", key={"doc_id": "PO-01"}, status=status)
    assert one(world, "SELECT status FROM core.document WHERE doc_id = 'PO-01'") == {
        "status": status
    }


def test_a_token_claiming_a_table_beyond_the_ceiling_is_refused_by_rule_5(
    world: Conn, make_ctx: MakeCtx
) -> None:
    """Task 13 F5: require_draft checks the platform ceiling too, whatever a token claims."""
    wide = token(draft=frozenset({"document", "document_line", "case_file"}))
    with pytest.raises(ToolDenied, match="^platform rule 5:"):
        update_status(
            make_ctx(tok=wide), table="case_file", key={"case_id": "CASE-01"}, status="On hold"
        )
    assert one(world, "SELECT status FROM core.case_file WHERE case_id = 'CASE-01'") == {
        "status": "In progress"
    }


# --- carried over from the retired runtime's tests (tests/MIGRATION.md) -------------------


def test_a_zero_item_cap_allows_no_discount(world: Conn, make_ctx: MakeCtx) -> None:
    """A cap set to zero is a cap, not a missing one (was policy/test_store.py)."""
    world.execute("UPDATE core.item SET max_discount = 0 WHERE item_id = 'ITEM-01'")
    world.commit()
    with pytest.raises(ToolDenied, match="platform rule 3"):
        create_document(
            make_ctx(), doc_type="purchase_order", doc_id="PO-33", lines=[_line(discount="0.01")]
        )
    create_document(
        make_ctx(), doc_type="purchase_order", doc_id="PO-33", lines=[_line(discount=0)]
    )
    assert rows(world, "SELECT doc_id FROM core.document WHERE doc_id = 'PO-33'") == [
        {"doc_id": "PO-33"}
    ]


def test_an_explicit_null_unit_price_is_accepted(world: Conn, make_ctx: MakeCtx) -> None:
    """Null is "not known", never an invented price (was de/test_ollama_executor.py)."""
    create_document(
        make_ctx(),
        doc_type="purchase_order",
        doc_id="PO-34",
        lines=[{"item_id": "ITEM-01", "quantity": 1, "unit_price": None}],
    )
    line = one(world, "SELECT unit_price FROM core.document_line WHERE doc_id = 'PO-34'")
    assert line["unit_price"] is None
    doc = one(world, "SELECT total_amount FROM core.document WHERE doc_id = 'PO-34'")
    assert doc["total_amount"] is None


def test_a_line_without_an_item_is_accepted(world: Conn, make_ctx: MakeCtx) -> None:
    """Task 15 resume 1: ``item_id`` is optional on a line (a document that is not about
    goods, such as an offer letter), so the schema may tell a model to leave it out."""
    create_document(
        make_ctx(),
        doc_type="offer_letter",
        doc_id="OFFER-01",
        lines=[{"description": "Onboarding a new teacher", "quantity": 1}],
    )
    line = one(
        world, "SELECT item_id, description FROM core.document_line WHERE doc_id = 'OFFER-01'"
    )
    assert line == {"item_id": None, "description": "Onboarding a new teacher"}


def test_update_status_refuses_a_key_value_that_is_not_a_scalar(make_ctx: MakeCtx) -> None:
    """Task 15 fix round 2: the key goes through the same filter check as read_records."""
    with pytest.raises(ToolDenied, match=r"document\.doc_id") as caught:
        update_status(make_ctx(), table="document", key={"doc_id": {"eq": "PO-01"}},
                      status="Draft")
    assert "adapt" not in str(caught.value)


def test_an_unknown_document_type_is_answered_with_the_known_ones(make_ctx: MakeCtx) -> None:
    with pytest.raises(ArgumentError, match="purchase_order") as err:
        create_document(make_ctx(), doc_type="po", doc_id="PO-08", lines=[])
    assert "the document types are" in str(err.value)


def test_a_blank_source_document_means_no_source(world: Conn, make_ctx: MakeCtx) -> None:
    """A model that has no source often sends an empty text: that is no source, not a
    document id the case lacks."""
    create_document(make_ctx(), doc_type="request", doc_id="REQ-11", source_doc_id=" ", lines=[])
    assert one(world, "SELECT source_doc_id FROM core.document WHERE doc_id = 'REQ-11'") == {
        "source_doc_id": None
    }
