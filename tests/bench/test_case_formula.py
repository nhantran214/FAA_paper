"""case_formula: a case's compute expression as the formula the replayed actor gives."""

from __future__ import annotations

from typing import Any

from tonomyx.bench.executors import case_formula

ROWS = {
    ("document", (("doc_id", "SO-01"),)): [{"doc_id": "SO-01", "total_amount": 50000000}],
    ("partner", (("partner_id", "C-1"),)): [{"partner_id": "C-1", "credit_limit": 100000000}],
    ("document", (("doc_type", "sales_invoice"), ("partner_id", "C-1"))): [
        {"total_amount": 40000000}, {"total_amount": 21300000},
    ],
}


def read(table: str, where: dict[str, Any]) -> list[dict[str, Any]]:
    return ROWS.get((table, tuple(sorted(where.items()))), [])


def field(table: str, key: dict[str, Any], col: str) -> dict[str, Any]:
    return {"field": {"table": table, "key": key, "col": col}}


def test_fields_vars_and_operations_become_arithmetic() -> None:
    expr = {"op": "sub", "args": [
        {"op": "add", "args": [{"var": "debt"}, field("document", {"doc_id": "SO-01"},
                                                         "total_amount")]},
        field("partner", {"partner_id": "C-1"}, "credit_limit"),
    ]}
    assert case_formula(expr, read) == "((debt + 50000000) - 100000000)"


def test_a_sum_lists_its_figures() -> None:
    expr = {"sum": {"table": "document", "col": "total_amount",
                    "where": {"partner_id": "C-1", "doc_type": "sales_invoice"}}}
    assert case_formula(expr, read) == "(40000000 + 21300000)"


def test_facts_are_named_and_rounding_is_left_to_the_platform() -> None:
    expr = {"op": "round_vnd", "args": [{"op": "mul", "args": [{"var": "usd"},
                                                               {"fact": "rate"}]}]}
    assert case_formula(expr, read) == "(usd * rate)"


def test_an_expression_it_cannot_write_gives_none() -> None:
    assert case_formula({"op": "max", "args": [1, 2]}, read) is None
    assert case_formula(field("document", {"doc_id": "NONE"}, "total_amount"), read) is None


def test_a_check_expression_becomes_a_condition() -> None:
    from tonomyx.bench.executors import case_condition
    from tonomyx.tools.core.formula import holds

    over = {"op": "le", "args": [
        {"op": "add", "args": [{"var": "debt"}, field("document", {"doc_id": "SO-01"},
                                                         "total_amount")]},
        field("partner", {"partner_id": "C-1"}, "credit_limit")]}
    text = case_condition(over, read)
    assert text == "debt + 50000000 <= 100000000"
    both = {"op": "and", "args": [over, {"op": "not", "args": [
        {"op": "eq", "args": [{"count": {"table": "document",
                                         "where": {"doc_id": "SO-01"}}}, 0]}]}]}
    assert case_condition(both, read) == (
        "(debt + 50000000 <= 100000000) and (not (1 == 0))")
    assert holds(case_condition(both, read) or "", {"debt": __import__("decimal").Decimal(1)},
                 None) is True
    biggest = {"op": "le", "args": [{"op": "max", "args": [1, 2]}, 3]}
    assert case_condition(biggest, read) == "max(1, 2) <= 3"


def test_a_check_expression_it_cannot_write_gives_none() -> None:
    from tonomyx.bench.executors import case_condition

    assert case_condition({"op": "le", "args": [{"policy": "caps.x"}, 1]}, read) is None
    assert case_condition(field("document", {"doc_id": "SO-01"}, "total_amount"), read) is None
