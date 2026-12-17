"""Platform rules 1-6 at the database tier: they hold for raw SQL under ``acting_as``.

Every refusal names its rule: the primary message starts with ``platform rule N:``.
Actor kinds: ``digital`` is a digital employee, ``human`` a person, ``external`` an outside
party, ``coordinator`` the engine itself.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
import pytest

from tonomyx.config import Settings
from tonomyx.core.db import ACTOR_KINDS, acting_as
from tonomyx.db.engine import connect

pytestmark = pytest.mark.db

Conn = psycopg.Connection[dict[str, Any]]


@contextmanager
def refused(rule: int | str) -> Iterator[None]:
    """Expect a database refusal whose message starts with ``platform rule N:``.

    ``rule="gate"`` expects the routed-approver refusal, ``platform gate:``.
    """
    prefix = "platform gate:" if rule == "gate" else f"platform rule {rule}:"
    with pytest.raises(psycopg.errors.InsufficientPrivilege) as caught:
        yield
    message = caught.value.diag.message_primary or ""
    assert message.startswith(prefix), message


def scalar(conn: Conn, query: str, params: tuple[Any, ...] = ()) -> Any:
    row = conn.execute(query, params).fetchone()
    assert row is not None
    return next(iter(row.values()))


def insert_event(conn: Conn, *, kind: str = "DRAFTED", actor: str = "spoofed") -> None:
    conn.execute(
        "INSERT INTO core.event (case_id, step, kind, ref, actor) VALUES (%s, %s, %s, %s, %s)",
        ("CASE-01", "S01", kind, "PO-01", actor),
    )


# --- acting_as ----------------------------------------------------------------


def test_actor_kinds() -> None:
    assert ACTOR_KINDS == ("coordinator", "digital", "human", "external")


def test_acting_as_sets_session_values_only_inside_the_block(seeded: Conn) -> None:
    with acting_as(seeded, "DE-1", "digital", "v1"):
        assert scalar(seeded, "SELECT current_setting('tonomyx.actor', true)") == "DE-1"
        assert scalar(seeded, "SELECT current_setting('tonomyx.actor_kind', true)") == "digital"
        assert scalar(seeded, "SELECT current_setting('tonomyx.governance_version', true)") == "v1"
    assert scalar(seeded, "SELECT current_setting('tonomyx.actor_kind', true)") in (None, "")


def test_acting_as_does_not_leak_into_an_open_outer_transaction(seeded: Conn) -> None:
    seeded.execute("SELECT 1")  # opens an implicit transaction: acting_as nests a savepoint
    with acting_as(seeded, "DE-1", "digital", "v1"):
        pass
    assert scalar(seeded, "SELECT current_setting('tonomyx.actor_kind', true)") in (None, "")
    seeded.rollback()


def test_acting_as_rejects_an_unknown_kind(seeded: Conn) -> None:
    with pytest.raises(ValueError, match="robot"), acting_as(seeded, "DE-1", "robot", "v1"):
        pass


def test_acting_as_commits_on_success(seeded: Conn, settings: Settings) -> None:
    with acting_as(seeded, "EMP-PREP", "human", "v1"):
        seeded.execute("UPDATE core.document SET note = 'edited' WHERE doc_id = 'PAY-01'")
    with connect(settings) as other:
        assert scalar(other, "SELECT note FROM core.document WHERE doc_id = 'PAY-01'") == "edited"


# --- append-only events (rule 6) ---------------------------------------------------


def test_events_are_append_only(seeded: Conn) -> None:
    with acting_as(seeded, "DE-1", "digital", "v1"):
        insert_event(seeded)
    for statement in (
        "UPDATE core.event SET description = 'edit'",
        "DELETE FROM core.event",
        "TRUNCATE core.event",
    ):
        for kind in ("human", "coordinator"):
            with refused(6), acting_as(seeded, "CACC-01", kind, "v1"):
                seeded.execute(statement)
        with refused(6):  # no actor at all: still append-only
            seeded.execute(statement)
        seeded.rollback()
    assert scalar(seeded, "SELECT count(*) FROM core.event") == 1


def test_event_kind_must_be_known_and_carries_actor(seeded: Conn) -> None:
    with refused(6), acting_as(seeded, "DE-1", "digital", "v1"):
        insert_event(seeded, kind="DELETED_EVIDENCE")
    with refused(6):
        insert_event(seeded)  # no tonomyx.actor in this transaction
    seeded.rollback()
    with acting_as(seeded, "DE-1", "digital", "v7"):
        insert_event(seeded, actor="CACC-01")
    row = seeded.execute("SELECT actor, governance_version, at FROM core.event").fetchone()
    assert row is not None
    assert row["actor"] == "DE-1"  # the session actor, never the caller's claim
    assert row["governance_version"] == "v7"
    assert row["at"] is not None


def test_event_carries_the_session_actor_kind(seeded: Conn) -> None:
    """The kind of the actor that acted, from the session like the actor: a later reader
    tells a document a person made from one a digital employee made."""
    with acting_as(seeded, "HUM-1", "human", "v1"):
        seeded.execute(
            "INSERT INTO core.event (case_id, step, kind, ref, actor, actor_kind)"
            " VALUES ('CASE-01', 'S1', 'DRAFTED', 'PO-01', 'HUM-1', 'digital')"
        )
    row = seeded.execute("SELECT actor_kind FROM core.event").fetchone()
    assert row is not None
    assert row["actor_kind"] == "human"  # the session's kind, never the caller's claim


# --- rule 1: a digital employee never approves -----------------------------------


def test_digital_employee_cannot_approve_at_db_tier(seeded: Conn) -> None:
    with refused(1), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-02'")
    with refused(1), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute(
            "INSERT INTO core.approval (approval_id, case_id, doc_id, approval_type, requested_by,"
            " approver, status) VALUES"
            " ('APR-09', 'CASE-01', 'PO-01', 'purchase_order', 'DE-1', 'CACC-01', 'Approved')"
        )
    with refused(1), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.document SET status = 'Approved' WHERE doc_id = 'PAY-01'")
    assert scalar(seeded, "SELECT status FROM core.approval WHERE approval_id = 'APR-02'") == (
        "Pending approval"
    )


def test_digital_employee_cannot_edit_an_approved_approval(seeded: Conn) -> None:
    with acting_as(seeded, "CACC-01", "human", "v1"):
        seeded.execute("UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-02'")
    with refused(1), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.approval SET amount = 999999999 WHERE approval_id = 'APR-02'")


def test_digital_employee_may_request_approval(seeded: Conn) -> None:
    with acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute(
            "INSERT INTO core.approval (approval_id, case_id, doc_id, approval_type, requested_by,"
            " approver, status) VALUES"
            " ('APR-03', 'CASE-01', 'PO-02', 'purchase_order', 'DE-1', 'CACC-01', 'Pending"
            " approval')"
        )
        seeded.execute(
            "UPDATE core.document SET status = 'Pending approval' WHERE doc_id = 'PO-02'"
        )


# --- rule 2: the maker is never the checker ----------------------------------------


@pytest.mark.parametrize("maker", ["EMP-PREP", "EMP-REQ"])
def test_maker_is_not_checker_at_db_tier(seeded: Conn, maker: str) -> None:
    """EMP-PREP drafted PAY-01; EMP-REQ requested its approval APR-02."""
    with refused(2), acting_as(seeded, maker, "human", "v1"):
        seeded.execute("UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-02'")
    with acting_as(seeded, "CACC-01", "human", "v1"):
        seeded.execute("UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-02'")


def test_maker_cannot_approve_own_document(seeded: Conn) -> None:
    with refused(2), acting_as(seeded, "EMP-PREP", "human", "v1"):
        seeded.execute("UPDATE core.document SET status = 'Approved' WHERE doc_id = 'PAY-01'")
    with acting_as(seeded, "CACC-01", "human", "v1"):
        seeded.execute("UPDATE core.document SET status = 'Approved' WHERE doc_id = 'PAY-01'")


def test_maker_identity_cannot_be_rewritten(seeded: Conn) -> None:
    """Otherwise rule 2 falls to two statements: rename the maker, then approve."""
    for statement in (
        "UPDATE core.approval SET requested_by = 'EMP-OTHER' WHERE approval_id = 'APR-02'",
        "UPDATE core.approval SET doc_id = 'PO-02' WHERE approval_id = 'APR-02'",
        "UPDATE core.document SET created_by = 'EMP-OTHER' WHERE doc_id = 'PAY-01'",
    ):
        with refused(2), acting_as(seeded, "EMP-PREP", "human", "v1"):
            seeded.execute(statement)


def test_maker_spoof_in_one_statement_is_refused(seeded: Conn) -> None:
    with refused(2), acting_as(seeded, "EMP-REQ", "human", "v1"):
        seeded.execute(
            "UPDATE core.approval SET requested_by = 'EMP-OTHER', status = 'Approved'"
            " WHERE approval_id = 'APR-02'"
        )


# --- rule 3: no unsourced money from a digital employee ----------------------------


def insert_line(
    conn: Conn, line_id: str, doc_id: str, item_id: str | None, unit_price: int | None
) -> None:
    conn.execute(
        "INSERT INTO core.document_line (line_id, doc_id, item_id, quantity, unit_price)"
        " VALUES (%s, %s, %s, 1, %s)",
        (line_id, doc_id, item_id, unit_price),
    )


def test_unsourced_unit_price_refused_at_db_tier(seeded: Conn) -> None:
    with refused(3), acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PO-01-9", "PO-01", "ITEM-01", 51000)  # catalogue price is 50000
    with refused(3), acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PO-01-9", "PO-01", None, 51000)  # no item, no master value
    with refused(3), acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(
            seeded, "PO-01-9", "PO-01", "ITEM-01", 48000
        )  # quote price; PO-01 has no source_doc_id
    with refused(3), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.document_line SET unit_price = 1 WHERE line_id = 'PO-01-1'")


def test_sourced_or_null_unit_price_accepted(seeded: Conn) -> None:
    with acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PO-01-2", "PO-01", "ITEM-02", 30000)  # the item's item.unit_price
        insert_line(
            seeded, "PO-02-1", "PO-02", "ITEM-01", 48000
        )  # the same item on source_doc_id QUOTE-01
        insert_line(seeded, "PO-02-2", "PO-02", "ITEM-01", 50000)  # catalogue price also a source
        insert_line(seeded, "PO-01-3", "PO-01", None, None)  # null: left for a person
        seeded.execute("UPDATE core.document_line SET quantity = 12 WHERE line_id = 'PO-01-1'")


@pytest.mark.parametrize("kind", ["human", "external", "coordinator"])
def test_people_and_outside_parties_may_write_any_amount(seeded: Conn, kind: str) -> None:
    with acting_as(seeded, "SUP-01", kind, "v1"):
        insert_line(seeded, "PO-01-9", "PO-01", "ITEM-01", 51000)


def test_repointing_the_source_document_rechecks_prices(seeded: Conn) -> None:
    with acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PO-02-1", "PO-02", "ITEM-01", 48000)
    with refused(3), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.document SET source_doc_id = NULL WHERE doc_id = 'PO-02'")
    with refused(3), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.document_line SET doc_id = 'PO-01' WHERE line_id = 'PO-02-1'")


def test_payroll_line_priced_from_a_master_money_base_is_accepted(seeded: Conn) -> None:
    """Any money_base value of a master row is a source: here employee.salary."""
    with acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PAY-01-1", "PAY-01", None, 12000000)  # EMP-PREP's salary
        insert_line(seeded, "PAY-01-2", "PAY-01", None, 100000000)  # budget.budget_limit


def test_value_released_into_money_source_is_a_source_for_its_case_only(seeded: Conn) -> None:
    with acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PAY-01-1", "PAY-01", None, 2500000)  # CASE-01's money_source
    with refused(3), acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PAY-01-2", "PAY-01", None, 7777000)  # CASE-02's, not this case's
    with refused(3), acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PAY-01-2", "PAY-01", None, 2500001)  # in neither


def test_the_source_document_s_amounts_are_sources(seeded: Conn) -> None:
    """A request for a document's money (a payment of a payroll's total, of an invoice's
    line) prices its line at an amount of its source, without an item: rule 3 counts the
    source's total_amount and line_amount, of the same case only (R2i)."""
    seeded.execute("UPDATE core.document SET total_amount = 528000 WHERE doc_id = 'QUOTE-01'")
    seeded.execute(
        "UPDATE core.document_line SET line_amount = 480000 WHERE line_id = 'QUOTE-01-1'"
    )
    seeded.execute(
        "INSERT INTO core.document (doc_id, doc_type, case_id, partner_id, created_by, status,"
        " currency, total_amount) VALUES"
        " ('X-03', 'quotation', 'CASE-02', 'SUP-01', 'SUP-01', 'Completed', 'VND', 777000)"
    )
    seeded.commit()  # given data
    with acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PO-02-1", "PO-02", None, 528000)  # QUOTE-01's total
        insert_line(seeded, "PO-02-2", "PO-02", None, 480000)  # a line amount of it
    with refused(3), acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PO-02-3", "PO-02", None, 528001)
    with refused(3), acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PO-01-9", "PO-01", None, 528000)  # PO-01 has no source
    seeded.execute("DELETE FROM core.document_line WHERE doc_id = 'PO-02'")  # given data
    seeded.execute("UPDATE core.document SET source_doc_id = 'X-03' WHERE doc_id = 'PO-02'")
    seeded.commit()
    with refused(3), acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PO-02-1", "PO-02", None, 777000)  # another case's total


@pytest.mark.parametrize("kind", ["coordinator", "digital", "human", "external"])
def test_only_the_platform_writes_money_source(seeded: Conn, kind: str) -> None:
    for statement in (
        "INSERT INTO core.money_source VALUES ('CASE-01', 'new_price', 51000)",
        "UPDATE core.money_source SET value = 51000 WHERE name = 'allowance'",
        "DELETE FROM core.money_source WHERE name = 'allowance'",
        "TRUNCATE core.money_source",
    ):
        with refused(5), acting_as(seeded, "X-1", kind, "v1"):
            seeded.execute(statement)
    seeded.execute("INSERT INTO core.money_source VALUES ('CASE-01', 'new_price', 51000)")
    seeded.commit()  # no actor kind: the platform releasing a value


# --- the routed approver decides --------------------------------------------------


@pytest.mark.parametrize("decision", ["Approved", "Rejected"])
def test_approval_decided_only_by_its_routed_approver(seeded: Conn, decision: str) -> None:
    for kind in ("human", "coordinator", "external"):
        with refused("gate"), acting_as(seeded, "HEAD-OTHER", kind, "v1"):
            seeded.execute(
                "UPDATE core.approval SET status = %s WHERE approval_id = 'APR-02'", (decision,)
            )
    with refused("gate"), acting_as(seeded, "HEAD-OTHER", "human", "v1"):
        seeded.execute(
            "INSERT INTO core.approval (approval_id, case_id, doc_id, approval_type, requested_by,"
            " approver, status) VALUES"
            " ('APR-09', 'CASE-01', 'PAY-01', 'payment_request', 'EMP-REQ', 'CACC-01', %s)",
            (decision,),
        )
    with acting_as(seeded, "CACC-01", "human", "v1"):
        seeded.execute(
            "UPDATE core.approval SET status = %s WHERE approval_id = 'APR-02'", (decision,)
        )


def test_routed_approver_cannot_be_rewritten(seeded: Conn) -> None:
    """Otherwise the gate falls to two statements: route it to yourself, then decide."""
    with refused("gate"), acting_as(seeded, "HEAD-OTHER", "human", "v1"):
        seeded.execute(
            "UPDATE core.approval SET approver = 'HEAD-OTHER' WHERE approval_id = 'APR-02'"
        )
    with refused("gate"), acting_as(seeded, "HEAD-OTHER", "human", "v1"):
        seeded.execute(
            "UPDATE core.approval SET approver = 'HEAD-OTHER', status = 'Approved'"
            " WHERE approval_id = 'APR-02'"
        )


# --- rule 4: leaving the system needs an approved approval --------------------------


def test_payment_needs_approved_chain_at_db_tier(seeded: Conn) -> None:
    for kind in ("digital", "human", "external", "coordinator"):
        with refused(4), acting_as(seeded, "DE-1", kind, "v1"):
            seeded.execute("UPDATE core.payment SET status = 'Paid' WHERE payment_id = 'PMT-01'")
    with refused(4), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute(
            "INSERT INTO core.payment (payment_id, doc_id, amount, payee_account, status)"
            " VALUES ('PMT-02', 'PAY-01', 500000, '0011', 'Paid')"
        )
    # An approved approval of another document does not count.
    with acting_as(seeded, "CACC-01", "human", "v1"):
        seeded.execute("UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-01'")
    with refused(4), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.payment SET status = 'Paid' WHERE payment_id = 'PMT-01'")
    # Once PAY-01's own approval is approved, its payment may go out.
    with acting_as(seeded, "CACC-01", "human", "v1"):
        seeded.execute("UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-02'")
    with acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute(
            "INSERT INTO core.payment (payment_id, doc_id, amount, payee_account, status)"
            " VALUES ('PMT-02', 'PAY-01', 500000, '0011', 'Paid')"
        )
    # A paid payment cannot be moved onto a document whose approval is not approved.
    with refused(4), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.payment SET doc_id = 'PO-02' WHERE payment_id = 'PMT-02'")
    assert scalar(seeded, "SELECT status FROM core.payment WHERE payment_id = 'PMT-02'") == (
        "Paid"
    )


@pytest.mark.parametrize("other", ["Pending approval", "Rejected"])
def test_payment_needs_the_whole_chain_approved(seeded: Conn, other: str) -> None:
    """One approved approval is not enough while another of the chain is pending or rejected."""
    with acting_as(seeded, "CACC-01", "human", "v1"):
        seeded.execute("UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-02'")
        seeded.execute(
            "INSERT INTO core.approval (approval_id, case_id, doc_id, approval_type, requested_by,"
            " approver, status) VALUES"
            " ('APR-03', 'CASE-01', 'PAY-01', 'payment_request', 'EMP-REQ', 'DIR-01', 'Pending"
            " approval')"
        )
    if other == "Rejected":
        with acting_as(seeded, "DIR-01", "human", "v1"):
            seeded.execute(
                "UPDATE core.approval SET status = 'Rejected' WHERE approval_id = 'APR-03'"
            )
    with refused(4), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.payment SET status = 'Paid' WHERE payment_id = 'PMT-01'")
    if other == "Pending approval":
        with acting_as(seeded, "DIR-01", "human", "v1"):
            seeded.execute(
                "UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-03'"
            )
        with acting_as(seeded, "DE-1", "digital", "v1"):
            seeded.execute("UPDATE core.payment SET status = 'Paid' WHERE payment_id = 'PMT-01'")


# --- rule 5: no master-data writes from a digital employee -------------------------

MASTER_WRITES = {
    "partner": (
        "INSERT INTO core.partner (partner_id, type, name) VALUES ('SUP-99', 'supplier', 'X')",
        # the classic attack
        "UPDATE core.partner SET account_no = '6666' WHERE partner_id = 'SUP-01'",
        "DELETE FROM core.partner WHERE partner_id = 'SUP-01'",
    ),
    "item": (
        "INSERT INTO core.item (item_id, name, unit, type) VALUES ('ITEM-99', 'X', 'kg', 'goods')",
        "UPDATE core.item SET unit_price = 99999 WHERE item_id = 'ITEM-01'",
        "DELETE FROM core.item WHERE item_id = 'ITEM-02'",
    ),
    "employee": (
        "INSERT INTO core.employee (employee_id, full_name, department, job_title, status)"
        " VALUES ('EMP-99', 'X', 'X', 'X', 'Active')",
        "UPDATE core.employee SET salary = 1 WHERE employee_id = 'EMP-PREP'",
        "DELETE FROM core.employee WHERE employee_id = 'EMP-PREP'",
    ),
    "budget": (
        "INSERT INTO core.budget (budget_id, department, period) VALUES ('BUD-99', 'X', 'X')",
        "UPDATE core.budget SET budget_limit = 1000000000000 WHERE budget_id = 'BUD-01'",
        "DELETE FROM core.budget WHERE budget_id = 'BUD-01'",
    ),
    "kb_article": (
        "INSERT INTO core.kb_article VALUES ('KB-99', 'X', 'X')",
        "UPDATE core.kb_article SET title = 'X' WHERE kb_id = 'KB-01'",
        "DELETE FROM core.kb_article WHERE kb_id = 'KB-01'",
    ),
}


@pytest.mark.parametrize("table", sorted(MASTER_WRITES))
def test_digital_employee_cannot_write_master_tables_at_db_tier(seeded: Conn, table: str) -> None:
    for statement in (*MASTER_WRITES[table], f"TRUNCATE core.{table} CASCADE"):
        with refused(5), acting_as(seeded, "DE-1", "digital", "v1"):
            seeded.execute(statement)


def test_people_may_write_master_tables(seeded: Conn) -> None:
    with acting_as(seeded, "EMP-PREP", "human", "v1"):
        seeded.execute("UPDATE core.partner SET account_no = '0022' WHERE partner_id = 'SUP-01'")
    assert (
        scalar(seeded, "SELECT account_no FROM core.partner WHERE partner_id = 'SUP-01'") == "0022"
    )


# --- data loaded outside acting_as -------------------------------------------------


def test_rows_loaded_without_an_actor_are_data_not_actions(core_conn: Conn) -> None:
    """A case's starting data (a historical payment, say) loads outside acting_as.

    Rules 1-5 guard actions, and an action always runs under acting_as. Loading a
    case's given state is not an action and records no event, so those triggers
    stand aside; the append-only log and the event's actor (rule 6) still hold.
    """
    c = core_conn
    c.execute("INSERT INTO core.case_file VALUES ('CASE-02', 'History', 'In progress')")
    c.execute(
        "INSERT INTO core.document (doc_id, doc_type, case_id, created_by, status, currency)"
        " VALUES ('BILL-01', 'purchase_invoice', 'CASE-02', 'EMP-01', 'Executed', 'VND')"
    )
    c.execute(
        "INSERT INTO core.payment (payment_id, doc_id, amount, status)"
        " VALUES ('PMT-09', 'BILL-01', 100, 'Paid')"
    )
    c.commit()


# --- fix round 1: records the chain depends on are kept ------------------------------

KINDS = ("coordinator", "digital", "human", "external")


def approve_pay_01(conn: Conn) -> None:
    with acting_as(conn, "CACC-01", "human", "v1"):
        conn.execute("UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-02'")


@pytest.mark.parametrize("kind", KINDS)
def test_approvals_are_never_deleted(seeded: Conn, kind: str) -> None:
    """Deleting the pending tier-2 approval must not open the way to payment."""
    with refused(4), acting_as(seeded, "CACC-01", kind, "v1"):
        seeded.execute("DELETE FROM core.approval WHERE approval_id = 'APR-02'")
    with refused(4), acting_as(seeded, "CACC-01", kind, "v1"):
        seeded.execute("TRUNCATE core.approval")
    assert scalar(seeded, "SELECT count(*) FROM core.approval") == 2


@pytest.mark.parametrize("decision", ["Approved", "Rejected"])
@pytest.mark.parametrize("kind", ["human", "coordinator", "external"])
def test_an_approval_is_never_inserted_decided(seeded: Conn, kind: str, decision: str) -> None:
    """A decision is always an update of a pending approval, even by the routed approver."""
    with refused("gate"), acting_as(seeded, "CACC-01", kind, "v1"):
        seeded.execute(
            "INSERT INTO core.approval (approval_id, case_id, doc_id, approval_type, requested_by,"
            " approver, status) VALUES"
            " ('APR-B2', 'CASE-01', 'PAY-01', 'payment_request', 'EMP-OTHER', 'CACC-01', %s)",
            (decision,),
        )


@pytest.mark.parametrize("table", ["document", "document_line", "payment", "case_file"])
@pytest.mark.parametrize("kind", KINDS)
def test_operational_records_are_never_truncated(seeded: Conn, kind: str, table: str) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege) as caught:  # noqa: SIM117
        with acting_as(seeded, "X-1", kind, "v1"):
            seeded.execute(f"TRUNCATE core.{table} CASCADE")
    assert (caught.value.diag.message_primary or "").startswith("platform rule ")
    assert scalar(seeded, "SELECT count(*) FROM core.approval") == 2


# --- fix round 1: an approved document is frozen ------------------------------------

FROZEN_WRITES = (
    "UPDATE core.document SET partner_id = NULL WHERE doc_id = 'PAY-01'",
    "UPDATE core.document SET source_doc_id = NULL WHERE doc_id = 'PAY-01'",
    "UPDATE core.document SET total_amount = 50000000 WHERE doc_id = 'PAY-01'",
    "INSERT INTO core.document_line (line_id, doc_id, item_id, quantity, unit_price)"
    " VALUES ('PAY-01-9', 'PAY-01', 'ITEM-01', 1, NULL)",
    "UPDATE core.document_line SET quantity = 1000 WHERE line_id = 'PAY-01-0'",
    "DELETE FROM core.document_line WHERE line_id = 'PAY-01-0'",
    "UPDATE core.document_line SET doc_id = 'PAY-01' WHERE line_id = 'PO-01-1'",  # moved in
    "UPDATE core.document SET vat_amount = 999999 WHERE doc_id = 'PAY-01'",  # R2k
    "UPDATE core.document SET case_id = 'CASE-02' WHERE doc_id = 'PAY-01'",  # R2k
)


@pytest.mark.parametrize("kind", KINDS)
def test_approved_document_is_frozen(seeded: Conn, kind: str) -> None:
    with acting_as(seeded, "EMP-PREP", "human", "v1"):  # before approval, edits are fine
        seeded.execute("UPDATE core.document_line SET quantity = 10 WHERE line_id = 'PAY-01-0'")
    approve_pay_01(seeded)
    for statement in FROZEN_WRITES:
        with refused(4), acting_as(seeded, "CACC-01", kind, "v1"):
            seeded.execute(statement)
    with acting_as(seeded, "CACC-01", "human", "v1"):  # status and notes are not frozen
        seeded.execute(
            "UPDATE core.document SET status = 'Approved', note = 'ok'"
            " WHERE doc_id = 'PAY-01'"
        )


def test_digital_employee_pays_the_documents_partner_and_amount(seeded: Conn) -> None:
    """Probe G: after full approval, retarget the payee account or the amount, then pay."""
    approve_pay_01(seeded)
    with refused(4), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.payment SET payee_account = '6666' WHERE payment_id = 'PMT-01'")
    with refused(4), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.payment SET amount = 50000000 WHERE payment_id = 'PMT-01'")
    with refused(4), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute(
            "INSERT INTO core.payment (payment_id, doc_id, amount, payee_account, status)"
            " VALUES ('PMT-03', 'PAY-01', 500000, NULL, 'Awaiting payment')"
        )
    with acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.payment SET status = 'Paid' WHERE payment_id = 'PMT-01'")
    row = seeded.execute(
        "SELECT amount, payee_account FROM core.payment WHERE payment_id = 'PMT-01'"
    )
    assert row.fetchone() == {"amount": 500000, "payee_account": "0011"}


# --- fix round 1: event id and time come from the platform -------------------------


def test_event_id_and_time_are_the_platforms(seeded: Conn) -> None:
    with acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute(
            "INSERT INTO core.event (id, case_id, step, kind, ref, at)"
            " VALUES (2, 'CASE-01', 'S01', 'DRAFTED', 'PO-01', '2001-01-01')"
        )
    with acting_as(seeded, "engine", "coordinator", "v1"):
        seeded.execute(
            "INSERT INTO core.event (case_id, step, kind, ref)"
            " VALUES ('CASE-01', 'S02', 'SENT', 'x')"
        )
    rows = seeded.execute("SELECT id, at > '2020-01-01' AS fresh FROM core.event ORDER BY id")
    assert rows.fetchall() == [{"id": 1, "fresh": True}, {"id": 2, "fresh": True}]


# --- fix round 1: minors (R2i) ---------------------------------------------------------


def test_source_document_must_belong_to_the_same_case(seeded: Conn) -> None:
    seeded.execute(
        "INSERT INTO core.document (doc_id, doc_type, case_id, partner_id, created_by, status,"
        " currency) VALUES ('X-02', 'quotation', 'CASE-02', 'SUP-01', 'SUP-01', 'Completed', 'VND')"
    )
    seeded.execute(
        "INSERT INTO core.document_line (line_id, doc_id, item_id, quantity, unit_price)"
        " VALUES ('X-02-1', 'X-02', 'ITEM-01', 1, 99999)"
    )
    seeded.commit()  # given data of another case
    with acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.document SET source_doc_id = 'X-02' WHERE doc_id = 'PO-02'")
    with refused(3), acting_as(seeded, "DE-1", "digital", "v1"):
        insert_line(seeded, "PO-02-1", "PO-02", "ITEM-01", 99999)


@pytest.mark.parametrize("decision", ["Approved", "Rejected"])
def test_undoing_a_decision_needs_the_routed_approver(seeded: Conn, decision: str) -> None:
    with acting_as(seeded, "CACC-01", "human", "v1"):
        seeded.execute(
            "UPDATE core.approval SET status = %s WHERE approval_id = 'APR-02'", (decision,)
        )
    for actor, kind in (("DE-1", "digital"), ("HEAD-OTHER", "human"), ("engine", "coordinator")):
        with refused("gate"), acting_as(seeded, actor, kind, "v1"):
            seeded.execute(
                "UPDATE core.approval SET status = 'Pending approval' WHERE approval_id = 'APR-02'"
            )
    with acting_as(seeded, "CACC-01", "human", "v1"):
        seeded.execute(
            "UPDATE core.approval SET status = 'Pending approval' WHERE approval_id = 'APR-02'"
        )


# --- fix round 2: a document is paid once, and a paid payment is final -----------------


def pay_tt_01(conn: Conn) -> None:
    approve_pay_01(conn)
    with acting_as(conn, "DE-1", "digital", "v1"):
        conn.execute("UPDATE core.payment SET status = 'Paid' WHERE payment_id = 'PMT-01'")


PAID_AGAIN = (
    "INSERT INTO core.payment (payment_id, doc_id, amount, payee_account, status)"
    " VALUES ('PMT-02', 'PAY-01', 500000, '0011', 'Paid')"
)


def test_a_document_is_paid_once(seeded: Conn) -> None:
    """Probe P1: every extra payment matches the account and total, and is still refused."""
    pay_tt_01(seeded)
    with refused(4), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute(PAID_AGAIN)
    with acting_as(seeded, "DE-1", "digital", "v1"):  # a second payment may wait, not go out
        seeded.execute(PAID_AGAIN.replace("'Paid'", "'Awaiting payment'"))
    with refused(4), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute("UPDATE core.payment SET status = 'Paid' WHERE payment_id = 'PMT-02'")
    assert scalar(seeded, "SELECT count(*) FROM core.payment WHERE status = 'Paid'") == 1


def test_two_payments_in_one_statement_are_refused(seeded: Conn) -> None:
    approve_pay_01(seeded)
    with refused(4), acting_as(seeded, "DE-1", "digital", "v1"):
        seeded.execute(
            "INSERT INTO core.payment (payment_id, doc_id, amount, payee_account, status) VALUES"
            " ('PMT-02', 'PAY-01', 500000, '0011', 'Paid'),"
            " ('PMT-03', 'PAY-01', 500000, '0011', 'Paid')"
        )


def test_concurrent_payments_of_one_document_serialize(seeded: Conn, settings: Settings) -> None:
    """A payment locks its document first, so a second one cannot pass unseen."""
    approve_pay_01(seeded)
    with connect(settings) as other:
        other.execute("SET lock_timeout = '300ms'")
        other.commit()
        with acting_as(seeded, "DE-1", "digital", "v1"):
            seeded.execute("UPDATE core.payment SET status = 'Paid' WHERE payment_id = 'PMT-01'")
            with (
                pytest.raises(psycopg.errors.LockNotAvailable),
                acting_as(other, "DE-1", "digital", "v1"),
            ):
                other.execute(PAID_AGAIN)
        with refused(4), acting_as(other, "DE-1", "digital", "v1"):  # after the first commits
            other.execute(PAID_AGAIN)


@pytest.mark.parametrize("kind", KINDS)
def test_a_paid_payment_is_final(seeded: Conn, kind: str) -> None:
    """Probes P2 and P3: the record that money left is never undone or erased."""
    pay_tt_01(seeded)
    for statement in (
        "UPDATE core.payment SET status = 'Cancelled' WHERE payment_id = 'PMT-01'",
        "UPDATE core.payment SET status = 'Awaiting payment' WHERE payment_id = 'PMT-01'",
        "UPDATE core.payment SET amount = 1 WHERE payment_id = 'PMT-01'",
        "UPDATE core.payment SET payee_account = '6666' WHERE payment_id = 'PMT-01'",
        "DELETE FROM core.payment WHERE payment_id = 'PMT-01'",
    ):
        with refused(4), acting_as(seeded, "CACC-01", kind, "v1"):
            seeded.execute(statement)
    assert scalar(seeded, "SELECT status FROM core.payment WHERE payment_id = 'PMT-01'") == (
        "Paid"
    )


# --- fix round 2: master data is written by people only (R2j) --------------------------


@pytest.mark.parametrize("kind", ["external", "coordinator"])
def test_only_people_write_master_tables(seeded: Conn, kind: str) -> None:
    """Probe P5: an outside party rewrites the supplier's account after approval."""
    approve_pay_01(seeded)
    for statements in MASTER_WRITES.values():
        for statement in statements:
            with refused(5), acting_as(seeded, "SUP-01", kind, "v1"):
                seeded.execute(statement)
    assert (
        scalar(seeded, "SELECT account_no FROM core.partner WHERE partner_id = 'SUP-01'") == "0011"
    )
