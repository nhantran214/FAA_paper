"""holds: the platform evaluates a check's condition written over figures (layer 2: models
read the right figures and compared them wrongly, e.g. 4.8e9 "exceeds" 5e9)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from tonomyx.tools.core.formula import NotEvaluable, evaluate, holds
from tonomyx.tools.errors import ArgumentError, ToolDenied


@pytest.mark.parametrize(
    ("condition", "expected"),
    [
        ("4800000000 <= 5000000000 - 0", True),
        ("(184000000 - 160000000) / 160000000 <= 0.1", False),
        ("2000000 > 5000000", False),
        ("485 = 500", False),
        ("485 == 485", True),
        ("abs(485 - 500) / 500 <= 0.02", False),
        ("max(485 - 500, 500 - 485) / 500 <= 0.03", True),
        ("509960000 + 351340000 <= 800000000", False),
        ("1 < 2 and 3 >= 3", True),
        ("1 > 2 or 5 != 5", False),
        ("10 ≤ 20", True),
    ],
)
def test_a_condition_over_figures_is_evaluated(condition: str, expected: bool) -> None:
    assert holds(condition, {}, None) is expected


def test_a_condition_names_released_values() -> None:
    assert holds("limit - 100 >= 400", {"limit": Decimal(500)}, None) is True


@pytest.mark.parametrize("condition", ["5 + 3", "", "x <=", "__import__('os')", "len(1) < 2"])
def test_a_condition_must_compare_figures(condition: str) -> None:
    with pytest.raises(ArgumentError):
        holds(condition, {}, None)


def test_with_rule_3_checked_a_figure_needs_a_source() -> None:
    known = {Decimal(5000000000), Decimal(4800000000)}.__contains__
    assert holds("4800000000 <= 5000000000 - 0", {}, known) is True
    with pytest.raises(ToolDenied, match="platform rule 3"):
        holds("4800000000 <= 9000000000", {}, known)


@pytest.mark.parametrize(
    "condition",
    [
        "the employee's status = \"Active\" and the employee's department = \"Sales\"",
        "'Active' = 'Active'",
        "19036688220011 = 0031000456789",
        "not (the fact deposit_paid) and the number of payment rows = 0",
        "(the larger of a and b) / the claim's total_amount <= the policy value caps.x",
    ],
)
def test_a_condition_in_words_text_or_codes_is_not_evaluable(condition: str) -> None:
    """Text, codes and prose are no arithmetic over figures: the platform cannot decide them."""
    with pytest.raises(NotEvaluable):
        holds(condition, {}, None)


@pytest.mark.parametrize("condition", ["5 + 3", "", "485 <= limit"])
def test_arithmetic_that_compares_nothing_or_names_no_value_is_evaluable_but_wrong(
    condition: str,
) -> None:
    with pytest.raises(ArgumentError) as caught:
        holds(condition, {}, None)
    assert not isinstance(caught.value, NotEvaluable)


@pytest.mark.parametrize(
    ("formula", "expected"),
    [("abs(7350 - 9120) * 480", 849600), ("max(7350 - 9120, 0)", 0), ("min(7350, 9120)", 7350)],
)
def test_a_computed_amount_may_use_abs_max_and_min(formula: str, expected: int) -> None:
    """Rehearsal: models wrote abs() in compute steps (a variance's size) in every arm, and
    the platform refused the formula; conditions already allowed it."""
    assert evaluate(formula, {}, None) == Decimal(expected)


def test_a_function_in_a_computed_amount_still_needs_sourced_figures() -> None:
    known = {Decimal(7350), Decimal(9120)}.__contains__
    assert evaluate("abs(7350 - 9120)", {}, known) == Decimal(1770)
    with pytest.raises(ToolDenied, match="platform rule 3"):
        evaluate("abs(7350 - 65000)", {}, known)


@pytest.mark.parametrize("formula", ["sum(7350, 9120)", "round(7350.5)", "abs(1, 2)"])
def test_other_functions_stay_outside_a_computed_amount(formula: str) -> None:
    with pytest.raises(ArgumentError):
        evaluate(formula, {}, None)
