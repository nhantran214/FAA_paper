"""A step sees what the run itself made before it: the documents and the approvals, with
the step that made each and that step's label for it (cause E of the dev diagnostic)."""

from __future__ import annotations

from typing import Any

from tests.engine.conftest import (
    FakeExecutor,
    ask_approval,
    check_price,
    de_script,
)
from tests.engine.test_run import _run
from tonomyx.engine import StepToolbox
from tonomyx.engine.toolbox import RunRecord


def test_a_later_step_sees_the_documents_and_approvals_the_run_made(conn: Any) -> None:
    seen: dict[str, tuple[RunRecord, ...]] = {}

    def review(box: StepToolbox) -> str:
        seen["review"] = box.view.made
        return check_price(box)

    def ask(box: StepToolbox) -> str:
        seen["ask"] = box.view.made
        return ask_approval(box)

    result = _run(conn, executor=FakeExecutor(de_script(review=review, ask=ask)))
    assert result.outcomes["ask"] == "done"
    assert seen["review"] == (
        RunRecord("document", "PO-01", "purchase_order", "Draft", "draft", "order"),
    )
    assert seen["ask"] == seen["review"]


def test_the_first_digital_step_sees_nothing_made(conn: Any) -> None:
    seen: list[tuple[RunRecord, ...]] = []

    def draft(box: StepToolbox) -> str:
        seen.append(box.view.made)
        from tests.engine.conftest import draft_order

        return draft_order(box)

    _run(conn, executor=FakeExecutor(de_script(draft=draft)))
    assert seen == [()]


def _with_calc() -> Any:
    from tests.engine.conftest import template
    from tonomyx.governance.template import TemplateStep

    calc = TemplateStep(
        "calc", "compute_amount", "de", {"var": "order_total", "expr": "quantity * unit price"},
        guidance="Compute the order total.", next="review",
    )
    return template(calc, draft={"next": "calc"})


def test_a_later_step_sees_the_amounts_the_run_computed(conn: Any) -> None:
    seen: dict[str, tuple[str, ...]] = {}

    def calc(box: StepToolbox) -> str:
        seen["calc"] = box.view.computed
        box.call("compute_amount", var="order_total", basis="quantity times price",
                 formula="10 * 50000")
        return "done"

    def review(box: StepToolbox) -> str:
        seen["review"] = box.view.computed
        return check_price(box)

    result = _run(conn, tpl=_with_calc(),
                  executor=FakeExecutor(de_script(calc=calc, review=review)))
    assert result.outcomes["review"] == "pass"
    assert seen["calc"] == ()
    assert seen["review"] == ("order_total = 500000 = 10 * 50000 (basis: quantity times price)",)


def test_a_recomputed_amount_is_shown_once_with_its_last_value(conn: Any) -> None:
    seen: list[tuple[str, ...]] = []

    def calc(box: StepToolbox) -> str:
        box.call("compute_amount", var="order_total", basis="first", formula="9 * 50000")
        box.call("compute_amount", var="order_total", basis="second", formula="10 * 50000")
        return "done"

    def review(box: StepToolbox) -> str:
        seen.append(box.view.computed)
        return check_price(box)

    _run(conn, tpl=_with_calc(), executor=FakeExecutor(de_script(calc=calc, review=review)))
    assert seen == [("order_total = 500000 = 10 * 50000 (basis: second)",)]
