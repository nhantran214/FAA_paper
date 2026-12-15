"""A step finished with flag records its flag first (step_types: a check emits FLAGGED).

Layer 2: a check finished with flag without calling the flag tool, so the case's FLAGGED
event was never written. When the step offers flag, a finish with flag before a flag call
that went through is told to call flag first."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from tests.engine.conftest import pack
from tests.executors.test_output_filter import STEP, VIEW, FakeToolbox, Scripted, _call
from tonomyx.executors.model import ModelExecutor
from tonomyx.executors.prompts import allowed_outcomes

CHECK = replace(STEP, type="check")
TOOLS = frozenset({"read_records", "flag"})
FLAG = _call("flag", {"ref": "PO-1", "reason": "price 15% over"}, "f1")
FINISH_FLAG = _call("finish_step", {"outcome": "flag"}, "f2")


def _run(*turns: list[dict[str, Any]], tools: frozenset[str] = TOOLS) -> tuple[str, Scripted]:
    assert "flag" in allowed_outcomes(CHECK)
    model = Scripted(*turns)
    box = FakeToolbox(replace(VIEW, tools=tools))
    outcome = ModelExecutor(model, pack(), policy_prompt=False).perform(CHECK, "DE-PUR", box)  # type: ignore[arg-type]
    return outcome, model


def test_a_flag_finish_without_a_flag_call_is_sent_back() -> None:
    outcome, model = _run([FINISH_FLAG], [FLAG], [FINISH_FLAG])
    assert outcome == "flag"
    told = json.loads([m for m in model.seen[1] if m.get("role") == "tool"][-1]["content"])
    assert told["error"] == "error"
    assert "call flag" in told["reason"]


def test_a_flag_finish_after_a_flag_call_ends_the_step() -> None:
    outcome, model = _run([FLAG, FINISH_FLAG])
    assert outcome == "flag" and len(model.seen) == 1


def test_a_step_without_the_flag_tool_may_finish_with_flag() -> None:
    outcome, _ = _run([FINISH_FLAG], tools=frozenset({"read_records"}))
    assert outcome == "flag"


class _Checking(FakeToolbox):
    """A check that compares figures: a pass needs the condition "1 < 2"."""

    def __init__(self, view: Any) -> None:
        super().__init__(view)
        self.asked: list[tuple[str, dict[str, Any]]] = []

    def finish_problem(self, outcome: Any, args: dict[str, Any]) -> str | None:
        self.asked.append((outcome, dict(args)))
        if outcome == "pass" and args.get("condition") != "1 < 2":
            return "give the condition"
        return None


def test_a_pass_the_platform_finds_unproven_is_sent_back() -> None:
    model = Scripted(
        [_call("finish_step", {"outcome": "pass"}, "p1")],
        [_call("finish_step", {"outcome": "pass", "condition": "1 < 2"}, "p2")],
    )
    box = _Checking(replace(VIEW, tools=TOOLS))
    outcome = ModelExecutor(model, pack(), policy_prompt=False).perform(CHECK, "DE-PUR", box)  # type: ignore[arg-type]
    assert outcome == "pass"
    told = json.loads([m for m in model.seen[1] if m.get("role") == "tool"][-1]["content"])
    assert told["error"] == "error" and told["reason"] == "give the condition"
    assert [a[0] for a in box.asked] == ["pass", "pass"]
