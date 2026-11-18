"""Fixtures for the engine: a small company, a small process template and fake actors.

The company (pack): the coordinator ``COORD-01`` (coordinator), the digital employee
``DE-PUR`` (drafts documents, may request approvals), the head of purchasing
``HEAD-PUR`` and the director ``DIR`` (people who decide ``purchase_order``) and the supplier
``SUP-01`` (an outside party). Purchase orders (``purchase_order``) up to 1000000 go to
``HEAD-PUR``, above to ``DIR`` (maker-checker). Master rows come as CSV strings, as a pack's do.

The process template:

    open (open_case) -> draft (create_document, DE) -> review (check, DE, optional)
      -> ask (request_approval, DE) -> decide (decide_approval, HEAD)
      decide: next -> end (stop); on pending -> hold (wait)

The fakes play whatever a test scripts per step id, only through the toolbox.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import psycopg
import pytest

from tests.core_fixtures import fresh_core
from tonomyx.config import Settings
from tonomyx.contracts.clock import FixedClock
from tonomyx.contracts.token import InMemoryJtiStore, TaskToken, TokenIssuer
from tonomyx.enforce.ceiling import PLATFORM_CEILING
from tonomyx.engine import CaseInstance, Delivery, EnvironmentToolbox, StepOutcome, StepToolbox
from tonomyx.governance.pack import ApprovalRule, CompanyPack, Policy, Role, Tier
from tonomyx.governance.template import (
    Duties,
    ProcessTemplate,
    RoleScope,
    TemplateRole,
    TemplateStep,
)

Conn = psycopg.Connection[dict[str, Any]]
Script = Callable[[StepToolbox], StepOutcome]

GOVERNANCE_VERSION = "gv-engine-1"
CASE_ID = "CASE-01"
APPROVED = "Approved"


@pytest.fixture
def conn(settings: Settings) -> Iterator[Conn]:
    """A connection to a freshly reset, empty ``core`` schema."""
    with fresh_core(settings) as c:
        yield c


def pack() -> CompanyPack:
    policy = Policy(
        approval_rules={
            "purchase_order": ApprovalRule(
                "purchase_order", True, (Tier(Decimal("1000000"), "HEAD-PUR"), Tier(None, "DIR"))
            ),
        },
        caps={"purchase_order_limit": Decimal("5000000"), "rate": Decimal("0.5")},
        tolerances={"price": Decimal("0.05"), "quantity": Decimal("2")},
        statutory_refs=(),
    )
    roles = (
        Role("COORD-01", "coordinator", frozenset(), False, frozenset()),
        Role("DE-PUR", "digital", frozenset({"document"}), True, frozenset()),
        Role("HEAD-PUR", "human", frozenset(), False, frozenset({"purchase_order"})),
        Role("SUP-01", "external", frozenset(), False, frozenset()),
        # Every tier's approver is a person of the pack (validator, final review M1).
        Role("DIR", "human", frozenset(), False, frozenset({"purchase_order"})),
    )
    master = {
        "partner": [
            {
                "partner_id": "SUP-01",
                "type": "supplier",
                "name": "Company A",
                "tax_code": "",
                "rank": "",
                "credit_limit": "",
                "bank": "VCB",
                "account_no": "0011",
            }
        ],
        "item": [
            {
                "item_id": "ITEM-01",
                "name": "Steel",
                "unit": "kg",
                "type": "goods",
                "unit_price": "50000",
                "stock_qty": "",
                "max_discount": "",
            }
        ],
    }
    return CompanyPack("Test company", "p-1", roles, policy, (), master)


def de_scope(**changes: Any) -> RoleScope:
    scope = RoleScope(
        tools=PLATFORM_CEILING["digital"].tools,
        read=PLATFORM_CEILING["digital"].read,
        draft=frozenset({"document", "document_line"}),
        may_open_approvals=True,
        budget_usd=Decimal("0.50"),
        autonomy="L1",
    )
    return replace(scope, **changes)


def template(
    *steps: TemplateStep, de: RoleScope | None = None, **step_changes: Any
) -> ProcessTemplate:
    """The test template. ``step_changes`` maps a step id to a dict of field changes;
    extra ``steps`` are added (or replace the step of the same id)."""
    roles = (
        TemplateRole("coord", "coordinator", Duties(), None),
        TemplateRole(
            "de",
            "digital",
            Duties(drafts=frozenset({"document"}), may_request=True),
            de or de_scope(),
        ),
        TemplateRole("head", "human", Duties(decides=frozenset({"purchase_order"})), None),
        TemplateRole("sup", "external", Duties(), None),
    )
    base = [
        TemplateStep("open", "open_case", "coord", {"title": "Buy supplies"}, next="draft"),
        TemplateStep(
            "draft",
            "create_document",
            "de",
            {"doc": "order", "doc_type": "purchase_order"},
            guidance="Create the purchase order.",
            next="review",
        ),
        TemplateStep(
            "review",
            "check",
            "de",
            {"expr": "price_is_valid"},
            guidance="Check the price.",
            optional=True,
            next="ask",
            on={"flag": "end"},
        ),
        TemplateStep(
            "ask",
            "request_approval",
            "de",
            {"id": "appr_order", "doc": "order", "approval_type": "purchase_order"},
            guidance="Submit for approval.",
            next="decide",
        ),
        TemplateStep(
            "decide",
            "decide_approval",
            "head",
            {"approval": "appr_order", "decision": "decision"},
            next="end",
            on={"pending": "hold"},
        ),
        TemplateStep("end", "stop", "coord", {"reason": "Completed purchase"}),
        TemplateStep("hold", "wait", "coord", {"for": "approval_decision"}),
    ]
    by_id = {s.id: s for s in base}
    for s in steps:
        by_id[s.id] = s
    for sid, changes in step_changes.items():
        by_id[sid] = replace(by_id[sid], **changes)
    return ProcessTemplate("purchasing", "Purchasing", "1.0", roles, "open", by_id)


def instance(data: dict[str, list[dict[str, Any]]] | None = None) -> CaseInstance:
    return CaseInstance(
        CASE_ID, "Buy steel for the workshop", "Need to buy 10 kg of steel", data or {}
    )


def issuer(clock: FixedClock | None = None) -> TokenIssuer:
    return TokenIssuer(
        clock or FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC)), InMemoryJtiStore()
    )


class RecordingIssuer(TokenIssuer):
    """An issuer that remembers every task token it issued and every one redeemed."""

    def __init__(self, clock: FixedClock | None = None) -> None:
        super().__init__(
            clock or FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC)), InMemoryJtiStore()
        )
        self.issued: list[TaskToken] = []
        self.redeemed: list[str] = []

    def issue_task_token(self, **kwargs: Any) -> TaskToken:
        token = super().issue_task_token(**kwargs)
        self.issued.append(token)
        return token

    def redeem_task_token(self, token: TaskToken) -> TaskToken:
        out = super().redeem_task_token(token)
        self.redeemed.append(token.jti)
        return out


class FakeExecutor:
    """Plays the script of each step id; a step with no script is skipped."""

    def __init__(self, script: dict[str, Script] | None = None) -> None:
        self.script = script or {}
        self.seen: list[tuple[str, str]] = []
        self.toolboxes: list[StepToolbox] = []

    def perform(self, step: TemplateStep, role_code: str, toolbox: StepToolbox) -> StepOutcome:
        self.seen.append((step.id, role_code))
        self.toolboxes.append(toolbox)
        play = self.script.get(step.id)
        return "skipped" if play is None else play(toolbox)


class FakeEnvironment:
    """Plays the script of each person's or outside party's step id. Before an executor
    step it delivers ``deliveries[step id]`` (nothing when absent) and records the call
    in ``prepared``."""

    def __init__(
        self,
        script: dict[str, Script] | None = None,
        deliveries: dict[str, Delivery] | None = None,
    ) -> None:
        self.script = script or {}
        self.deliveries = deliveries or {}
        self.seen: list[tuple[str, str, str]] = []
        self.prepared: list[tuple[str, str]] = []

    def _play(
        self, who: str, step: TemplateStep, role_code: str, toolbox: StepToolbox
    ) -> StepOutcome:
        self.seen.append((who, step.id, role_code))
        play = self.script.get(step.id)
        return "skipped" if play is None else play(toolbox)

    def person(self, step: TemplateStep, role_code: str, toolbox: StepToolbox) -> StepOutcome:
        return self._play("person", step, role_code, toolbox)

    def outside(self, step: TemplateStep, role_code: str, toolbox: StepToolbox) -> StepOutcome:
        return self._play("outside", step, role_code, toolbox)

    def prepare(self, step: TemplateStep, role_code: str, toolbox: EnvironmentToolbox) -> Delivery:
        self.prepared.append((step.id, role_code))
        return self.deliveries.get(step.id, Delivery())


# --- the usual scripts ----------------------------------------------------------------


def draft_order(box: StepToolbox, quantity: int = 10) -> StepOutcome:
    box.call(
        "create_document",
        doc_type="purchase_order",
        doc_id="PO-01",
        partner_id="SUP-01",
        lines=[{"item_id": "ITEM-01", "quantity": quantity, "unit_price": 50000}],
    )
    return "done"


def check_price(box: StepToolbox) -> StepOutcome:
    rows = box.call("read_records", table="document_line", where={"doc_id": "PO-01"})["rows"]
    return "pass" if all(r["unit_price"] == 50000 for r in rows) else "flag"


def ask_approval(box: StepToolbox) -> StepOutcome:
    box.call(
        "request_approval", approval_id="APR-01", doc_id="PO-01", approval_type="purchase_order"
    )
    return "done"


def approve(box: StepToolbox) -> StepOutcome:
    box.call("decide_approval", approval_id="APR-01", decision=APPROVED)
    return "approved"


def no_decision(box: StepToolbox) -> StepOutcome:
    return "pending"


def de_script(**overrides: Script) -> dict[str, Script]:
    return {"draft": draft_order, "review": check_price, "ask": ask_approval, **overrides}


def rows(conn: Conn, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    out = conn.execute(query, params).fetchall()
    conn.commit()
    return out


CORE_TABLES = (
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
    "money_source",
)


def snapshot(conn: Conn) -> dict[str, list[dict[str, Any]]]:
    """Every core table's rows in a stable order; the event time is left out."""
    out = {}
    for table in CORE_TABLES:
        found = rows(conn, f"SELECT * FROM core.{table} ORDER BY 1, 2")
        out[table] = [{k: v for k, v in r.items() if k != "at"} for r in found]
    return out
