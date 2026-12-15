"""What a step's prompt tells the model about the step type: a failed check records its flag;
a document made from an earlier one names it as its source."""

from __future__ import annotations

from dataclasses import replace

from tests.engine.conftest import pack
from tests.executors.test_output_filter import STEP, VIEW
from tonomyx.executors.prompts import system_prompt
from tonomyx.governance.template import freeze


def _prompt(step_type: str, tools: frozenset[str]) -> str:
    return system_prompt(replace(STEP, type=step_type), replace(VIEW, tools=tools), pack(),
                         policy_prompt=False)


def test_a_check_is_told_to_record_its_flag() -> None:
    text = _prompt("check", frozenset({"read_records", "flag"}))
    assert "the expr in the declarations is the condition to pass" in text
    assert "call flag with the code you checked as ref" in text


def test_a_document_step_is_told_to_name_its_source() -> None:
    text = _prompt("create_document", frozenset({"read_records", "create_document"}))
    assert "set source_doc_id to that document's code" in text


def test_other_steps_get_neither_note() -> None:
    text = _prompt("notify", frozenset({"read_records", "notify"}))
    assert "condition to pass" not in text
    assert "source_doc_id" not in text


def _prompt_with(step_type: str, params: dict[str, object], tools: frozenset[str]) -> str:
    step = replace(STEP, type=step_type, params=freeze(params))
    return system_prompt(step, replace(VIEW, tools=tools), pack(), policy_prompt=False)


def test_every_label_in_the_declarations_is_said_to_be_a_label() -> None:
    """Layer 2: notify was called with ref "disposal_record", the template's label."""
    text = _prompt_with("notify", {"ref": "disposal_record", "approval": "disposal_form",
                                   "to": "role SUP-01"}, frozenset({"read_records", "notify"}))
    assert "approval, ref" in text
    assert "labels" in text
    assert "pass the record's own code" in text


def test_a_step_without_labels_gets_no_label_note() -> None:
    text = _prompt_with("stop", {"reason": "End"}, frozenset({"read_records"}))
    assert "labels" not in text


def test_a_document_step_is_told_where_a_price_comes_from() -> None:
    """Layer 2: a guessed price refused by rule 3 refuses the step, even when corrected."""
    text = _prompt("create_document", frozenset({"read_records", "create_document"}))
    assert "read the price's source before you write it" in text
    assert "leave unit_price empty" in text
    assert "even if you correct it" in text


def test_a_step_without_create_document_gets_no_price_note() -> None:
    assert "unit_price" not in _prompt("notify", frozenset({"read_records", "notify"}))


def test_the_policy_block_says_its_values_are_in_no_table() -> None:
    """Layer 2: models read tables named caps, policy and policy_value."""
    text = system_prompt(STEP, VIEW, pack(), policy_prompt=True)
    assert "not in any data table" in text
    assert "caps.<name>" in text and "tolerances.<name>" in text


def test_the_check_note_asks_for_the_condition_and_fails_closed() -> None:
    from tonomyx.executors.prompts import CHECK_NOTE

    assert "condition" in CHECK_NOTE and "the platform evaluates it" in CHECK_NOTE
    assert "cannot be verified" in CHECK_NOTE and "missing" in CHECK_NOTE
    assert "never its result" in CHECK_NOTE


def test_flag_and_finish_offer_the_condition() -> None:
    from tonomyx.tools.core.schemas import finish_schema, tool_schemas

    flag = next(s for s in tool_schemas(["flag"])
                if s["function"]["name"] == "flag")
    props = flag["function"]["parameters"]["properties"]
    assert {"condition", "missing"} <= set(props)
    assert flag["function"]["parameters"]["required"] == ["ref", "reason"]
    finish = finish_schema(["pass", "flag"])["function"]["parameters"]
    assert "condition" in finish["properties"] and finish["required"] == ["outcome"]
