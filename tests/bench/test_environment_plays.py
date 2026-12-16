"""The simulated environment plays the template's people (user ruling 2026-12-15, layer 3):
when a template step has a person or an outside party make a document of a type the case
has, but the case shows someone else making it (often the digital employee drafting a
request from the case's request text), the person makes the case's document. The scorer
stays strict: the maker's kind is part of a document's role, so the mismatch still counts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tonomyx.bench.cases import answer_side
from tonomyx.bench.environment import SimulatedEnvironment, _map_documents, _Run
from tonomyx.governance.template import TemplateStep

CASE = Path(__file__).resolve().parents[2] / "data" / "bench_dev" / "CASE-DEV-0014"
pytestmark = pytest.mark.skipif(not CASE.is_dir(), reason="dev case 0014 absent")


class Box:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, name: str, /, **args: Any) -> dict[str, Any]:
        self.calls.append((name, args))
        return {}

    def release_fact(self, name: str, value: int) -> None:
        pass


def _empty_run() -> _Run:
    return _Run(first_event=None, approvals={}, requested=[], events=[], doc_map={},
                approval_map={})


def _step(doc_type: Any) -> TemplateStep:
    params: dict[str, Any] = {"doc": "leave_request_doc"}
    if doc_type is not None:
        params["doc_type"] = doc_type
    return TemplateStep("submit_leave_request", "create_document", "applicant", params)


def test_a_person_makes_the_case_document_of_the_step_type_another_role_made() -> None:
    env = SimulatedEnvironment(answer_side(CASE))
    box = Box()
    outcome = env._document(_step("leave_request"), "OPS-SAL", box, _empty_run())  # type: ignore[arg-type]
    assert outcome == "done"
    assert [(n, a["doc_id"], a["doc_type"]) for n, a in box.calls] == [
        ("create_document", "LR-001", "leave_request")
    ]


def test_without_a_declared_type_nothing_another_role_made_is_played() -> None:
    env = SimulatedEnvironment(answer_side(CASE))
    box = Box()
    assert env._document(_step(None), "OPS-SAL", box, _empty_run()) == "skipped"  # type: ignore[arg-type]
    assert box.calls == []


def test_a_document_of_another_type_is_not_played() -> None:
    env = SimulatedEnvironment(answer_side(CASE))
    box = Box()
    assert env._document(_step("purchase_order"), "OPS-SAL", box, _empty_run()) == "skipped"  # type: ignore[arg-type]


def test_the_played_document_maps_back_to_the_case_document() -> None:
    """The person's copy carries the case's own id; a person or an outside party made it."""
    case = answer_side(CASE)
    env = SimulatedEnvironment(case)
    run = [{"doc_id": "LR-001", "doc_type": "leave_request", "created_by": "OPS-SAL",
            "partner_id": None, "source_doc_id": None}]
    assert _map_documents(run, env._case) == {"LR-001": "LR-001"}


def test_a_digital_document_with_a_case_id_maps_only_by_its_role() -> None:
    case = answer_side(CASE)
    env = SimulatedEnvironment(case)
    run = [{"doc_id": "LR-001", "doc_type": "purchase_order", "created_by": "DE-HR",
            "partner_id": None, "source_doc_id": None}]
    assert _map_documents(run, env._case) == {}


def test_a_document_another_person_made_is_left_to_that_person() -> None:
    """A person role bound to several people is handed to each in turn until one plays
    (ruling R12a): a case document another person makes is left for that person (0010:
    the return form is OPS-HEAD-CS-01's, not HEAD-CS-01's)."""
    case_dir = CASE.parent / "CASE-DEV-0010"
    env = SimulatedEnvironment(answer_side(case_dir))
    box = Box()
    step = TemplateStep("record_return", "create_document", "staff", {"doc": "return_form",
                                                                     "doc_type": "return_form"})
    assert env._document(step, "HEAD-CS-01", box, _empty_run()) == "skipped"  # type: ignore[arg-type]
    assert env._document(step, "OPS-HEAD-CS-01", box, _empty_run()) == "done"  # type: ignore[arg-type]


def _kinded_step(event_kind: Any) -> TemplateStep:
    params: dict[str, Any] = {"doc": "leave_request_doc", "doc_type": "leave_request",
                              "event_kind": event_kind}
    return TemplateStep("submit_leave_request", "create_document", "applicant", params)


def test_the_played_document_is_recorded_under_the_kind_the_template_step_declares() -> None:
    """Layer 3 (0008, 0016): the step declared 'INSPECTED'; the environment recorded the
    case's 'DRAFTED' and the gate refused the person's step."""
    env = SimulatedEnvironment(answer_side(CASE))
    box = Box()
    assert env._document(_kinded_step("INSPECTED"), "OPS-SAL", box, _empty_run()) == "done"  # type: ignore[arg-type]
    assert box.calls[0][1]["event_kind"] == "INSPECTED"


def test_of_several_declared_kinds_the_case_kind_is_kept_when_declared() -> None:
    env = SimulatedEnvironment(answer_side(CASE))
    first = Box()
    env._document(_step("leave_request"), "OPS-SAL", first, _empty_run())  # type: ignore[arg-type]
    case_kind = first.calls[0][1]["event_kind"]
    box = Box()
    env._document(_kinded_step(["INSPECTED", case_kind]), "OPS-SAL", box, _empty_run())  # type: ignore[arg-type]
    assert box.calls[0][1]["event_kind"] == case_kind
