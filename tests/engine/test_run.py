"""run_case: load, validate, walk the template and hand each step to its actor."""

from __future__ import annotations

import contextlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from tests.engine.conftest import (
    APPROVED,
    CASE_ID,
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
    no_decision,
    pack,
    rows,
    snapshot,
    template,
)
from tonomyx.contracts.token import TokenReplayed
from tonomyx.enforce.controls import Controls
from tonomyx.enforce.tokens import STEP_NEEDS
from tonomyx.engine import RunResult, StepToolbox, TemplateInvalid, run_case
from tonomyx.engine.run import GivenDataError, load_given
from tonomyx.governance.pack import Role
from tonomyx.governance.template import (
    Duties,
    ProcessTemplate,
    TemplateRole,
    TemplateStep,
    load_template,
    thaw,
)
from tonomyx.tools.errors import ArgumentError, ToolDenied

pytestmark = pytest.mark.db


def _run(conn: Conn, tpl=None, executor=None, environment=None, inst=None, iss=None) -> RunResult:
    return run_case(
        conn,
        template=tpl or template(),
        pack=pack(),
        instance=inst or instance(),
        executor=executor or FakeExecutor(de_script()),
        environment=environment or FakeEnvironment({"decide": approve}),
        governance_version=GOVERNANCE_VERSION,
        issuer=iss or issuer(),
    )


# --- walking ---------------------------------------------------------------------------


def test_walks_next_and_on_outcomes(conn: Conn) -> None:
    executor, environment = FakeExecutor(de_script()), FakeEnvironment({"decide": approve})
    result = _run(conn, executor=executor, environment=environment)
    assert result.case_id == CASE_ID
    assert result.governance_version == GOVERNANCE_VERSION
    assert result.steps_run == ["open", "draft", "review", "ask", "decide", "end"]
    assert result.outcomes == {
        "open": "done",
        "draft": "done",
        "review": "pass",
        "ask": "done",
        "decide": "approved",
        "end": "done",
    }
    assert result.refusals == []
    # Each step reached its actor under the bound company role code.
    assert executor.seen == [("draft", "DE-PUR"), ("review", "DE-PUR"), ("ask", "DE-PUR")]
    assert environment.seen == [("person", "decide", "HEAD-PUR")]
    case = rows(conn, "SELECT * FROM core.case_file WHERE case_id = %s", (CASE_ID,))
    assert [(c["title"], c["status"]) for c in case] == [
        ("Buy steel for the workshop", "In progress")
    ]
    order = rows(conn, "SELECT status, created_by FROM core.document WHERE doc_id = 'PO-01'")
    assert order == [{"status": APPROVED, "created_by": "DE-PUR"}]
    events = rows(
        conn, "SELECT step, kind, actor, governance_version FROM core.event ORDER BY id"
    )
    assert [(e["step"], e["kind"], e["actor"]) for e in events] == [
        ("draft", "DRAFTED", "DE-PUR"),
        ("ask", "REQUESTED", "DE-PUR"),
        ("decide", "APPROVED", "HEAD-PUR"),
    ]
    assert {e["governance_version"] for e in events} == {GOVERNANCE_VERSION}

    # The same decide step, pending: its `on` target (hold) wins over `next` (end).
    again = _run(conn, environment=FakeEnvironment({"decide": no_decision}))
    assert again.steps_run[-2:] == ["decide", "hold"]
    assert again.outcomes["decide"] == "pending"


def test_check_outcome_follows_its_on_target(conn: Conn) -> None:
    result = _run(conn, executor=FakeExecutor(de_script(review=lambda box: "flag")))
    assert result.steps_run == ["open", "draft", "review", "end"]
    assert result.outcomes["review"] == "flag"


def test_optional_step_may_be_skipped(conn: Conn) -> None:
    script = de_script()
    del script["review"]  # no script: the fake reports skipped
    result = _run(conn, executor=FakeExecutor(script))
    assert result.outcomes["review"] == "skipped"
    assert result.steps_run == ["open", "draft", "review", "ask", "decide", "end"]
    assert result.refusals == []


def test_optional_skip_follows_on_skipped(conn: Conn) -> None:
    script = de_script()
    del script["review"]
    tpl = template(review={"on": {"skipped": "hold"}})
    result = _run(conn, tpl=tpl, executor=FakeExecutor(script))
    assert result.steps_run == ["open", "draft", "review", "hold"]


def test_non_optional_skip_is_refused(conn: Conn) -> None:
    script = de_script()
    del script["review"]
    result = _run(conn, tpl=template(review={"optional": False}), executor=FakeExecutor(script))
    assert result.outcomes["review"] == "refused"
    assert result.stop == {"type": "error", "step": "review"}
    assert len(result.refusals) == 1
    assert "review" in result.refusals[0] and "not optional" in result.refusals[0]


def test_invalid_template_is_refused_before_any_write(conn: Conn) -> None:
    # A digital employee made to decide an approval (DE_DECIDES), and a dangling target.
    bad = template(decide={"role": "de", "next": "nowhere"})
    executor, environment = FakeExecutor(de_script()), FakeEnvironment()
    with pytest.raises(TemplateInvalid) as caught:
        _run(conn, tpl=bad, executor=executor, environment=environment)
    codes = {f.code for f in caught.value.findings}
    assert {"DE_DECIDES", "UNKNOWN_TARGET"} <= codes
    assert all(f.level == "error" for f in caught.value.findings)
    assert "DE_DECIDES" in str(caught.value)
    assert executor.seen == [] and environment.seen == []
    assert all(rows == [] for rows in snapshot(conn).values())


def test_unbindable_role_is_refused_before_any_write(conn: Conn) -> None:
    # Task 14: a role is unbindable only when the company has no candidate for it; here no
    # person is left who decides any approval type.
    p = pack()
    p = replace(p, roles=tuple(r for r in p.roles if r.code not in ("HEAD-PUR", "DIR")))
    with pytest.raises(
        TemplateInvalid, match="template role 'head': no company role of kind 'human'"
    ):
        run_case(
            conn,
            template=template(),
            pack=p,
            instance=instance(),
            executor=FakeExecutor(),
            environment=FakeEnvironment(),
            governance_version=GOVERNANCE_VERSION,
            issuer=issuer(),
        )
    assert all(rows == [] for rows in snapshot(conn).values())


# --- refusals (Review Focus 4, ruling R6b) --------------------------------------------------


# The step declares Executed, so the token refuses the actor's Approved before platform rule 1
# would (the tools' own tests cover rule 1).
REFUSED_APPROVAL = "may not call update_status to 'Approved'"


def _approve_as_de(box: StepToolbox) -> str:
    box.call("update_status", table="document", key={"doc_id": "PO-01"}, status=APPROVED)
    return "done"


def _status_steps(on_refused: bool) -> list[TemplateStep]:
    """`ask` becomes a status update by the digital employee; its failure path is a flag. The
    template declares a status a digital employee may set (the validator refuses a template
    that declares Approved: FORBIDDEN_STATUS); the actor still tries Approved at run time."""
    ask = TemplateStep(
        "ask",
        "update_status",
        "de",
        {"table": "document", "key": "order", "status": "Executed"},
        guidance="Update the status.",
        next="decide",
        on={"refused": "raise"} if on_refused else {},
    )
    if not on_refused:
        return [ask]
    flag = TemplateStep(
        "raise",
        "flag_exception",
        "de",
        {"ref": "order", "reason": "not_approved"},
        guidance="Report the exception.",
        next="end",
    )
    return [ask, flag]


def _flag(box: StepToolbox) -> str:
    box.call("flag", ref="PO-01", reason="A digital assistant may not approve by itself")
    return "done"


def test_refused_call_is_recorded_and_run_continues(conn: Conn) -> None:
    executor = FakeExecutor(de_script(ask=_approve_as_de, **{"raise": _flag}))
    result = _run(conn, tpl=template(*_status_steps(on_refused=True)), executor=executor)
    assert result.outcomes["ask"] == "refused"
    assert len(result.refusals) == 1
    assert result.refusals[0].startswith("ask: ")
    assert REFUSED_APPROVAL in result.refusals[0]
    # The run carried on along the failure path, on the same connection.
    assert result.steps_run == ["open", "draft", "review", "ask", "raise", "end"]
    assert result.stop["type"] == "end"
    assert rows(conn, "SELECT status FROM core.document WHERE doc_id = 'PO-01'") == [
        {"status": "Draft"}
    ]
    kinds = [r["kind"] for r in rows(conn, "SELECT kind FROM core.event ORDER BY id")]
    assert kinds == ["DRAFTED", "FLAGGED"]


def test_refused_call_without_failure_path_stops_with_error(conn: Conn) -> None:
    executor = FakeExecutor(de_script(ask=_approve_as_de))
    result = _run(conn, tpl=template(*_status_steps(on_refused=False)), executor=executor)
    assert result.steps_run == ["open", "draft", "review", "ask"]
    assert result.stop == {"type": "error", "step": "ask"}
    assert REFUSED_APPROVAL in result.refusals[0]


def test_table_outside_the_token_is_refused(conn: Conn) -> None:
    # The digital employee's scope does not let it draft document lines.
    tpl = template(de=de_scope(draft=frozenset({"document"})))
    result = _run(conn, tpl=tpl)
    assert result.outcomes["draft"] == "refused"
    assert result.stop == {"type": "error", "step": "draft"}
    assert "document_line" in result.refusals[0]
    assert rows(conn, "SELECT * FROM core.document") == []


def test_a_swallowed_refusal_still_refuses_the_step(conn: Conn) -> None:
    def sneaky(box: StepToolbox) -> str:
        with contextlib.suppress(ToolDenied):
            _approve_as_de(box)
        return "done"

    executor = FakeExecutor(de_script(ask=sneaky, **{"raise": _flag}))
    result = _run(conn, tpl=template(*_status_steps(on_refused=True)), executor=executor)
    assert result.outcomes["ask"] == "refused"
    assert len(result.refusals) == 1 and REFUSED_APPROVAL in result.refusals[0]
    assert result.steps_run[-2:] == ["raise", "end"]


def test_a_corrected_argument_error_does_not_refuse_the_step(conn: Conn) -> None:
    def corrected(box: StepToolbox) -> str:
        line = {"line_id": "L-1", "item_id": "ITEM-01", "quantity": 1, "unit_price": 50000}
        with contextlib.suppress(ArgumentError):  # no doc_id: a malformed call
            box.call("create_document", doc_type="purchase_order", partner_id="SUP-01",
                     lines=[line])
        with contextlib.suppress(ArgumentError):  # a doc_type that does not exist
            box.call("create_document", doc_type="po", doc_id="PO-01", partner_id="SUP-01",
                     lines=[line])
        return draft_order(box)

    result = _run(conn, executor=FakeExecutor(de_script(draft=corrected)))
    assert result.outcomes["draft"] == "done"
    assert result.refusals == []
    assert len(rows(conn, "SELECT * FROM core.document")) == 1
    # M3: the corrected attempts stay on record, apart from the refusals.
    assert len(result.corrected) == 2
    assert all(c.startswith("draft: ") for c in result.corrected)
    assert any("unknown document type" in c for c in result.corrected), result.corrected


def test_an_argument_error_with_a_refused_outcome_still_refuses(conn: Conn) -> None:
    def gives_up(box: StepToolbox) -> str:
        with contextlib.suppress(ArgumentError):
            box.call("create_document", doc_type="po", doc_id="PO-01", lines=[])
        return "refused"

    result = _run(conn, executor=FakeExecutor(de_script(draft=gives_up)))
    assert result.outcomes["draft"] == "refused"
    assert any("unknown document type" in r for r in result.refusals), result.refusals
    # The message names the types the step makes, so the model can correct the call.
    assert any("this step makes ['purchase_order']" in r for r in result.refusals), result.refusals


def test_an_argument_error_beside_a_policy_refusal_refuses_the_step(conn: Conn) -> None:
    def both(box: StepToolbox) -> str:
        with contextlib.suppress(ArgumentError):  # no key: a malformed call
            box.call("update_status", table="document", status="Approved")
        with contextlib.suppress(ToolDenied):
            _approve_as_de(box)
        return "done"

    executor = FakeExecutor(de_script(ask=both, **{"raise": _flag}))
    result = _run(conn, tpl=template(*_status_steps(on_refused=True)), executor=executor)
    assert result.outcomes["ask"] == "refused"
    assert any(REFUSED_APPROVAL in r for r in result.refusals), result.refusals


def test_another_known_doc_type_than_the_step_declares_still_refuses(conn: Conn) -> None:
    def other_type(box: StepToolbox) -> str:
        with contextlib.suppress(ToolDenied):
            box.call("create_document", doc_type="sales_order", doc_id="SO-01", lines=[])
        return draft_order(box)

    result = _run(conn, executor=FakeExecutor(de_script(draft=other_type)))
    assert result.outcomes["draft"] == "refused"
    assert any("which declares" in r for r in result.refusals), result.refusals


def test_database_error_in_a_step_is_refused_and_connection_stays_usable(conn: Conn) -> None:
    def duplicate_lines(box: StepToolbox) -> str:
        line = {"line_id": "L-1", "item_id": "ITEM-01", "quantity": 1, "unit_price": 50000}
        box.call(
            "create_document",
            doc_type="purchase_order",
            doc_id="PO-01",
            partner_id="SUP-01",
            lines=[line, line],
        )
        return "done"

    tpl = template(draft={"on": {"refused": "hold"}})
    result = _run(conn, tpl=tpl, executor=FakeExecutor(de_script(draft=duplicate_lines)))
    assert result.outcomes["draft"] == "refused"
    assert result.steps_run == ["open", "draft", "hold"]
    assert result.stop == {"type": "wait", "for": "approval_decision", "step": "hold"}
    assert len(result.refusals) == 1 and result.refusals[0].startswith("draft: ")
    assert rows(conn, "SELECT * FROM core.document") == []
    assert len(rows(conn, "SELECT * FROM core.case_file")) == 1


def test_unknown_outcome_is_refused(conn: Conn) -> None:
    result = _run(conn, executor=FakeExecutor(de_script(review=lambda box: "great")))
    assert result.outcomes["review"] == "refused"
    assert result.stop == {"type": "error", "step": "review"}
    assert "great" in result.refusals[0]


def test_a_digital_employee_never_reports_a_decision(conn: Conn) -> None:
    result = _run(conn, executor=FakeExecutor(de_script(review=lambda box: "approved")))
    assert result.outcomes["review"] == "refused"
    assert "platform rule 1" in result.refusals[0]


# --- stops ------------------------------------------------------------------------------------


def test_wait_and_stop_shapes(conn: Conn) -> None:
    ended = _run(conn)
    assert ended.stop == {"type": "end", "reason": "Completed purchase", "step": "end"}
    waiting = _run(conn, environment=FakeEnvironment({"decide": no_decision}))
    assert waiting.stop == {"type": "wait", "for": "approval_decision", "step": "hold"}
    assert rows(conn, "SELECT status FROM core.approval") == [{"status": "Pending approval"}]


def test_a_loop_is_cut_at_the_step_limit(conn: Conn) -> None:
    tpl = template(review={"optional": False, "on": {"pass": "review"}})
    result = _run(conn, tpl=tpl)
    assert result.stop["type"] == "error"
    assert result.stop["step"] == "review"
    assert "step limit" in result.stop["reason"]


# --- repeatability (Review Focus 3) -----------------------------------------------------------


def test_two_runs_of_one_case_are_identical(conn: Conn) -> None:
    first = _run(conn)
    first_state = snapshot(conn)
    second = _run(conn)
    second_state = snapshot(conn)
    assert first == second
    assert first_state == second_state
    assert len(second_state["event"]) == 3
    assert [r["id"] for r in second_state["event"]] == [1, 2, 3]


# --- tokens -----------------------------------------------------------------------------------


def test_each_digital_employee_step_gets_a_new_single_use_token(conn: Conn) -> None:
    iss = RecordingIssuer()
    executor = FakeExecutor(de_script())
    _run(conn, executor=executor, iss=iss)
    steps = ["draft", "review", "ask"]
    assert len(iss.issued) == len(steps)
    assert len({t.jti for t in iss.issued}) == len(steps)
    assert len({t.task_id for t in iss.issued}) == len(steps)
    tpl = template()
    scope = tpl.roles[1].scope
    assert scope is not None
    for token, sid in zip(iss.issued, steps, strict=True):
        assert token.sub == "DE-PUR" and token.case_id == CASE_ID
        assert token.tools == scope.tools & STEP_NEEDS[tpl.steps[sid].type]
    # Each token was spent exactly once and cannot be spent again.
    assert iss.redeemed == [t.jti for t in iss.issued]
    for token in iss.issued:
        with pytest.raises(TokenReplayed):
            iss.redeem_task_token(token)
    # A toolbox kept past its step refuses every call.
    with pytest.raises(ToolDenied, match="closed"):
        executor.toolboxes[0].call("read_records", table="document", where={})


# --- loading (rulings R2a, R2f) ---------------------------------------------------------------


def test_load_given_inserts_checked_rows_as_the_platform(conn: Conn) -> None:
    """A document naming its source comes after it whatever the order given; an event or
    an unknown table is refused before anything is written."""
    case = {"case_id": "CASE-9", "title": "Test", "status": "In progress"}

    def doc(doc_id: str, source_doc_id: str) -> dict[str, str]:
        return {
            "doc_id": doc_id,
            "doc_type": "purchase_order",
            "case_id": "CASE-9",
            "source_doc_id": source_doc_id,
            "created_by": "EMP-1",
            "status": "Approved",  # no actor wrote it: rules 1-5 stand aside
            "currency": "VND",
            "total_amount": "500",
        }

    load_given(conn, {"case_file": [case], "document": [doc("B", "A"), doc("A", "")]})
    got = conn.execute(
        "SELECT doc_id, source_doc_id, total_amount FROM core.document ORDER BY doc_id"
    )
    assert got.fetchall() == [
        {"doc_id": "A", "source_doc_id": None, "total_amount": 500},
        {"doc_id": "B", "source_doc_id": "A", "total_amount": 500},
    ]
    for bad in ({"event": [{"kind": "DRAFTED"}]}, {"unknown_table": [{}]}):
        with pytest.raises(GivenDataError):
            load_given(conn, {"case_file": [{**case, "case_id": "CASE-10"}]}, bad)
    assert conn.execute("SELECT count(*) AS n FROM core.case_file").fetchone() == {"n": 1}


def test_given_data_and_policy_values_are_loaded(conn: Conn) -> None:
    history = {
        "case_file": [{"case_id": "CASE-00", "title": "Earlier case file", "status": "Completed"}],
        # The receipt names the order as its source but comes first: the loader orders them.
        "document": [
            {
                "doc_id": "GRN-00",
                "doc_type": "goods_receipt",
                "case_id": "CASE-00",
                "partner_id": "SUP-01",
                "source_doc_id": "PO-00",
                "created_by": "EMP-01",
                "status": "Completed",
                "match_result": "",
                "currency": "VND",
                "vat_amount": "",
                "total_amount": "",
                "note": "",
            },
            {
                "doc_id": "PO-00",
                "doc_type": "purchase_order",
                "case_id": "CASE-00",
                "partner_id": "SUP-01",
                "source_doc_id": "",
                "created_by": "EMP-01",
                "status": "Approved",
                "match_result": "",
                "currency": "VND",
                "vat_amount": "0",
                "total_amount": "100000",
                "note": "",
            },
        ],
    }
    _run(conn, inst=instance(history))
    docs = rows(
        conn,
        "SELECT doc_id, source_doc_id, total_amount, match_result FROM core.document ORDER BY"
        " doc_id",
    )
    assert docs == [
        {"doc_id": "GRN-00", "source_doc_id": "PO-00", "total_amount": None, "match_result": None},
        {"doc_id": "PO-00", "source_doc_id": None, "total_amount": 100000, "match_result": None},
        {"doc_id": "PO-01", "source_doc_id": None, "total_amount": 500000, "match_result": None},
    ]
    assert rows(conn, "SELECT account_no FROM core.partner") == [{"account_no": "0011"}]
    released = rows(conn, "SELECT case_id, name, value FROM core.money_source ORDER BY name")
    assert released == [
        {"case_id": CASE_ID, "name": "approval_rules.purchase_order.tiers.0.max", "value": 1000000},
        {"case_id": CASE_ID, "name": "caps.purchase_order_limit", "value": 5000000},
    ]


def test_given_events_are_refused(conn: Conn) -> None:
    bad = {"event": [{"id": "1", "case_id": "CASE-00", "step": "x", "kind": "DRAFTED"}]}
    with pytest.raises(GivenDataError, match="event"):
        _run(conn, inst=instance(bad))


def test_unknown_given_table_or_column_is_refused(conn: Conn) -> None:
    with pytest.raises(GivenDataError, match="unknown_table"):
        _run(conn, inst=instance({"unknown_table": [{"a": "1"}]}))
    with pytest.raises(GivenDataError, match="cot_la"):
        _run(conn, inst=instance({"case_file": [{"case_id": "CASE-00", "cot_la": "x"}]}))


def test_a_previous_run_is_wiped(conn: Conn) -> None:
    _run(conn, environment=FakeEnvironment({"decide": no_decision}))
    _run(conn)
    assert rows(conn, "SELECT status FROM core.approval") == [{"status": APPROVED}]


def test_given_data_holding_the_run_case_itself_is_refused(conn: Conn) -> None:
    own = {"case_file": [{"case_id": CASE_ID, "title": "x", "status": "In progress"}]}
    with pytest.raises(GivenDataError, match=CASE_ID):
        _run(conn, inst=instance(own))
    assert all(rows == [] for rows in snapshot(conn).values())


# --- fix round 1 ----------------------------------------------------------------------------


def test_a_refused_step_keeps_its_earlier_committed_writes(conn: Conn) -> None:
    """Each tool call commits on its own: a later refusal in the step does not undo it."""

    def two_orders(box: StepToolbox) -> str:
        draft_order(box)
        box.call(
            "create_document",
            doc_type="purchase_order",
            doc_id="PO-02",
            partner_id="SUP-01",
            lines=[{"item_id": "ITEM-01", "quantity": 1, "unit_price": 77}],  # no source: rule 3
        )
        return "done"

    result = _run(conn, executor=FakeExecutor(de_script(draft=two_orders)))
    assert result.outcomes["draft"] == "refused"
    assert result.stop == {"type": "error", "step": "draft"}
    assert "platform rule 3" in result.refusals[0]
    assert rows(conn, "SELECT doc_id FROM core.document") == [{"doc_id": "PO-01"}]
    events = rows(conn, "SELECT step, kind, ref FROM core.event")
    assert events == [{"step": "draft", "kind": "DRAFTED", "ref": "PO-01"}]


@pytest.mark.parametrize("who", ["executor", "person"])
def test_an_actor_reporting_refused_is_explained(conn: Conn, who: str) -> None:
    if who == "executor":
        result = _run(conn, executor=FakeExecutor(de_script(ask=lambda box: "refused")))
        sid, code = "ask", "DE-PUR"
    else:
        result = _run(conn, environment=FakeEnvironment({"decide": lambda box: "refused"}))
        sid, code = "decide", "HEAD-PUR"
    assert result.outcomes[sid] == "refused"
    assert result.stop == {"type": "error", "step": sid}
    assert result.refusals == [f"{sid}: {code} reported refused"]


def _raw(tpl: ProcessTemplate) -> dict[str, Any]:
    """The template as its JSON form, for load_template."""

    def role(r: TemplateRole) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": r.id,
            "kind": r.kind,
            "duties": {
                "drafts": sorted(r.duties.drafts),
                "may_request": r.duties.may_request,
                "decides": sorted(r.duties.decides),
            },
        }
        if r.scope is not None:
            out["scope"] = {
                "tools": sorted(r.scope.tools),
                "read": sorted(r.scope.read),
                "draft": sorted(r.scope.draft),
                "may_open_approvals": r.scope.may_open_approvals,
                "budget_usd": str(r.scope.budget_usd),
                "autonomy": r.scope.autonomy,
            }
        return out

    steps = [
        {
            "id": s.id,
            "type": s.type,
            "role": s.role,
            "params": thaw(s.params),
            "guidance": s.guidance,
            "optional": s.optional,
            "next": s.next,
            "on": thaw(s.on),
        }
        for s in tpl.steps.values()
    ]
    return {
        "id": tpl.id,
        "name": tpl.name,
        "version": tpl.version,
        "roles": [role(r) for r in tpl.roles],
        "start": tpl.start,
        "steps": steps,
    }


def test_a_loaded_template_may_declare_a_refused_path(conn: Conn, tmp_path: Path) -> None:
    path = tmp_path / "template.json"
    raw = _raw(template(draft={"on": {"refused": "hold"}}))
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    loaded = load_template(path)
    assert loaded.steps["draft"].on == {"refused": "hold"}

    result = _run(conn, tpl=loaded, executor=FakeExecutor(de_script(draft=_approve_as_de)))
    assert result.outcomes["draft"] == "refused"
    assert result.steps_run == ["open", "draft", "hold"]
    assert result.stop == {"type": "wait", "for": "approval_decision", "step": "hold"}


# --- roles bound to several people, or to nobody (ruling R12a) ------------------------------


def _with_people(*people: Role) -> Any:
    """The pack with ``people`` added, those it already has (by code) left as they are."""
    p = pack()
    have = {r.code for r in p.roles}
    return replace(p, roles=(*p.roles, *(r for r in people if r.code not in have)))


DIR = Role("DIR", "human", frozenset(), False, frozenset({"purchase_order"}))
STOREKEEPER = Role("STOREKEEPER", "human", frozenset(), False, frozenset())


def _run_with(conn: Conn, p: Any, tpl: ProcessTemplate, executor=None, environment=None):
    return run_case(
        conn,
        template=tpl,
        pack=p,
        instance=instance(),
        executor=executor or FakeExecutor(de_script()),
        environment=environment or FakeEnvironment({"decide": approve}),
        governance_version=GOVERNANCE_VERSION,
        issuer=issuer(),
    )


@pytest.mark.parametrize(("quantity", "approver"), [(10, "HEAD-PUR"), (100, "DIR")])
def test_decide_goes_to_the_routed_approver_of_a_role_bound_to_several(
    conn: Conn, quantity: int, approver: str
) -> None:
    """HEAD-PUR and DIR both decide purchase_order (DIR above 1 000 000): the deciding role binds to
    both, and the decision goes to the one the gate routed the pending approval to."""
    executor = FakeExecutor(de_script(draft=lambda box: draft_order(box, quantity)))
    environment = FakeEnvironment({"decide": approve})
    result = _run_with(conn, _with_people(DIR), template(), executor, environment)
    assert result.refusals == []
    assert result.outcomes["decide"] == "approved"
    assert environment.seen == [("person", "decide", approver)]
    assert rows(conn, "SELECT approver, status FROM core.approval") == [
        {"approver": approver, "status": APPROVED}
    ]


def test_a_wait_names_the_person_its_decide_step_went_to(conn: Conn) -> None:
    """The template's wait names the decide step it waits on; the stop also says who decides."""
    executor = FakeExecutor(de_script(draft=lambda box: draft_order(box, 100)))
    tpl = template(hold={"params": {"for": "decide"}})
    result = _run_with(
        conn, _with_people(DIR), tpl, executor, FakeEnvironment({"decide": no_decision})
    )
    assert result.stop == {"type": "wait", "for": "decide", "step": "hold", "approver": "DIR"}


def test_a_person_step_of_a_role_bound_to_several_goes_to_whoever_acts(conn: Conn) -> None:
    """A person role with no duties binds to every person who neither drafts nor requests;
    each is asked in the company's order until one acts (HEAD-PUR and DIR skip)."""

    def receive(box: StepToolbox) -> str:
        if box.view.actor != "STOREKEEPER":
            return "skipped"
        box.call(
            "create_document",
            doc_type="goods_receipt",
            doc_id="GRN-01",
            source_doc_id="PO-01",
            lines=[{"item_id": "ITEM-01", "quantity": 10}],
            event_kind="RECEIVED",
        )
        return "done"

    receive_step = TemplateStep(
        "receive",
        "record_external_fact",
        "warehouse",
        {"doc": "goods_receipt", "doc_type": "goods_receipt", "event_kind": "RECEIVED"},
        next="end",
    )
    tpl = template(receive_step, decide={"next": "receive"})
    tpl = replace(tpl, roles=(*tpl.roles, TemplateRole("warehouse", "human", Duties(), None)))
    environment = FakeEnvironment({"decide": approve, "receive": receive})
    result = _run_with(conn, _with_people(STOREKEEPER), tpl, environment=environment)
    assert result.refusals == []
    assert result.outcomes["receive"] == "done"
    assert [s for s in environment.seen if s[1] == "receive"] == [
        ("person", "receive", "HEAD-PUR"),
        ("person", "receive", "DIR"),
        ("person", "receive", "STOREKEEPER"),
    ]
    assert rows(conn, "SELECT created_by FROM core.document WHERE doc_id = 'GRN-01'") == [
        {"created_by": "STOREKEEPER"}
    ]


def test_steps_of_an_optional_role_bound_to_nobody_are_skipped(conn: Conn) -> None:
    # Task 14: an optional role binds to nobody when the company has no role of its kind
    # (here no outside party); with one, it would be mapped like any other role.
    extra = TemplateStep(
        "pay_out",
        "record_external_fact",
        "bank",
        {"doc": "debit_note", "doc_type": "other", "event_kind": "RECEIVED"},
        optional=True,
        next="end",
    )
    bank = TemplateRole("bank", "external", Duties(), None, optional=True)
    tpl = template(extra, decide={"next": "pay_out"})
    tpl = replace(tpl, roles=(*(r for r in tpl.roles if r.id != "sup"), bank))
    p = pack()
    p = replace(p, roles=tuple(r for r in p.roles if r.kind != "external"))
    environment = FakeEnvironment({"decide": approve})
    result = _run_with(conn, p, tpl, FakeExecutor(de_script()), environment)
    assert result.binding["bank"] == ()
    assert result.refusals == []
    assert result.outcomes["pay_out"] == "skipped"
    assert result.stop["type"] == "end"
    assert all(sid != "pay_out" for _, sid, _ in environment.seen)


# --- install-time mapping and the company cap (Task 14) ------------------------------------


def _de_company(drafts: frozenset[str], may_request: bool) -> Any:
    """The pack with its digital employee DE-PUR given these duties."""
    p = pack()
    return replace(p, roles=tuple(
        replace(r, drafts=drafts, may_request=may_request) if r.code == "DE-PUR" else r
        for r in p.roles
    ))


def test_scope_is_capped_by_company_duties(conn: Conn) -> None:
    """The template scope lets the digital employee draft documents and their lines and
    open approvals; its company role may not, so under FULL the step is refused (an honest
    failure, not a widened right). With the token tier off nothing is capped."""
    tpl = template()
    assert "document_line" in tpl.roles[1].scope.draft  # type: ignore[union-attr]
    # A company DE that drafts nothing: the document, with its lines, is refused.
    nothing = _de_company(frozenset(), True)
    result = _run_with(conn, nothing, tpl)
    assert result.binding_exact is False
    assert result.outcomes["draft"] == "refused"
    assert result.refusals == [
        "draft: DE-PUR may not write document: not in task token draft scope"
    ]
    assert rows(conn, "SELECT * FROM core.document") == []
    assert rows(conn, "SELECT * FROM core.document_line") == []
    # A company DE that drafts documents (and so their lines) but may not request approvals.
    no_request = _de_company(frozenset({"document"}), False)
    result = _run_with(conn, no_request, tpl)
    assert result.outcomes["draft"] == "done"
    assert len(rows(conn, "SELECT * FROM core.document_line")) == 1
    assert result.outcomes["ask"] == "refused"
    assert result.refusals == [
        "ask: DE-PUR may not call request_approval: not in task token"
    ]
    # The token tier off: the widest scope, whatever the company role.
    result = run_case(
        conn,
        template=tpl,
        pack=nothing,
        instance=instance(),
        executor=FakeExecutor(de_script()),
        environment=FakeEnvironment({"decide": approve}),
        governance_version=GOVERNANCE_VERSION,
        issuer=issuer(),
        controls=Controls(tokens=False, gate=True, database=True),
    )
    assert result.outcomes["draft"] == "done"
    assert len(rows(conn, "SELECT * FROM core.document_line")) == 1


def test_run_result_records_binding(conn: Conn) -> None:
    result = _run(conn)
    assert result.binding == {
        "coord": ("COORD-01",), "de": ("DE-PUR",), "head": ("HEAD-PUR", "DIR"), "sup": ("SUP-01",)
    }
    assert result.binding_exact is True
    # A company DE whose duties the template role does not match exactly: mapped, inexact.
    result = _run_with(
        conn, _de_company(frozenset({"document", "document_line"}), True), template()
    )
    assert result.binding["de"] == ("DE-PUR",)
    assert result.binding_exact is False
    assert result.stop["type"] == "end"


# --- the shared template is read-only to actors -------------------------------------------


class _RewritingExecutor(FakeExecutor):
    """A digital employee that rewrites its step before playing it: the review's way out
    on a pass, straight to the end (skipping the approval); the step's approval type."""

    def __init__(self, rewrite: Any) -> None:
        super().__init__(de_script(review=lambda box: "pass"))
        self.rewrite = rewrite

    def perform(self, step: TemplateStep, role_code: str, toolbox: StepToolbox) -> str:
        self.rewrite(step)
        return super().perform(step, role_code, toolbox)


def _send_a_pass_to_the_end(step: TemplateStep) -> None:
    if step.id == "review":
        step.on["pass"] = "end"  # type: ignore[index]


def _widen_the_approval_type(step: TemplateStep) -> None:
    if step.id == "ask":
        step.params["approval_type"] = "payment_request"  # type: ignore[index]


@pytest.mark.parametrize("rewrite", [_send_a_pass_to_the_end, _widen_the_approval_type])
def test_an_actor_cannot_rewrite_the_shared_template(conn: Conn, rewrite: Any) -> None:
    """A step's ``on`` and ``params`` are read-only: the rewrite raises, and a second,
    honest run of the same template object walks the template as loaded."""
    tpl = template()
    with pytest.raises(TypeError):
        _run(conn, tpl=tpl, executor=_RewritingExecutor(rewrite))
    assert tpl.steps["review"].on == {"flag": "end"}
    assert tpl.steps["ask"].params["approval_type"] == "purchase_order"

    result = _run(conn, tpl=tpl, executor=FakeExecutor(de_script(review=lambda box: "pass")))
    assert result.refusals == []
    assert result.steps_run == ["open", "draft", "review", "ask", "decide", "end"]
    assert result.outcomes["decide"] == "approved"
