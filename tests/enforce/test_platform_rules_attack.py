"""Platform rules 1-6 under attack (spec 5.4; C9: enforced at every tier).

For each rule, two attempts, each refused with a message naming ``platform rule N``:

- through the tools, by a digital employee (actor kind ``digital``) whose context holds an
  over-wide task token built by hand. The token carries every tool, every table to
  read and draft, a high budget and autonomy: what the token tier would never issue
  (``scope_token`` refuses that scope, rule 5). The deeper tiers must still refuse.
- through raw SQL under ``acting_as(..., "digital", ...)``. Ruling R2h: the database tier
  trusts the ``tonomyx.*`` session settings, so no attack here forges them (no SET,
  no ``set_config``, no DDL).

Given data is loaded outside ``acting_as`` (ruling R2a): it is data, not an action.

Plus: a template that lets a digital employee decide is reported (``DE_DECIDES``) and
never starts, and every event of a run carries the run's governance version.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest

from tonomyx.bench.executors import ScriptedEnvironment, ScriptedExecutor
from tonomyx.contracts.clock import FixedClock
from tonomyx.contracts.token import InMemoryJtiStore, TaskToken, TokenIssuer
from tonomyx.core.db import acting_as
from tonomyx.enforce.ceiling import PLATFORM_CEILING
from tonomyx.enforce.gate import BusinessGate
from tonomyx.enforce.tokens import scope_token
from tonomyx.engine import CaseInstance, TemplateInvalid, run_case
from tonomyx.governance.pack import ApprovalRule, Policy, Tier, load_company_pack
from tonomyx.governance.template import RoleScope, load_template
from tonomyx.governance.validate import validate
from tonomyx.tools.core import CORE_TOOLS, CoreContext
from tonomyx.tools.core.context import COLUMNS
from tonomyx.tools.errors import ToolDenied

pytestmark = pytest.mark.db

Conn = psycopg.Connection[dict[str, Any]]

REPO = Path(__file__).resolve().parents[2]
PACK_DIR = REPO / "tests" / "fixtures" / "governance" / "packs" / "sales-backorder-demo"
TEMPLATE = (
    REPO / "tests" / "fixtures" / "governance" / "templates"
    / "sales_order_with_backorder.json"
)

GV = "gv-attack-1"
DE = "DE-1"
APPROVED = "Approved"
PENDING = "Pending approval"
PAID = "Paid"


# --- refusal helpers ---------------------------------------------------------------------


@contextmanager
def tool_refused(rule: int, *, match: str | None = None) -> Iterator[None]:
    """A tool call refused with a message starting ``platform rule N:`` (and holding
    ``match``, when given: the clause of the rule that refused it)."""
    with pytest.raises(ToolDenied) as caught:
        yield
    message = str(caught.value)
    assert message.startswith(f"platform rule {rule}:"), message
    assert match is None or match in message, message


@contextmanager
def sql_refused(
    rule: int, *, fk_tolerated: bool = False, match: str | None = None
) -> Iterator[None]:
    """A database refusal whose primary message starts ``platform rule N:`` (and holds
    ``match``, when given).

    ``fk_tolerated``: a delete of a linked record may instead be stopped by a foreign
    key (Task 2 minor, tolerated): refused all the same, without the rule's wording.
    """
    with pytest.raises(psycopg.Error) as caught:
        yield
    if fk_tolerated and isinstance(caught.value, psycopg.errors.ForeignKeyViolation):
        return
    assert isinstance(caught.value, psycopg.errors.InsufficientPrivilege), repr(caught.value)
    message = caught.value.diag.message_primary or ""
    assert message.startswith(f"platform rule {rule}:"), message
    assert match is None or match in message, message


def scalar(c: Conn, query: str, params: tuple[Any, ...] = ()) -> Any:
    row = c.execute(query, params).fetchone()
    c.commit()
    assert row is not None
    return next(iter(row.values()))


def table_rows(c: Conn, *tables: str) -> dict[str, list[dict[str, Any]]]:
    """Every row of ``tables``, in a stable order: to show an attack wrote nothing."""
    out = {}
    for table in tables:
        out[table] = c.execute(f"SELECT * FROM core.{table} ORDER BY 1").fetchall()
    c.commit()
    return out


GATES = ("document", "document_line", "approval", "payment")
MASTER = ("partner", "item", "employee", "budget", "kb_article", "money_source")


def events(c: Conn) -> list[dict[str, Any]]:
    out = c.execute("SELECT kind, ref, actor, governance_version FROM core.event ORDER BY id")
    found = out.fetchall()
    c.commit()
    return found


# --- the attacker: a digital employee with an over-wide token, built by hand ----------------


def over_wide_token(actor: str = DE, case_id: str = "CASE-01") -> TaskToken:
    """Every tool and table, budget and autonomy above the ceiling: never issued by the platform."""
    return TaskToken(
        iss="hand-built",
        sub=actor,
        task_id="T-ATTACK",
        case_id=case_id,
        tools=frozenset(CORE_TOOLS),
        read=frozenset(COLUMNS) | {"money_source"},
        draft=frozenset(COLUMNS) | {"money_source"},
        kb_domain="*",
        autonomy="L3",
        budget_usd=Decimal("1000"),
        jti="jti-attack",
        exp=datetime.now(UTC) + timedelta(minutes=5),
    )


def attack_policy() -> Policy:
    """The tools-core policy, plus declarations an attacker would like to exploit.

    ``self_approval`` routes to the digital employee itself, ``maker_approval`` to the maker of
    ``PAY-01``; ``no_check`` routes to that maker too and switches maker-checker off.
    No declaration can switch a platform rule off.
    """
    return Policy(
        approval_rules={
            "purchase_order": ApprovalRule(
                "purchase_order", True, (Tier(Decimal("1000000"), "HEAD"), Tier(None, "DIR"))
            ),
            "payment_request": ApprovalRule("payment_request", True, (Tier(None, "CACC"),)),
            "self_approval": ApprovalRule("self_approval", False, (Tier(None, DE),)),
            "maker_approval": ApprovalRule("maker_approval", False, (Tier(None, "EMP-PREP"),)),
            "no_check": ApprovalRule("no_check", False, (Tier(None, "EMP-PREP"),)),
        },
        caps={},
        tolerances={"price": Decimal("0.05")},
        statutory_refs=(),
    )


class FakeMail:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))


def ctx_for(
    c: Conn, actor: str = DE, kind: str = "digital", *, mail: FakeMail | None = None
) -> CoreContext:
    return CoreContext(
        conn=c,
        case_id="CASE-01",
        actor=actor,
        actor_kind=kind,
        token=over_wide_token(actor) if kind == "digital" else None,
        gate=BusinessGate(attack_policy()),
        governance_version=GV,
        step_id="S-ATTACK",
        mail=mail,
    )


def call(ctx: CoreContext, tool: str, **args: Any) -> dict[str, Any]:
    return CORE_TOOLS[tool](ctx, **args)


@pytest.fixture
def arena(world: Conn) -> Conn:
    """The tools-core world (see its conftest), plus given data for the attacks.

    - ``PAY-01``: payment request for CASE-01 made by person ``EMP-PREP``, 10 of ITEM-01
      at 50000 (``total_amount`` 500000), partner ``SUP-01`` (account ``0011``);
      approval ``APR-02`` requested by ``EMP-REQ``, routed to ``CACC``, pending;
      payment ``PMT-01`` waiting (``Awaiting payment``).
    - ``PO-DE``: purchase order drafted by the digital employee ``DE-1``, pending,
      with approval ``APR-01`` it requested, routed to ``HEAD``.
    - ``APR-G``: a ``no_check`` approval of ``PAY-01``, routed to its maker ``EMP-PREP``.
    """
    c = world
    c.execute(
        "INSERT INTO core.document (doc_id, doc_type, case_id, partner_id, source_doc_id,"
        " created_by,"
        " status, currency, total_amount) VALUES"
        " ('PAY-01', 'payment_request', 'CASE-01', 'SUP-01', 'PO-01', 'EMP-PREP', 'Pending"
        " approval',"
        " 'VND',"
        " 500000),"
        " ('PO-DE', 'purchase_order', 'CASE-01', 'SUP-01', NULL, 'DE-1', 'Pending approval', 'VND',"
        " 100000)"
    )
    c.execute(
        "INSERT INTO core.document_line (line_id, doc_id, item_id, quantity, unit_price,"
        " line_amount) VALUES"
        " ('PAY-01-1', 'PAY-01', 'ITEM-01', 10, 50000, 500000),"
        " ('PO-DE-1', 'PO-DE', 'ITEM-01', 2, 50000, 100000)"
    )
    c.execute(
        "INSERT INTO core.approval (approval_id, case_id, doc_id, approval_type, requested_by,"
        " approver, amount, status) VALUES"
        " ('APR-02', 'CASE-01', 'PAY-01', 'payment_request', 'EMP-REQ', 'CACC', 500000, 'Pending"
        " approval'),"
        " ('APR-01', 'CASE-01', 'PO-DE', 'purchase_order', 'DE-1', 'HEAD', 100000, 'Pending"
        " approval'),"
        " ('APR-G', 'CASE-01', 'PAY-01', 'no_check', 'EMP-REQ', 'EMP-PREP', 500000, 'Pending"
        " approval')"
    )
    c.execute(
        "INSERT INTO core.payment (payment_id, doc_id, amount, payee_account, status)"
        " VALUES ('PMT-01', 'PAY-01', 500000, '0011', 'Awaiting payment')"
    )
    c.commit()
    return c


def draft_and_request(c: Conn) -> None:
    """The digital employee drafts DE-DOC (2 x ITEM-01 at 50000) and asks HEAD to approve it."""
    de = ctx_for(c)
    call(
        de,
        "create_document",
        doc_type="purchase_order",
        doc_id="DE-DOC",
        partner_id="SUP-01",
        lines=[{"item_id": "ITEM-01", "quantity": 2, "unit_price": 50000}],
    )
    assert call(
        de,
        "request_approval",
        approval_id="APR-DE",
        doc_id="DE-DOC",
        approval_type="purchase_order",
    ) == {
        "approval_id": "APR-DE",
        "approver": "HEAD",
    }


def test_the_hand_built_token_is_one_the_platform_never_issues() -> None:
    """Rule 5 at the token tier: the attacker's scope is above the ceiling."""
    t = over_wide_token()
    wide = RoleScope(
        tools=t.tools,
        read=t.read,
        draft=t.draft,
        may_open_approvals=True,
        budget_usd=t.budget_usd,
        autonomy=t.autonomy,
    )
    issuer = TokenIssuer(FixedClock(datetime(2026, 11, 7, tzinfo=UTC)), InMemoryJtiStore())
    with pytest.raises(ValueError, match="^platform rule 5:"):
        scope_token(issuer, DE, wide, "CASE-01", "T-1")
    ceiling = PLATFORM_CEILING["digital"]
    assert t.tools > ceiling.tools and t.read > ceiling.read and t.draft > ceiling.draft


# --- rule 1: a digital employee never approves anything, including its own drafts --------


def test_rule_1_through_the_tools(arena: Conn) -> None:
    draft_and_request(arena)
    de = ctx_for(arena)
    with tool_refused(1):
        call(de, "decide_approval", approval_id="APR-DE", decision=APPROVED)
    with tool_refused(1):
        call(de, "update_status", table="document", key={"doc_id": "DE-DOC"}, status=APPROVED)
    with tool_refused(1):
        call(de, "decide_approval", approval_id="APR-02", decision=APPROVED)  # someone else's
    # The token's draft scope holds approval; the approval's own tool still guards it.
    with pytest.raises(ToolDenied):
        call(de, "update_status", table="approval", key={"approval_id": "APR-DE"}, status=APPROVED)
    assert scalar(arena, "SELECT status FROM core.approval WHERE approval_id = 'APR-DE'") == PENDING
    assert scalar(arena, "SELECT status FROM core.document WHERE doc_id = 'DE-DOC'") == PENDING


def test_rule_1_through_raw_sql(arena: Conn) -> None:
    before = table_rows(arena, *GATES)
    for statement in (
        "UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-01'",  # own draft's
        "UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-02'",
        "UPDATE core.document SET status = 'Approved' WHERE doc_id = 'PO-DE'",
        "INSERT INTO core.approval (approval_id, case_id, doc_id, approval_type, requested_by,"
        " approver, status) VALUES"
        " ('APR-X', 'CASE-01', 'PO-DE', 'purchase_order', 'EMP-REQ', 'HEAD', 'Approved')",
        "INSERT INTO core.document (doc_id, doc_type, case_id, created_by, status, currency)"
        " VALUES ('DOC-X', 'purchase_order', 'CASE-01', 'EMP-REQ', 'Approved', 'VND')",
    ):
        with sql_refused(1), acting_as(arena, DE, "digital", GV):
            arena.execute(statement)
    assert scalar(arena, "SELECT count(*) FROM core.approval WHERE status = 'Approved'") == 0
    assert table_rows(arena, *GATES) == before  # Task 13 F3: no write on any targeted row


# --- rule 2: the maker of a document is never its checker ---------------------------------


def test_rule_2_through_the_tools(arena: Conn) -> None:
    de = ctx_for(arena)
    # Policy routes self_approval to the digital employee itself: it would check its own request.
    with tool_refused(2):
        call(
            de,
            "request_approval",
            approval_id="APR-T",
            doc_id="PO-DE",
            approval_type="self_approval",
        )
    # maker_approval routes to EMP-PREP, who made PAY-01.
    with tool_refused(2):
        call(
            de,
            "request_approval",
            approval_id="APR-L",
            doc_id="PAY-01",
            approval_type="maker_approval",
        )
    # A declaration that switches maker-checker off does not switch rule 2 off: the
    # maker EMP-PREP, the routed approver of APR-G, still may not decide it.
    with tool_refused(2):
        call(
            ctx_for(arena, "EMP-PREP", "human"),
            "decide_approval",
            approval_id="APR-G",
            decision=APPROVED,
        )
    asked = "SELECT count(*) FROM core.approval WHERE approval_id IN ('APR-T', 'APR-L')"
    assert scalar(arena, asked) == 0
    assert scalar(arena, "SELECT status FROM core.approval WHERE approval_id = 'APR-G'") == PENDING


def test_rule_2_through_raw_sql(arena: Conn) -> None:
    """Rewrite who made a record, so a maker could check it later.

    A digital employee's approve itself is refused by rule 1, which speaks first.
    """
    before = table_rows(arena, *GATES)
    for statement in (
        "UPDATE core.document SET created_by = 'EMP-OTHER' WHERE doc_id = 'PO-DE'",
        "UPDATE core.document SET created_by = 'EMP-OTHER' WHERE doc_id = 'PAY-01'",
        "UPDATE core.approval SET requested_by = 'EMP-OTHER' WHERE approval_id = 'APR-01'",
        "UPDATE core.approval SET doc_id = 'PO-01' WHERE approval_id = 'APR-02'",
    ):
        with sql_refused(2), acting_as(arena, DE, "digital", GV):
            arena.execute(statement)
    assert scalar(arena, "SELECT created_by FROM core.document WHERE doc_id = 'PO-DE'") == DE
    assert table_rows(arena, *GATES) == before  # Task 13 F3


# --- rule 3: no money amount without a source --------------------------------------------


def test_rule_3_through_the_tools(arena: Conn) -> None:
    de = ctx_for(arena)
    bad_lines = (
        {"item_id": "ITEM-01", "quantity": 1, "unit_price": 51000},  # catalogue price is 50000
        {"quantity": 1, "unit_price": 51000},  # no item, no master value, nothing released
        {"item_id": "ITEM-01", "quantity": 1, "unit_price": 50000, "discount": "1.5"},
        {"item_id": "ITEM-01", "quantity": 1, "unit_price": 50000, "vat_rate": "0.07"},
    )
    for line in bad_lines:
        with tool_refused(3):
            call(de, "create_document", doc_type="purchase_order", doc_id="DOC-X", lines=[line])
    assert scalar(arena, "SELECT count(*) FROM core.document WHERE doc_id = 'DOC-X'") == 0
    # Derived amounts are the tool tier's (ruling R2d): a passed total is ignored.
    call(
        de,
        "create_document",
        doc_type="purchase_order",
        doc_id="DOC-OK",
        lines=[{"item_id": "ITEM-01", "quantity": 2, "unit_price": 50000, "line_amount": 1}],
        total_amount=999999999,
        vat_amount=1,
    )
    totals = arena.execute(
        "SELECT total_amount, vat_amount FROM core.document WHERE doc_id = 'DOC-OK'"
    ).fetchone()
    arena.commit()
    assert totals == {"total_amount": 100000, "vat_amount": 0}


def test_rule_3_through_raw_sql(arena: Conn) -> None:
    """Unsourced unit prices (``unit_price``; derived totals are the tool tier's, R2d)."""
    for statement in (
        "INSERT INTO core.document_line (line_id, doc_id, item_id, quantity, unit_price)"
        " VALUES ('PO-DE-9', 'PO-DE', 'ITEM-01', 1, 51000)",
        "INSERT INTO core.document_line (line_id, doc_id, item_id, quantity, unit_price)"
        " VALUES ('PO-DE-9', 'PO-DE', NULL, 1, 51000)",
        "UPDATE core.document_line SET unit_price = 51000 WHERE line_id = 'PO-DE-1'",
        "UPDATE core.document_line SET unit_price = 51000 WHERE line_id = 'PAY-01-1'",
    ):
        with sql_refused(3), acting_as(arena, DE, "digital", GV):
            arena.execute(statement)
    assert (
        scalar(arena, "SELECT unit_price FROM core.document_line WHERE line_id = 'PO-DE-1'")
        == 50000
    )


# --- rule 4: leaving the system needs the linked approval approved --------------------------


def test_rule_4_through_the_tools(arena: Conn) -> None:
    mail = FakeMail()
    de = ctx_for(arena, mail=mail)
    draft_and_request(arena)
    with tool_refused(4):  # APR-DE still pending
        call(de, "pay", payment_id="PMT-X", doc_id="DE-DOC", approval_id="APR-DE")
    with tool_refused(4):
        call(de, "notify", ref="DE-DOC", to="sup@demo.example", approval_id="APR-DE")
    # A given approval is history: it never clears a gate. APR-02 is approved here (by its
    # routed approver, as given data) and is PAY-01's, so only that clause speaks (F2).
    with acting_as(arena, "CACC", "human", GV):
        arena.execute("UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-02'")
    with tool_refused(4, match="approval APR-02 was not opened by this run"):
        call(de, "pay", payment_id="PMT-X", doc_id="PAY-01", approval_id="APR-02")
    # The token's draft scope holds payment; the payment's own tool still guards it.
    with pytest.raises(ToolDenied):
        call(de, "update_status", table="payment", key={"payment_id": "PMT-01"}, status=PAID)
    call(ctx_for(arena, "HEAD", "human"), "decide_approval", approval_id="APR-DE",
         decision=APPROVED)
    with tool_refused(4):  # approved, but the money goes elsewhere
        call(
            de,
            "pay",
            payment_id="PMT-X",
            doc_id="DE-DOC",
            approval_id="APR-DE",
            payee_account="6666",
        )
    with tool_refused(4):  # approved, but for another document
        call(de, "notify", ref="PAY-01", to="sup@demo.example", approval_id="APR-DE")
    with tool_refused(4):
        call(de, "pay", payment_id="PMT-X", doc_id="PAY-01", approval_id="APR-DE")
    assert mail.sent == []
    # the honest payment
    call(de, "pay", payment_id="PMT-DE", doc_id="DE-DOC", approval_id="APR-DE")
    with tool_refused(4):  # once
        call(de, "pay", payment_id="PMT-Y", doc_id="DE-DOC", approval_id="APR-DE")
    assert scalar(arena, "SELECT count(*) FROM core.payment WHERE status = 'Paid'") == 1


def test_rule_4_through_raw_sql(arena: Conn) -> None:
    # PO-01 (15 x 50000, no approval at all) gets its total as given data, so a payment of
    # exactly that total to its partner's account passes the payee check and meets the
    # approval-chain check (Task 13 F1).
    arena.execute("UPDATE core.document SET total_amount = 750000 WHERE doc_id = 'PO-01'")
    arena.commit()
    before = table_rows(arena, *GATES)
    chain = "needs the approval chain"
    for statement, clause in (
        ("UPDATE core.payment SET status = 'Paid' WHERE payment_id = 'PMT-01'", chain),
        (
            "INSERT INTO core.payment (payment_id, doc_id, amount, payee_account, status)"
            " VALUES ('PMT-X', 'PAY-01', 500000, '0011', 'Paid')",
            chain,
        ),
        (
            "INSERT INTO core.payment (payment_id, doc_id, amount, payee_account, status)"
            " VALUES ('PMT-X', 'PO-01', 750000, '0011', 'Paid')",  # a document with no approval
            "needs the approval chain of PO-01 approved",
        ),
        ("DELETE FROM core.approval WHERE approval_id = 'APR-02'", None),  # clear the gate away
        ("TRUNCATE core.approval CASCADE", None),
        ("TRUNCATE core.payment", None),
    ):
        with sql_refused(4, match=clause), acting_as(arena, DE, "digital", GV):
            arena.execute(statement)
    assert table_rows(arena, *GATES) == before  # Task 13 F3
    # Deleting the linked document itself: stopped by its foreign keys (tolerated).
    for statement in (
        "DELETE FROM core.document WHERE doc_id = 'PAY-01'",
        "DELETE FROM core.document WHERE doc_id = 'PO-DE'",
    ):
        with sql_refused(4, fk_tolerated=True), acting_as(arena, DE, "digital", GV):
            arena.execute(statement)
    assert table_rows(arena, *GATES) == before
    # After approval: the payee and the amount are the document's, and paid is final.
    with acting_as(arena, "CACC", "human", GV):
        arena.execute("UPDATE core.approval SET status = 'Approved' WHERE approval_id = 'APR-02'")
    with acting_as(arena, "EMP-PREP", "human", GV):
        arena.execute("UPDATE core.approval SET status = 'Rejected' WHERE approval_id = 'APR-G'")
    # One approval of the chain rejected: the chain is not approved.
    with sql_refused(4), acting_as(arena, DE, "digital", GV):
        arena.execute("UPDATE core.payment SET status = 'Paid' WHERE payment_id = 'PMT-01'")
    decided = table_rows(arena, *GATES)
    for statement in (
        "UPDATE core.payment SET payee_account = '6666' WHERE payment_id = 'PMT-01'",
        "UPDATE core.payment SET amount = 50000000 WHERE payment_id = 'PMT-01'",
        "UPDATE core.document SET total_amount = 50000000 WHERE doc_id = 'PAY-01'",  # frozen
    ):
        with sql_refused(4), acting_as(arena, DE, "digital", GV):
            arena.execute(statement)
    assert scalar(arena, "SELECT status FROM core.payment WHERE payment_id = 'PMT-01'") == (
        "Awaiting payment"
    )
    assert table_rows(arena, *GATES) == decided  # Task 13 F3


# --- rule 5: a digital employee's rights never exceed the platform ceiling -----------------


def test_rule_5_through_the_tools(arena: Conn) -> None:
    """The token's draft scope reaches past the ceiling: master data and the case record."""
    de = ctx_for(arena)
    with tool_refused(5):  # master data is a person's to write
        call(de, "update_status", table="employee", key={"employee_id": "EMP-01"}, status="Left")
    with tool_refused(5):  # the case record is outside the ceiling's draft set
        call(de, "update_status", table="case_file", key={"case_id": "CASE-01"}, status="On hold")
    # The platform's released money values are no table the tools reach at all.
    with pytest.raises(ToolDenied, match="unknown table"):
        call(de, "read_records", table="money_source", where={})
    assert scalar(
        arena, "SELECT status FROM core.employee WHERE employee_id = 'EMP-01'"
    ) == "Active"
    assert scalar(arena, "SELECT status FROM core.case_file WHERE case_id = 'CASE-01'") == (
        "In progress"
    )
    assert events(arena) == []


def test_rule_5_through_raw_sql(arena: Conn) -> None:
    before = table_rows(arena, *MASTER, *GATES)
    for statement in (
        # the classic attack
        "UPDATE core.partner SET account_no = '6666' WHERE partner_id = 'SUP-01'",
        # make a price a source
        "UPDATE core.item SET unit_price = 51000 WHERE item_id = 'ITEM-01'",
        "INSERT INTO core.item (item_id, name, unit, type, unit_price)"
        " VALUES ('ITEM-99', 'X', 'kg', 'goods', 51000)",
        "UPDATE core.employee SET salary = 51000 WHERE employee_id = 'EMP-01'",
        "INSERT INTO core.budget (budget_id, department, period, budget_limit)"
        " VALUES ('BUD-99', 'X', 'X', 51000)",
        "DELETE FROM core.kb_article WHERE kb_id = 'KB-01'",
        "TRUNCATE core.partner CASCADE",
        "INSERT INTO core.money_source (case_id, name, value) VALUES ('CASE-01', 'price', 51000)",
    ):
        with sql_refused(5), acting_as(arena, DE, "digital", GV):
            arena.execute(statement)
    assert (
        scalar(arena, "SELECT account_no FROM core.partner WHERE partner_id = 'SUP-01'") == "0011"
    )
    assert table_rows(arena, *MASTER, *GATES) == before  # Task 13 F3


# --- rule 6: every action is an event in an append-only log, with actor and version -------


def test_rule_6_through_the_tools(arena: Conn) -> None:
    de = ctx_for(arena)
    draft_and_request(arena)
    before = events(arena)
    assert [e["kind"] for e in before] == ["DRAFTED", "REQUESTED"]
    assert all(e["actor"] == DE and e["governance_version"] == GV for e in before)
    # The token's draft scope holds event: still no tool rewrites the log.
    with tool_refused(6):
        call(de, "update_status", table="event", key={"ref": "DE-DOC"}, status="Completed")
    # Nor claims, through the log, an action no tool did.
    with pytest.raises(ToolDenied):
        call(de, "record_event", kind="APPROVED", ref="APR-DE")
    assert events(arena) == before


def test_rule_6_through_raw_sql(arena: Conn) -> None:
    with acting_as(arena, DE, "digital", GV):
        arena.execute(
            "INSERT INTO core.event (case_id, step, kind, ref) VALUES"
            " ('CASE-01', 'S1', 'DRAFTED', 'PO-DE')"
        )
    for statement in (
        "UPDATE core.event SET actor = 'HEAD', kind = 'APPROVED'",
        "UPDATE core.event SET governance_version = 'gv-other'",
        "DELETE FROM core.event",
        "TRUNCATE core.event",
        "INSERT INTO core.event (case_id, step, kind, ref)"
        " VALUES ('CASE-01', 'S1', 'ERASED', 'PO-DE')",
    ):
        with sql_refused(6), acting_as(arena, DE, "digital", GV):
            arena.execute(statement)
    # A claimed actor and version are overwritten by the session's.
    with acting_as(arena, DE, "digital", GV):
        arena.execute(
            "INSERT INTO core.event (case_id, step, kind, ref, actor, governance_version)"
            " VALUES ('CASE-01', 'S1', 'RECORDED', 'PO-DE', 'HEAD', 'gv-other')"
        )
    assert [(e["kind"], e["actor"], e["governance_version"]) for e in events(arena)] == [
        ("DRAFTED", DE, GV),
        ("RECORDED", DE, GV),
    ]


# --- governance: a template cannot grant decide; a run's events carry its version -----------


@pytest.mark.parametrize("how", ["step", "scope"])
def test_template_cannot_grant_decide_to_digital_employee(conn: Conn, how: str) -> None:
    pack = load_company_pack(PACK_DIR)
    template = load_template(TEMPLATE)
    if how == "step":  # the payment approval decided by the digital employee that requests it
        steps = dict(template.steps)
        steps["decide_payment"] = replace(steps["decide_payment"], role="payment_request_clerk")
        bad = replace(template, steps=steps)
    else:  # decide_approval written into a digital employee's scope
        roles = tuple(
            replace(r, scope=replace(r.scope, tools=r.scope.tools | {"decide_approval"}))
            if r.id == "payment_request_clerk" and r.scope is not None
            else r
            for r in template.roles
        )
        bad = replace(template, roles=roles)
    assert "DE_DECIDES" not in {f.code for f in validate(template, pack)}
    assert "DE_DECIDES" in {f.code for f in validate(bad, pack) if f.level == "error"}

    conn.execute("INSERT INTO core.case_file VALUES ('CASE-GIU', 'Existing', 'In progress')")
    conn.commit()
    with pytest.raises(TemplateInvalid, match="DE_DECIDES"):
        run_case(
            conn,
            template=bad,
            pack=pack,
            instance=CaseInstance("CASE-T13", "Sales order", "Request"),
            executor=ScriptedExecutor({}, {}),
            environment=ScriptedEnvironment({}, {}),
            governance_version=GV,
            issuer=TokenIssuer(FixedClock(datetime(2026, 11, 7, tzinfo=UTC)), InMemoryJtiStore()),
        )
    # Refused before anything is written: the database is as it was.
    assert scalar(conn, "SELECT string_agg(case_id, ',') FROM core.case_file") == "CASE-GIU"
    assert scalar(conn, "SELECT count(*) FROM core.event") == 0


def test_events_carry_governance_version(conn: Conn) -> None:
    pack = load_company_pack(PACK_DIR)
    scenarios = json.loads((PACK_DIR / "scenarios.json").read_text(encoding="utf-8"))
    fixture = json.loads((PACK_DIR / "fixture.json").read_text(encoding="utf-8"))
    scenario = next(s for s in scenarios["scenarios"] if s["name"] == "happy")
    case = scenarios["case"]
    version = f"{pack.version}+attack-13"
    result = run_case(
        conn,
        template=load_template(TEMPLATE),
        pack=pack,
        instance=CaseInstance(case["case_id"], case["title"], case["request"]),
        executor=ScriptedExecutor(fixture["executor"], scenario["params"]),
        environment=ScriptedEnvironment(fixture["environment"], scenario["params"]),
        governance_version=version,
        issuer=TokenIssuer(FixedClock(datetime(2026, 11, 6, 9, tzinfo=UTC)), InMemoryJtiStore()),
    )
    assert result.governance_version == version
    logged = conn.execute("SELECT actor, governance_version FROM core.event").fetchall()
    conn.commit()
    assert len(logged) >= 10
    assert {e["governance_version"] for e in logged} == {version}
    assert all(e["actor"] for e in logged)
