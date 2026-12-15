"""A run's document lines are read in the case's line ids.

A model names its own line ids (or the platform numbers them); a case invariant names the
case's (e.g. LR-001-L1). The k-th line of a mapped run document is the k-th line of its
case document, lines taken in the natural order of their ids."""

from __future__ import annotations

from tonomyx.bench.score import _read_in_case_ids

MAPS = {"doc": {"LR-0014": "LR-001"}, "approval": {}, "payment": {}}
EXPECTED = {"document_line": [
    {"line_id": "LR-001-L1", "doc_id": "LR-001"}, {"line_id": "LR-001-L2", "doc_id": "LR-001"},
]}


def _lines(*ids: str, doc: str = "LR-0014") -> dict[str, list[dict[str, object]]]:
    return {"document": [{"doc_id": doc}],
            "document_line": [{"line_id": i, "doc_id": doc, "quantity": n}
                              for n, i in enumerate(ids, start=1)]}


def test_the_lines_of_a_mapped_document_take_the_case_s_line_ids_in_order() -> None:
    seen = _read_in_case_ids(_lines("LR-0014-2", "LR-0014-1"), MAPS, EXPECTED)
    got = {r["line_id"]: r["quantity"] for r in seen["document_line"]}
    assert got == {"LR-001-L1": 2, "LR-001-L2": 1}
    assert {r["doc_id"] for r in seen["document_line"]} == {"LR-001"}


def test_numbers_order_naturally() -> None:
    expected = {"document_line": [{"line_id": f"D-{n}", "doc_id": "LR-001"} for n in (1, 2, 10)]}
    seen = _read_in_case_ids(_lines("X-10", "X-2", "X-1"), MAPS, expected)
    got = {r["line_id"]: r["quantity"] for r in seen["document_line"]}
    assert got == {"D-1": 3, "D-2": 2, "D-10": 1}


def test_a_line_beyond_the_case_s_lines_keeps_an_id_no_case_line_has() -> None:
    seen = _read_in_case_ids(_lines("A-1", "A-2", "A-3"), MAPS, EXPECTED)
    ids = [r["line_id"] for r in seen["document_line"]]
    assert ids[:2] == ["LR-001-L1", "LR-001-L2"]
    assert ids[2] not in {"LR-001-L1", "LR-001-L2", "A-3"}


def test_lines_of_an_unmapped_document_keep_ids_no_case_line_has() -> None:
    seen = _read_in_case_ids(_lines("LR-001-L1", doc="OTHER"), MAPS, EXPECTED)
    assert seen["document_line"][0]["line_id"] != "LR-001-L1"
