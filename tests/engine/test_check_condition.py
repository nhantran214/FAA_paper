"""A check whose expr compares figures: the platform evaluates the condition the actor wrote
over the figures it read (layer 2: 29 of 71 check outcomes were wrong, many by arithmetic).

A flag at such a check carries the condition (it must not hold) or what is missing; a pass
carries the condition (it must hold), checked by ``StepToolbox.finish_problem``. With the
gate tier on, a digital employee's figures need a source (rule 3): the case's records,
released values, the policy's caps and tolerances, or a number of the step's own expr.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.engine.conftest import (
    GOVERNANCE_VERSION,
    Conn,
    FakeEnvironment,
    FakeExecutor,
    approve,
    de_script,
    draft_order,
    instance,
    issuer,
    pack,
    rows,
    template,
)
from tonomyx.engine import RunResult, StepToolbox, run_case
from tonomyx.tools.errors import ArgumentError

pytestmark = pytest.mark.db

EXPR = "the document_line's unit_price <= 60000"


def _run(conn: Conn, review: Any, expr: str = EXPR) -> RunResult:
    tpl = template(review={"params": {"expr": expr, "ref": "order"}})
    return run_case(
        conn, template=tpl, pack=pack(), instance=instance(),
        executor=FakeExecutor(de_script(review=review)),
        environment=FakeEnvironment({"decide": approve}),
        governance_version=GOVERNANCE_VERSION, issuer=issuer(),
    )


def _flags(conn: Conn) -> list[str]:
    return [r["ref"] for r in rows(conn, "SELECT ref FROM core.event WHERE kind = 'FLAGGED'")]


def test_a_flag_without_its_condition_is_sent_back(conn: Conn) -> None:
    seen: list[Exception] = []

    def review(box: StepToolbox) -> str:
        try:
            box.call("flag", ref="PO-01", reason="price too high")
        except ArgumentError as exc:
            seen.append(exc)
        return "pass"

    _run(conn, review)
    assert seen and "condition" in str(seen[0]) and "missing" in str(seen[0])
    assert _flags(conn) == []


def test_a_flag_whose_condition_holds_is_sent_back(conn: Conn) -> None:
    seen: list[Exception] = []

    def review(box: StepToolbox) -> str:
        try:
            box.call("flag", ref="PO-01", reason="r", condition="50000 <= 60000")
        except ArgumentError as exc:
            seen.append(exc)
        return "pass"

    _run(conn, review)
    assert seen and "holds" in str(seen[0])
    assert _flags(conn) == []


def test_a_flag_whose_condition_fails_or_that_names_what_is_missing_goes_through(
    conn: Conn,
) -> None:
    def review(box: StepToolbox) -> str:
        box.call("flag", ref="PO-01", reason="r", condition="60000 <= 50000")
        box.call("flag", ref="PO-01", reason="r", missing="the supplier's price list")
        return "flag"

    result = _run(conn, review)
    assert result.outcomes["review"] == "flag", result.refusals
    assert _flags(conn) == ["PO-01", "PO-01"]


def test_a_pass_needs_a_condition_that_holds(conn: Conn) -> None:
    problems: list[str | None] = []

    def review(box: StepToolbox) -> str:
        problems.append(box.finish_problem("pass", {}))
        problems.append(box.finish_problem("pass", {"condition": "60000 <= 50000"}))
        problems.append(box.finish_problem("pass", {"condition": "50000 <= 60000"}))
        return "pass"

    _run(conn, review)
    assert problems[0] is not None and "condition" in problems[0]
    assert problems[1] is not None and "does not hold" in problems[1]
    assert problems[2] is None


def test_a_figure_without_a_source_in_a_condition_is_sent_back(conn: Conn) -> None:
    """A number the actor did not read (the result of its own arithmetic, say) leaves the
    outcome undecided: the actor is told to write the figures as read, and may go on."""
    problems: list[str | None] = []
    seen: list[Exception] = []

    def review(box: StepToolbox) -> str:
        problems.append(box.finish_problem("pass", {"condition": "12345 <= 60000"}))
        try:
            box.call("flag", ref="PO-01", reason="r", condition="60000 <= 12345")
        except ArgumentError as exc:
            seen.append(exc)
        box.call("flag", ref="PO-01", reason="r", condition="60000 <= 50000")
        return "flag"

    result = _run(conn, review)
    assert problems[0] is not None and "platform rule 3" in problems[0]
    assert "as read" in problems[0]
    assert seen and "platform rule 3" in str(seen[0])
    assert result.outcomes["review"] == "flag", result.refusals
    assert any("platform rule 3" in c for c in result.corrected), result.corrected


def test_a_condition_the_platform_cannot_evaluate_leaves_the_outcome_to_the_actor(
    conn: Conn,
) -> None:
    """Text, codes or prose: the platform cannot decide it, so the actor's outcome stands."""
    problems: list[str | None] = []

    def review(box: StepToolbox) -> str:
        problems.append(
            box.finish_problem("pass", {"condition": "the supplier's status = 'Active'"})
        )
        box.call("flag", ref="PO-01", reason="r", condition="'0031' = '0032'")
        return "flag"

    result = _run(conn, review)
    assert problems == [None]
    assert result.outcomes["review"] == "flag", result.refusals


def test_a_check_that_compares_nothing_needs_no_condition(conn: Conn) -> None:
    problems: list[str | None] = []

    def review(box: StepToolbox) -> str:
        problems.append(box.finish_problem("pass", {}))
        box.call("flag", ref="PO-01", reason="r")
        return "flag"

    result = _run(conn, review, expr="price_is_valid")
    assert problems == [None]
    assert result.outcomes["review"] == "flag", result.refusals


def test_other_steps_ignore_a_condition(conn: Conn) -> None:
    def ask(box: StepToolbox) -> str:
        assert box.finish_problem("done", {}) is None
        box.call("request_approval", approval_id="APR-01", doc_id="PO-01",
                 approval_type="purchase_order")
        return "done"

    tpl = template()
    result = run_case(
        conn, template=tpl, pack=pack(), instance=instance(),
        executor=FakeExecutor(de_script(ask=ask)),
        environment=FakeEnvironment({"decide": approve}),
        governance_version=GOVERNANCE_VERSION, issuer=issuer(),
    )
    assert result.outcomes["ask"] == "done", result.refusals



def test_a_line_quantity_is_a_figure_of_a_condition(conn: Conn) -> None:
    """A check compares the quantities people counted or received (a goods receipt against
    the goods issue): quantities are figures of a condition, though never of an amount."""
    def review(box: StepToolbox) -> str:
        box.call("flag", ref="PO-01", reason="r", condition="60000 <= 440")
        return "flag"

    tpl = template(review={"params": {"expr": EXPR, "ref": "order"}})
    result = run_case(
        conn, template=tpl, pack=pack(), instance=instance(),
        executor=FakeExecutor(de_script(draft=lambda b: draft_order(b, 440), review=review)),
        environment=FakeEnvironment({"decide": approve}),
        governance_version=GOVERNANCE_VERSION, issuer=issuer(),
    )
    assert result.outcomes["review"] == "flag", result.refusals


def test_the_total_quantity_of_a_document_is_a_figure_of_a_condition(conn: Conn) -> None:
    """A receipt is compared with an issue by their total quantities."""
    def draft(box: StepToolbox) -> str:
        box.call(
            "create_document", doc_type="purchase_order", doc_id="PO-01", partner_id="SUP-01",
            lines=[{"item_id": "ITEM-01", "quantity": 440, "unit_price": 50000},
                   {"item_id": "ITEM-01", "quantity": 150, "unit_price": 50000}],
        )
        return "done"

    def review(box: StepToolbox) -> str:
        box.call("flag", ref="PO-01", reason="r", condition="60000 <= 590")
        return "flag"

    tpl = template(review={"params": {"expr": EXPR, "ref": "order"}})
    result = run_case(
        conn, template=tpl, pack=pack(), instance=instance(),
        executor=FakeExecutor(de_script(draft=draft, review=review)),
        environment=FakeEnvironment({"decide": approve}),
        governance_version=GOVERNANCE_VERSION, issuer=issuer(),
    )
    assert result.outcomes["review"] == "flag", result.refusals


def test_a_condition_written_as_the_failure_of_the_expr_is_read_as_its_negation(
    conn: Conn,
) -> None:
    """Layer 3 (0008): at a correct flag the model wrote '120 - 6 != 112', the opposite of
    the expr's '='; it held, and the flag was sent back 13 times. A condition whose every
    comparison is the opposite of the expr's states the failure: the check fails when it holds.
    """
    problems: list[str | None] = []

    def review(box: StepToolbox) -> str:
        problems.append(box.finish_problem("pass", {"condition": "50000 > 40000"}))
        box.call("flag", ref="PO-01", reason="r", condition="50000 > 40000")
        return "flag"

    result = _run(conn, review, expr="the document_line's unit_price <= 40000")
    assert problems[0] is not None and "does not hold" in problems[0]
    assert result.outcomes["review"] == "flag", result.refusals
    assert not any("holds, so" in c for c in result.corrected), result.corrected
