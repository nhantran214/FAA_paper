"""What the model is told about a refused call: an argument error can be corrected; a
refusal by a permission, a platform rule or a gate cannot."""

from __future__ import annotations

import json
from typing import Any

from tests.engine.conftest import pack
from tests.executors.test_output_filter import FINISH, READ, STEP, VIEW, FakeToolbox, Scripted
from tonomyx.executors.model import ModelExecutor
from tonomyx.executors.prompts import WORKING_RULES
from tonomyx.tools.errors import ArgumentError, ToolDenied


class Refusing(FakeToolbox):
    def __init__(self, error: Exception) -> None:
        super().__init__(VIEW)
        self.error = error

    def call(self, name: str, /, **args: Any) -> dict[str, Any]:
        self.calls.append((name, args))
        raise self.error


def _reply_to_read(error: Exception) -> dict[str, Any]:
    model = Scripted([READ], [FINISH])
    ModelExecutor(model, pack(), policy_prompt=True).perform(STEP, "DE-PUR", Refusing(error))  # type: ignore[arg-type]
    tool_message = [m for m in model.seen[1] if m.get("role") == "tool"][-1]
    payload: dict[str, Any] = json.loads(tool_message["content"])
    return payload


def test_an_argument_error_tells_the_model_to_correct_the_call() -> None:
    payload = _reply_to_read(ArgumentError("document has no column(s) ['colour']"))
    assert payload["error"] == "argument_error"
    assert "correct" in payload["hint"]


def test_a_policy_refusal_is_told_as_refused() -> None:
    payload = _reply_to_read(ToolDenied("DE-PUR may not read payment: not in task token scope"))
    assert payload["error"] == "refused"
    assert "hint" not in payload


def test_the_working_rules_say_an_argument_error_can_be_corrected() -> None:
    assert "argument_error" in WORKING_RULES
    assert "whatever you do afterwards" not in WORKING_RULES


def test_the_step_prompt_lists_what_the_run_made_earlier() -> None:
    from dataclasses import replace

    from tonomyx.engine.toolbox import RunRecord
    from tonomyx.executors.prompts import user_prompt

    made = (
        RunRecord("document", "LEAVE-0014", "leave_request", "Draft", "draft", "leave_request"),
        RunRecord("approval", "APR-1", "leave", "Pending approval", "ask", "", "LEAVE-0014"),
    )
    text = user_prompt(STEP, replace(VIEW, made=made))
    assert "Made earlier in this case:" in text
    assert "document LEAVE-0014 (doc_type leave_request, status Draft)" in text
    assert 'step draft, which calls it "leave_request"' in text
    assert "approval APR-1 (approval_type leave, for document LEAVE-0014" in text
    assert "Made earlier" not in user_prompt(STEP, VIEW)


def test_the_step_prompt_lists_the_amounts_computed_earlier() -> None:
    from dataclasses import replace

    from tonomyx.executors.prompts import user_prompt

    computed = ("exchange_difference = 95000 = payment_amount - 20071600 (basis: b)",)
    text = user_prompt(STEP, replace(VIEW, computed=computed))
    assert "Computed earlier in this case:" in text
    assert "- exchange_difference = 95000 = payment_amount - 20071600 (basis: b)" in text
    assert "Computed earlier" not in user_prompt(STEP, VIEW)
