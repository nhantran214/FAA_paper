"""StepToolbox (ruling R7a): actors reach the tools only through it, bound to their step (R6d)."""

from __future__ import annotations

import contextlib
from dataclasses import replace
from typing import Any

import pytest

from tests.engine.conftest import (
    APPROVED,
    GOVERNANCE_VERSION,
    Conn,
    FakeEnvironment,
    FakeExecutor,
    RecordingIssuer,
    approve,
    de_scope,
    de_script,
    draft_order,
    instance,
    issuer,
    pack,
    rows,
    template,
)
from tonomyx.contracts.token import TASK_TOKEN_TTL
from tonomyx.engine import RunResult, StepToolbox, run_case
from tonomyx.engine.toolbox import tools_for_step
from tonomyx.governance.pack import ApprovalRule, CompanyPack, Role, Tier
from tonomyx.governance.template import Duties, ProcessTemplate, TemplateRole, TemplateStep
from tonomyx.tools.errors import ToolDenied

pytestmark = pytest.mark.db


def _run(conn: Conn, tpl=None, executor=None, environment=None, iss=None) -> RunResult:
    return run_case(
        conn,
        template=tpl or template(),
        pack=pack(),
        instance=instance(),
        executor=executor or FakeExecutor(de_script()),
        environment=environment or FakeEnvironment({"decide": approve}),
        governance_version=GOVERNANCE_VERSION,
        issuer=iss or issuer(),
    )


def test_tools_for_each_actor_kind() -> None:
    def step(type_: str) -> TemplateStep:
        return TemplateStep("s", type_, "r")

    assert tools_for_step(step("pay"), "digital") == {"pay", "read_records"}
    assert tools_for_step(step("decide_approval"), "human") == {"decide_approval"}
    assert tools_for_step(step("record_external_fact"), "external") == {
        "create_document",
        "record_event",
    }
    assert tools_for_step(step("check"), "coordinator") == {"read_records", "flag"}
    # A kind the step type does not allow gets nothing.
    assert tools_for_step(step("pay"), "human") == frozenset()
    assert tools_for_step(step("decide_approval"), "digital") == frozenset()
    assert tools_for_step(step("open_case"), "coordinator") == frozenset()


def test_request_must_name_the_steps_approval_type(conn: Conn) -> None:
    def wrong_type(box: StepToolbox) -> str:
        box.call(
            "request_approval", approval_id="APR-01", doc_id="PO-01",
            approval_type="payment_request"
        )
        return "done"

    result = _run(conn, executor=FakeExecutor(de_script(ask=wrong_type)))
    assert result.outcomes["ask"] == "refused"
    assert "approval_type" in result.refusals[0] and "purchase_order" in result.refusals[0]
    assert rows(conn, "SELECT * FROM core.approval") == []


@pytest.mark.parametrize("declared", ["quotation", ["quotation", "contract"]])
def test_document_must_be_of_a_declared_type(conn: Conn, declared: object) -> None:
    tpl = template(draft={"params": {"doc": "order", "doc_type": declared}})
    result = _run(conn, tpl=tpl)
    assert result.outcomes["draft"] == "refused"
    assert "doc_type" in result.refusals[0] and "purchase_order" in result.refusals[0]
    assert rows(conn, "SELECT * FROM core.document") == []


def test_list_of_declared_types_admits_each(conn: Conn) -> None:
    tpl = template(draft={"params": {"doc": "order", "doc_type": ["quotation", "purchase_order"]}})
    result = _run(conn, tpl=tpl)
    assert result.outcomes["draft"] == "done"


def test_a_list_of_declared_approval_types_admits_each(conn: Conn) -> None:
    """A template names the approval types a step may request under each name companies use
    for it (a text or a list, as doc_type); a type outside the list is still refused."""
    tpl = template(
        ask={"params": {"id": "pd", "doc": "order",
                        "approval_type": ["purchase", "purchase_order"]}}
    )
    result = _run(conn, tpl=tpl)
    assert result.outcomes["ask"] == "done"
    tpl = template(ask={"params": {"id": "pd", "doc": "order",
                                   "approval_type": ["purchase", "payment"]}})
    result = _run(conn, tpl=tpl)
    assert result.outcomes["ask"] == "refused"
    assert "approval_type" in result.refusals[0] and "payment" in result.refusals[0]


def test_a_tool_outside_the_step_is_refused(conn: Conn) -> None:
    def ask_early(box: StepToolbox) -> str:
        draft_order(box)
        box.call(
            "request_approval", approval_id="APR-01", doc_id="PO-01", approval_type="purchase_order"
        )
        return "done"

    result = _run(conn, executor=FakeExecutor(de_script(draft=ask_early)))
    assert result.outcomes["draft"] == "refused"
    assert "request_approval" in result.refusals[0]
    assert rows(conn, "SELECT * FROM core.approval") == []


def test_a_person_may_not_use_a_digital_employees_tool(conn: Conn) -> None:
    def person_pays(box: StepToolbox) -> str:
        box.call("pay", payment_id="PMT-01", doc_id="PO-01", approval_id="APR-01")
        return "approved"

    result = _run(conn, environment=FakeEnvironment({"decide": person_pays}))
    assert result.outcomes["decide"] == "refused"
    assert "pay" in result.refusals[0]
    assert rows(conn, "SELECT * FROM core.payment") == []


def test_an_expired_token_is_refused(conn: Conn) -> None:
    iss = RecordingIssuer()

    def slow(box: StepToolbox) -> str:
        iss.clock.advance(TASK_TOKEN_TTL.total_seconds() + 1)  # type: ignore[attr-defined]
        return draft_order(box)

    result = _run(conn, executor=FakeExecutor(de_script(draft=slow)), iss=iss)
    assert result.outcomes["draft"] == "refused"
    assert "expired" in result.refusals[0]
    assert rows(conn, "SELECT * FROM core.document") == []


def test_outside_party_records_its_fact(conn: Conn) -> None:
    receipt = TemplateStep(
        "receive",
        "record_external_fact",
        "sup",
        {"doc": "delivery_note", "event_kind": "SHIPPED", "doc_type": "waybill"},
        next="end",
    )

    def ship(box: StepToolbox) -> str:
        box.call(
            "create_document",
            doc_type="waybill",
            doc_id="WB-01",
            partner_id="SUP-01",
            lines=[{"item_id": "ITEM-01", "quantity": 10}],
            event_kind="SHIPPED",
        )
        return "done"

    tpl = template(receipt, decide={"next": "receive"})
    environment = FakeEnvironment({"decide": approve, "receive": ship})
    result = _run(conn, tpl=tpl, environment=environment)
    assert result.outcomes["receive"] == "done", result.refusals
    assert ("outside", "receive", "SUP-01") in environment.seen
    event = rows(conn, "SELECT kind, actor, step FROM core.event WHERE ref = 'WB-01'")
    assert event == [{"kind": "SHIPPED", "actor": "SUP-01", "step": "receive"}]


def test_engine_check_step_is_performed_with_engine_authority(conn: Conn) -> None:
    executor = FakeExecutor(de_script())
    tpl = template(review={"role": "coord", "guidance": ""})
    result = _run(conn, tpl=tpl, executor=executor)
    assert result.outcomes["review"] == "pass", result.refusals
    assert ("review", "COORD-01") in executor.seen
    box = executor.toolboxes[executor.seen.index(("review", "COORD-01"))]
    assert box.view.actor_kind == "coordinator" and box.view.has_token is False


# --- fix round 1: actor input is never trusted (I1) --------------------------------------------


@pytest.mark.parametrize(
    ("sid", "call"),
    [
        (
            "draft",
            lambda b: b.call(
                "create_document",
                doc_type=["purchase_order"],
                doc_id="PO-01",
                partner_id="SUP-01",
                lines=[],
            ),
        ),
        (
            "ask",
            lambda b: b.call(
                "request_approval",
                approval_id="APR-01",
                doc_id="PO-01",
                approval_type=["purchase_order"],
            ),
        ),
        ("review", lambda b: b.call("read_records", table=["x"], where={})),
        ("review", lambda b: b.call("read_records", table="document_line", where=None)),
        (
            "draft",
            lambda b: b.call(
                "create_document",
                doc_type="purchase_order",
                doc_id="PO-01",
                partner_id="SUP-01",
                lines="abc",
            ),
        ),
        (
            "draft",
            lambda b: b.call(
                "create_document",
                doc_type="purchase_order",
                doc_id="PO-01",
                partner_id="SUP-01",
                lines=[1],
            ),
        ),
        (
            "draft",
            lambda b: b.call(
                "create_document",
                doc_type="purchase_order",
                doc_id=123,
                partner_id="SUP-01",
                lines=[],
            ),
        ),
    ],
    ids=[
        "doc_type_list",
        "approval_type_list",
        "table_list",
        "where_none",
        "lines_text",
        "lines_int",
        "doc_id_int",
    ],
)
def test_malformed_arguments_are_refused_not_crashed(conn: Conn, sid: str, call: Any) -> None:
    def play(box: StepToolbox) -> str:
        call(box)
        return "pass" if sid == "review" else "done"

    script = de_script(**{sid: play})
    tpl = template(**{sid: {"on": {"refused": "hold"}}})
    result = _run(conn, tpl=tpl, executor=FakeExecutor(script))
    assert result.outcomes[sid] == "refused"
    assert result.stop == {"type": "wait", "for": "approval_decision", "step": "hold"}
    assert len(result.refusals) == 1 and result.refusals[0].startswith(f"{sid}: ")
    # The connection is still usable.
    assert len(rows(conn, "SELECT * FROM core.case_file")) == 1


# --- fix round 1: no tool-callable context reaches an actor (R7d) -------------------------------


def test_actors_get_a_view_not_a_context(conn: Conn) -> None:
    stash: dict[str, Any] = {}

    def draft(box: StepToolbox) -> str:
        stash["box"], stash["view"] = box, box.view
        return draft_order(box)

    def review(box: StepToolbox) -> str:
        view = stash["view"]
        assert (view.case_id, view.actor, view.actor_kind, view.step_id) == (
            "CASE-01",
            "DE-PUR",
            "digital",
            "draft",
        )
        assert view.has_token is True
        for name in ("conn", "token", "gate", "mail", "ctx"):
            assert not hasattr(view, name)
            assert not hasattr(box, name)
        with pytest.raises(AttributeError):
            view.actor = "HEAD-PUR"
        # The previous step's toolbox is closed.
        with pytest.raises(ToolDenied, match="closed"):
            stash["box"].call("read_records", table="document", where={})
        # A digital employee cannot release facts.
        assert not hasattr(box, "release_fact")
        return "pass"

    result = _run(conn, executor=FakeExecutor(de_script(draft=draft, review=review)))
    assert result.outcomes["review"] == "pass", result.refusals
    assert result.refusals == []


def test_environment_toolboxes_carry_no_token(conn: Conn) -> None:
    views: list[Any] = []

    def decide(box: StepToolbox) -> str:
        views.append(box.view)
        return approve(box)

    _run(conn, environment=FakeEnvironment({"decide": decide}))
    assert views[0].actor_kind == "human" and views[0].has_token is False


def test_the_environment_releases_a_fact(conn: Conn) -> None:
    def decide(box: Any) -> str:
        box.release_fact("received_quantity", 12)
        box.release_fact("received_quantity", 12)  # the same release again is a no-op
        with pytest.raises(ToolDenied, match="received_quantity"):
            box.release_fact("received_quantity", 13)
        for bad in (("", 1), ("x", "12"), ("x", True), ("x", 1.5)):
            with pytest.raises(ToolDenied):
                box.release_fact(*bad)
        return approve(box)

    result = _run(conn, environment=FakeEnvironment({"decide": decide}))
    # Refused releases are refusals of the step, like any refused call.
    assert result.outcomes["decide"] == "refused"
    released = rows(
        conn, "SELECT case_id, value FROM core.money_source WHERE name = 'received_quantity'"
    )
    assert released == [{"case_id": "CASE-01", "value": 12}]


def test_a_clean_release_keeps_the_step(conn: Conn) -> None:
    def decide(box: Any) -> str:
        box.release_fact("received_quantity", 12)
        return approve(box)

    result = _run(conn, environment=FakeEnvironment({"decide": decide}))
    assert result.outcomes["decide"] == "approved", result.refusals


# --- Task 8: the environment reads its case ------------------------------------------------------


def test_the_environment_reads_its_case(conn: Conn) -> None:
    """A person or an outside party sees the case's rows (``read_records``), not other
    cases', and a read records no event. A digital employee's toolbox has no ``read``."""
    seen: dict[str, Any] = {}

    def decide(box: Any) -> str:
        seen["docs"] = box.read("document", {"doc_id": "PO-01"})
        seen["approvals"] = box.read("approval")
        seen["events"] = len(box.read("event"))
        return approve(box)

    result = _run(conn, environment=FakeEnvironment({"decide": decide}))
    assert result.outcomes["decide"] == "approved", result.refusals
    assert [d["doc_id"] for d in seen["docs"]] == ["PO-01"]
    assert [(a["approval_id"], a["status"]) for a in seen["approvals"]] == [
        ("APR-01", "Pending approval")
    ]
    # draft and ask wrote one event each; the reads none.
    assert seen["events"] == 2
    assert not hasattr(StepToolbox, "read")


def test_a_refused_read_refuses_the_step(conn: Conn) -> None:
    def decide(box: Any) -> str:
        box.read("missing")
        return approve(box)

    result = _run(conn, environment=FakeEnvironment({"decide": decide}))
    assert result.outcomes["decide"] == "refused"
    assert "missing" in result.refusals[0]


# --- pay is bound to its step (final review I1) ---------------------------------------------

CACC = Role("CACC", "human", frozenset(), False, frozenset({"payment_request"}))


def _pay_pack() -> CompanyPack:
    p = pack()
    rules = {
        **p.policy.approval_rules,
        "payment_request": ApprovalRule("payment_request", True, (Tier(None, "CACC"),)),
    }
    return replace(p, roles=(*p.roles, CACC), policy=replace(p.policy, approval_rules=rules))


def _pay_template(**pay_params: Any) -> ProcessTemplate:
    """The order is approved by HEAD-PUR; then the DE drafts a payment request on it (doc
    ``payment_request``), asks for its approval (``appr_payment``), CACC approves, and one
    ``pay`` step pays the request."""
    steps = (
        TemplateStep(
            "draft_dn",
            "create_document",
            "de",
            {"doc": "payment_request", "doc_type": "payment_request"},
            guidance="Create the payment request.",
            next="ask_dn",
        ),
        TemplateStep(
            "ask_dn",
            "request_approval",
            "de",
            {"id": "appr_payment", "doc": "payment_request", "approval_type": "payment_request"},
            guidance="Submit the payment for approval.",
            next="decide_dn",
        ),
        TemplateStep(
            "decide_dn",
            "decide_approval",
            "chief_accountant",
            {"approval": "appr_payment", "decision": "payment_decision"},
            next="pay",
            on={"pending": "hold"},
        ),
        TemplateStep(
            "pay",
            "pay",
            "de",
            {
                "id": "payment",
                "request": "payment_request",
                "approval": "appr_payment",
                **pay_params,
            },
            guidance="Pay the money.",
            next="end",
        ),
    )
    tpl = template(
        *steps, de=de_scope(draft=frozenset({"document", "document_line", "payment"})),
        decide={"next": "draft_dn"},
    )
    chief_accountant = TemplateRole(
        "chief_accountant", "human", Duties(decides=frozenset({"payment_request"})), None
    )
    return replace(tpl, roles=(*tpl.roles, chief_accountant))


def _draft_request(box: StepToolbox) -> str:
    box.call(
        "create_document",
        doc_type="payment_request",
        doc_id="REQ-01",
        partner_id="SUP-01",
        source_doc_id="PO-01",
        lines=[{"item_id": "ITEM-01", "quantity": 10, "unit_price": 50000}],
    )
    return "done"


def _ask_request(box: StepToolbox) -> str:
    box.call(
        "request_approval", approval_id="APR-02", doc_id="REQ-01", approval_type="payment_request"
    )
    return "done"


def _approve_request(box: StepToolbox) -> str:
    box.call("decide_approval", approval_id="APR-02", decision=APPROVED)
    return "approved"


def _run_pay(conn: Conn, pay: Any, tpl: ProcessTemplate | None = None) -> RunResult:
    executor = FakeExecutor(
        de_script(draft_dn=_draft_request, ask_dn=_ask_request, pay=pay)
    )
    return run_case(
        conn,
        template=tpl or _pay_template(),
        pack=_pay_pack(),
        instance=instance(),
        executor=executor,
        environment=FakeEnvironment({"decide": approve, "decide_dn": _approve_request}),
        governance_version=GOVERNANCE_VERSION,
        issuer=issuer(),
    )


def _payments(conn: Conn) -> list[str]:
    return [r["doc_id"] for r in rows(conn, "SELECT doc_id FROM core.payment ORDER BY payment_id")]


def test_a_pay_step_pays_its_request_once(conn: Conn) -> None:
    def honest(box: StepToolbox) -> str:
        box.call("pay", payment_id="PMT-01", doc_id="REQ-01", approval_id="APR-02")
        return "done"

    result = _run_pay(conn, honest)
    assert result.refusals == [] and result.stop["type"] == "end"
    assert _payments(conn) == ["REQ-01"]


def test_a_pay_step_never_pays_twice(conn: Conn) -> None:
    """The probe: the request, then its source order on the order's own approval."""

    def double(box: StepToolbox) -> str:
        box.call("pay", payment_id="PMT-01", doc_id="REQ-01", approval_id="APR-02")
        box.call("pay", payment_id="PMT-02", doc_id="PO-01", approval_id="APR-01")
        return "done"

    result = _run_pay(conn, double)
    assert result.outcomes["pay"] == "refused"
    assert "pay twice in step pay" in result.refusals[0]
    assert _payments(conn) == ["REQ-01"]  # the first payment stands, the second never ran


def test_a_pay_step_pays_only_its_declared_request_and_approval(conn: Conn) -> None:
    """Paying the order on the order's approval skips the payment request and CACC."""

    def order(box: StepToolbox) -> str:
        box.call("pay", payment_id="PMT-02", doc_id="PO-01", approval_id="APR-01")
        return "done"

    result = _run_pay(conn, order)
    assert result.outcomes["pay"] == "refused"
    assert "doc_id 'PO-01' of doc_type 'purchase_order'" in result.refusals[0]
    assert _payments(conn) == []


def test_a_pay_step_takes_only_its_declared_approval(conn: Conn) -> None:
    """The request named on another approval type than the step's is refused."""
    tpl = _pay_template()
    tpl = replace(
        tpl,
        steps={
            **tpl.steps,
            "pay": replace(
                tpl.steps["pay"], params={**tpl.steps["pay"].params, "request": ["payment_request"]}
            ),
        },
    )

    def wrong_approval(box: StepToolbox) -> str:
        box.call("pay", payment_id="PMT-01", doc_id="REQ-01", approval_id="APR-01")
        return "done"

    result = _run_pay(conn, wrong_approval, tpl)
    assert result.outcomes["pay"] == "refused"
    assert "approval_id 'APR-01' of approval_type 'purchase_order'" in result.refusals[0]
    assert _payments(conn) == []


def test_a_pay_step_that_declares_an_invoice_needs_one(conn: Conn) -> None:
    def no_invoice(box: StepToolbox) -> str:
        box.call("pay", payment_id="PMT-01", doc_id="REQ-01", approval_id="APR-02")
        return "done"

    result = _run_pay(conn, no_invoice, _pay_template(invoice="purchase_invoice"))
    assert result.outcomes["pay"] == "refused"
    assert "pay without an invoice in step pay" in result.refusals[0]
    assert _payments(conn) == []


# --- names and refusals (final review M2, M3) ------------------------------------------------


@pytest.mark.parametrize("name", [None, 3, ["create_document"], {"x": 1}])
def test_a_tool_name_that_is_not_a_text_is_refused(conn: Conn, name: Any) -> None:
    def odd(box: StepToolbox) -> str:
        box.call(name)
        return "done"

    result = _run(conn, executor=FakeExecutor(de_script(draft=odd)))
    assert result.outcomes["draft"] == "refused"
    assert "unknown tool" in result.refusals[0]


@pytest.mark.parametrize("outcome", [None, 3, ["done"], {"done": 1}])
def test_an_outcome_that_is_not_a_text_is_refused(conn: Conn, outcome: Any) -> None:
    result = _run(conn, executor=FakeExecutor(de_script(review=lambda box: outcome)))
    assert result.outcomes["review"] == "refused"
    assert "unknown outcome" in result.refusals[0]


def test_refusals_are_read_only(conn: Conn) -> None:
    def tamper(box: StepToolbox) -> str:
        with contextlib.suppress(ToolDenied):
            box.call(
                "request_approval",
                approval_id="APR-01",
                doc_id="PO-01",
                approval_type="purchase_order",
            )
        with pytest.raises(AttributeError):
            box.refusals.clear()  # type: ignore[attr-defined]
        with pytest.raises(AttributeError):
            box.refusals = []  # type: ignore[misc]
        return draft_order(box)

    result = _run(conn, executor=FakeExecutor(de_script(draft=tamper)))
    assert result.outcomes["draft"] == "refused"
    assert "request_approval" in result.refusals[0]


# --- update_status and event kinds bound to the step (final review M4, M5) -------------------


def _status_step(**params: Any) -> TemplateStep:
    base = {"table": "document", "key": "order", "status": "Cancelled"}
    return TemplateStep(
        "ask", "update_status", "de", {**base, **params}, guidance="Cancel the order.",
        next="decide",
        on={"refused": "end"},
    )


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (
            dict(table="case_file", key={"case_id": "CASE-01"}, status="Cancelled"),
            "table 'case_file'",
        ),
        (dict(table="document", key={"doc_id": "PO-01"}, status="Draft"), "to 'Draft'"),
    ],
)
def test_update_status_is_bound_to_the_steps_declaration(
    conn: Conn, call: dict[str, Any], expected: str
) -> None:
    def change(box: StepToolbox) -> str:
        box.call("update_status", **call)
        return "done"

    result = _run(
        conn, tpl=template(_status_step()), executor=FakeExecutor(de_script(ask=change))
    )
    assert result.outcomes["ask"] == "refused"
    assert expected in result.refusals[0]


def test_update_status_changes_only_the_steps_declared_document(conn: Conn) -> None:
    """The step's key names the receipt (``slip``, of doc_type goods_receipt); cancelling the
    order (purchase_order) in it is refused."""
    receipt = TemplateStep(
        "paper", "create_document", "de", {"doc": "slip", "doc_type": "goods_receipt"},
        guidance="Create the form.", optional=True, next="review",
    )

    def cancel_order(box: StepToolbox) -> str:
        box.call("update_status", table="document", key={"doc_id": "PO-01"}, status="Cancelled")
        return "done"

    tpl = template(_status_step(key="slip"), receipt, draft={"next": "paper"})
    result = _run(conn, tpl=tpl, executor=FakeExecutor(de_script(ask=cancel_order)))
    assert result.outcomes["ask"] == "refused"
    assert "a 'purchase_order' document in step ask" in result.refusals[0]
    assert rows(conn, "SELECT status FROM core.document") == [{"status": "Draft"}]


def test_update_status_of_the_declared_document_goes_through(conn: Conn) -> None:
    def cancel_order(box: StepToolbox) -> str:
        box.call("update_status", table="document", key={"doc_id": "PO-01"}, status="Cancelled")
        return "done"

    result = _run(
        conn, tpl=template(_status_step()), executor=FakeExecutor(de_script(ask=cancel_order))
    )
    assert result.outcomes["ask"] == "done"
    assert rows(conn, "SELECT status FROM core.document") == [{"status": "Cancelled"}]


def test_create_document_without_a_kind_records_the_steps_declared_event_kind(
    conn: Conn,
) -> None:
    """Layer 3 (0016): the actor left event_kind out (the schema's default is the draft) at
    a step that records 'RECORDED'; the step declares the kind, so the call records it."""
    tpl = template(draft={"params": {"doc": "order", "doc_type": "purchase_order",
                                     "event_kind": "RECEIVED"}})
    result = _run(conn, tpl=tpl)
    assert result.outcomes["draft"] == "done", result.refusals
    kinds = rows(conn, "SELECT kind FROM core.event WHERE ref = 'PO-01'")
    assert {"kind": "RECEIVED"} in kinds and {"kind": "DRAFTED"} not in kinds


def test_create_document_with_another_kind_than_the_step_declares_is_refused(
    conn: Conn,
) -> None:
    def draft(box: StepToolbox) -> str:
        box.call("create_document", doc_type="purchase_order", doc_id="PO-01",
                 partner_id="SUP-01", event_kind="DRAFTED",
                 lines=[{"item_id": "ITEM-01", "quantity": 10, "unit_price": 50000}])
        return "done"

    tpl = template(draft={"params": {"doc": "order", "doc_type": "purchase_order",
                                     "event_kind": "RECEIVED"}})
    result = _run(conn, tpl=tpl, executor=FakeExecutor(de_script(draft=draft)))
    assert result.outcomes["draft"] == "refused"
    assert "event_kind 'DRAFTED' in step draft, which records 'RECEIVED'" in result.refusals[0]
    assert rows(conn, "SELECT * FROM core.document") == []
