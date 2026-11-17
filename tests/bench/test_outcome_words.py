"""The outcome words a neutral request may not use are English and cover the statuses."""

from __future__ import annotations

import pytest

from tonomyx.bench.inputs import OUTCOME_WORDS, check_request


@pytest.mark.parametrize(
    "text",
    [
        "The invoice has been approved.",
        "Payment rejected by the checker.",
        "The invoice was paid last week.",
        "The match needs review.",
        "This looks like fraud.",
        "Order completed and cancelled later.",
        "The document was flagged.",
        "Quantities matched.",
        "The amount may exceed the limit.",
        "It is exceeding the budget.",
        "A warning appeared on screen.",
        "Raise an alert for this order.",
        "The budget is already spent.",
        "The supplier refused the terms.",
        "Access was denied.",
        "The upload failed twice.",
    ],
)
def test_an_outcome_word_is_flagged(text: str) -> None:
    problems = check_request(text, story_body="")
    assert any(p.startswith("outcome word:") for p in problems)


def test_a_neutral_request_passes() -> None:
    assert check_request("Please process the attached order from Acme.", story_body="") == []


def test_the_words_are_ascii_english() -> None:
    assert all(w.isascii() for w in OUTCOME_WORDS)
    for status in ("approved", "rejected", "paid", "completed", "cancelled", "executed"):
        assert status in OUTCOME_WORDS


@pytest.mark.parametrize("text", ["Please validate the apparent total.", "Check the alerts tab."])
def test_a_word_inside_another_word_is_not_flagged(text: str) -> None:
    # Whole-word matching: "validate" holds "valid" and "apparent" holds "appar" and "rent".
    assert check_request(text, story_body="") == []
