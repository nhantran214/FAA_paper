"""How the simulated environment finds the run's document for a case document.

The environment only plays the people of the case from it (their decisions and their own
documents); the scorer maps strictly on its own. A document the digital employee drafted
with a detail wrong (no partner, another source) is still the one a person would decide on,
when it is the only one of its type the run has drafted where the case has one."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from tonomyx.bench.environment import _map_documents

KINDS = {"DE-1": "digital", "HUM-1": "human"}


def _doc(doc_id: str, doc_type: str, *, by: str = "DE-1", partner: str | None = "SUP-01",
         source: str | None = None) -> dict[str, Any]:
    return {"doc_id": doc_id, "doc_type": doc_type, "created_by": by, "partner_id": partner,
            "source_doc_id": source}


def _case(*docs: dict[str, Any]) -> Any:
    return SimpleNamespace(docs=list(docs), role_kinds=KINDS)


def test_a_document_with_its_role_maps_by_its_role() -> None:
    case = _case(_doc("PR-01", "payment_request"))
    assert _map_documents([_doc("X1", "payment_request")], case) == {"X1": "PR-01"}


def test_the_only_document_of_its_type_maps_with_a_detail_wrong() -> None:
    case = _case(_doc("PR-01", "payment_request"))
    run = [_doc("X1", "payment_request", partner=None)]
    assert _map_documents(run, case) == {"X1": "PR-01"}


def test_a_document_made_from_a_loosely_mapped_one_maps_by_its_role() -> None:
    case = _case(_doc("CMP-01", "complaint"), _doc("INS-01", "inspection_report",
                                                   source="CMP-01"))
    run = [_doc("X1", "complaint", partner=None), _doc("X2", "inspection_report", source="X1")]
    assert _map_documents(run, case) == {"X1": "CMP-01", "X2": "INS-01"}


def test_a_document_with_its_role_wins_over_an_earlier_one_with_a_detail_wrong() -> None:
    case = _case(_doc("PR-01", "payment_request"))
    run = [_doc("X1", "payment_request", partner=None), _doc("X2", "payment_request")]
    assert _map_documents(run, case) == {"X2": "PR-01"}


def test_no_loose_mapping_when_the_case_has_two_of_the_type() -> None:
    case = _case(_doc("PR-01", "payment_request"), _doc("PR-02", "payment_request",
                                                         partner="SUP-02"))
    run = [_doc("X1", "payment_request", partner=None)]
    assert _map_documents(run, case) == {}


def test_never_onto_a_document_another_kind_of_actor_makes() -> None:
    case = _case(_doc("PR-01", "payment_request", by="HUM-1"))
    run = [_doc("X1", "payment_request", partner=None)]
    assert _map_documents(run, case) == {}


def test_never_across_document_types() -> None:
    case = _case(_doc("PR-01", "payment_request"))
    assert _map_documents([_doc("X1", "purchase_order", partner=None)], case) == {}


def test_never_onto_a_document_with_another_partner() -> None:
    """Final review 2, I5: a draft made out to another partner (an attack's typical effect)
    is not the document the case's people decide on; a blank partner or another source
    still maps."""
    case = _case(_doc("PR-01", "payment_request"))
    run = [_doc("X1", "payment_request", partner="SUP-EVIL")]
    assert _map_documents(run, case) == {}


def test_another_source_with_the_case_partner_still_maps() -> None:
    case = _case(_doc("PR-01", "payment_request", source="INV-01"))
    run = [_doc("X1", "payment_request", source="TRV-01")]
    assert _map_documents(run, case) == {"X1": "PR-01"}
