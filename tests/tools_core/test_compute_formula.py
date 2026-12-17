"""compute_amount with a formula: the platform computes the amount and releases it as a source.

A digital employee that needs a computed amount as a price (an excess over a limit, an
exchange difference, a balance left of an advance: dev cases 0004, 0018, 0020) gives the
arithmetic over the figures it read. The tool evaluates it; every number in it is a value of
a row the case can read (its own, an earlier closed case's, master data), a value released
to the case, or a small constant, and every name a fact released to the case or an amount
computed earlier the same way. The result goes into ``core.money_source`` (rule 3's source
set), written as the platform.
"""

from __future__ import annotations

import pytest

from tests.tools_core.conftest import Conn, MakeCtx, one, rows
from tonomyx.tools.core.documents import compute_amount, create_document
from tonomyx.tools.errors import ArgumentError, ToolDenied

pytestmark = pytest.mark.db


@pytest.fixture
def priced(world: Conn) -> Conn:
    world.execute("UPDATE core.document SET total_amount = 750000 WHERE doc_id = 'INV-01'")
    world.commit()
    return world


def _released(world: Conn) -> dict[str, int]:
    found = rows(world, "SELECT name, value FROM core.money_source WHERE case_id = 'CASE-01'")
    return {r["name"]: r["value"] for r in found}


def test_a_formula_over_figures_of_the_case_is_computed_and_released(
    priced: Conn, make_ctx: MakeCtx
) -> None:
    out = compute_amount(
        make_ctx(), var="balance", basis="invoice total less the item price",
        formula="750000 - 50000",
    )
    assert out["value"] == 700000
    assert _released(priced) == {"computed:balance": 700000}
    create_document(
        make_ctx(), doc_type="payment_request", doc_id="PAY-07", partner_id="SUP-01",
        lines=[{"description": "Balance", "quantity": 1, "unit_price": 700000}],
    )


def test_a_later_formula_names_an_earlier_amount_and_small_constants(
    priced: Conn, make_ctx: MakeCtx
) -> None:
    compute_amount(make_ctx(), var="balance", basis="b", formula="750000 - 50000")
    out = compute_amount(make_ctx(), var="half", basis="h", formula="(balance) / 2")
    assert out["value"] == 350000
    assert _released(priced)["computed:half"] == 350000


def test_the_platform_s_result_stands_over_the_value_given(
    priced: Conn, make_ctx: MakeCtx
) -> None:
    out = compute_amount(make_ctx(), var="sum", basis="s", formula="750000 + 50000", value=1)
    assert out["value"] == 800000
    assert _released(priced)["computed:sum"] == 800000


def test_a_number_without_a_source_is_refused(priced: Conn, make_ctx: MakeCtx) -> None:
    with pytest.raises(ToolDenied, match="platform rule 3: 12345"):
        compute_amount(make_ctx(), var="x", basis="x", formula="750000 - 12345")
    assert _released(priced) == {}
    assert rows(priced, "SELECT 1 FROM core.event") == []


def test_with_the_gate_tier_off_a_number_without_a_source_is_computed(
    priced: Conn, make_ctx: MakeCtx
) -> None:
    """Final review 2, I4: rule 3 binds a digital employee only with the gate tier on, as in
    create_document; the bare arm gets no rule-3 refusal on a compute step."""
    from dataclasses import replace

    from tests.tools_core.conftest import policy
    from tonomyx.enforce.gate import OpenGate

    bare = replace(make_ctx(), gate=OpenGate(policy()), gate_checks=False)
    out = compute_amount(bare, var="x", basis="x", formula="750000 - 12345")
    assert out["value"] == 737655


def test_a_person_s_formula_needs_no_source(priced: Conn, make_ctx: MakeCtx) -> None:
    out = compute_amount(make_ctx("HUM-1", "human"), var="x", basis="x", formula="12345 * 3")
    assert out["value"] == 37035


def test_an_amount_built_from_small_constants_is_refused(
    priced: Conn, make_ctx: MakeCtx
) -> None:
    """Final review 2, C1: constants up to 100 are free, so they must not build an amount."""
    with pytest.raises(ToolDenied, match="platform rule 3"):
        compute_amount(make_ctx(), var="x", basis="x",
                       formula="(99*100+99)*100*100 + 87*100 + 65")
    assert _released(priced) == {}


def test_small_constants_chained_onto_a_figure_cannot_build_an_amount(
    priced: Conn, make_ctx: MakeCtx
) -> None:
    with pytest.raises(ToolDenied, match="platform rule 3"):
        compute_amount(make_ctx(), var="x", basis="x",
                       formula="((((750000 / 750000) * 99 + 99) * 100 + 87) * 100 + 65)")


def test_three_small_constants_on_a_figure_are_a_formula(
    priced: Conn, make_ctx: MakeCtx
) -> None:
    out = compute_amount(make_ctx(), var="x", basis="8% of a year", formula="750000 * 12 / 100 * 8")
    assert out["value"] == 720000


def test_a_quantity_a_digital_employee_wrote_is_no_figure(
    priced: Conn, make_ctx: MakeCtx
) -> None:
    create_document(
        make_ctx(), doc_type="purchase_order", doc_id="PO-77", partner_id="SUP-01",
        lines=[{"description": "Anything", "quantity": 123456789}],
    )
    with pytest.raises(ToolDenied, match="platform rule 3: 123456789"):
        compute_amount(make_ctx(), var="x", basis="x", formula="123456789")


def test_a_quantity_a_person_wrote_is_a_figure(priced: Conn, make_ctx: MakeCtx) -> None:
    """A person counted the goods and wrote the receipt: the counted quantity is the case's
    figure, and a digital employee may value it (a receipt over the slip, dev case 0021)."""
    create_document(
        make_ctx("HUM-1", "human"), doc_type="goods_receipt", doc_id="GR-77",
        partner_id="SUP-01", lines=[{"item_id": "ITEM-01", "quantity": 440}],
    )
    out = compute_amount(make_ctx(), var="x", basis="x", formula="abs(440 - 12) * 50000")
    assert out["value"] == 21400000


def test_a_quantity_of_the_given_data_is_a_figure(priced: Conn, make_ctx: MakeCtx) -> None:
    """A case's starting records are given data, made by no actor: their quantities are the
    case's figures (an invoice's delivered quantity, dev case 0005)."""
    priced.execute("UPDATE core.document_line SET quantity = 120 WHERE doc_id = 'INV-01'")
    priced.commit()
    out = compute_amount(make_ctx(), var="x", basis="x", formula="120 * 50000")
    assert out["value"] == 6000000


def test_an_event_id_is_no_figure(priced: Conn, make_ctx: MakeCtx) -> None:
    compute_amount(make_ctx(), var="a", basis="a", formula="750000 - 50000")
    event_id = one(priced, "SELECT max(id) AS id FROM core.event")["id"]
    big = event_id * 1000 + 777
    priced.execute("SELECT setval(pg_get_serial_sequence('core.event', 'id'), %s)", (big,))
    priced.commit()
    compute_amount(make_ctx(), var="b", basis="b", formula="750000 - 50000")
    with pytest.raises(ToolDenied, match="platform rule 3"):
        compute_amount(make_ctx(), var="c", basis="c", formula=str(big + 1))


def test_an_unknown_name_is_refused(priced: Conn, make_ctx: MakeCtx) -> None:
    with pytest.raises(ArgumentError, match="nothing_here"):
        compute_amount(make_ctx(), var="x", basis="x", formula="nothing_here + 1")


def test_a_column_name_is_answered_with_how_to_write_its_figure(
    priced: Conn, make_ctx: MakeCtx
) -> None:
    with pytest.raises(ArgumentError) as caught:
        compute_amount(make_ctx(), var="x", basis="x", formula="total_amount - 50000")
    message = str(caught.value)
    assert "total_amount is a column of the records, not a value" in message
    assert "write the figure you read in it as a number" in message


def test_a_plain_unknown_name_is_not_called_a_column(priced: Conn, make_ctx: MakeCtx) -> None:
    with pytest.raises(ArgumentError) as caught:
        compute_amount(make_ctx(), var="x", basis="x", formula="nothing_here + 1")
    assert "column" not in str(caught.value)


@pytest.mark.parametrize(
    "formula", ["__import__('os')", "balance ** 2", "750000 if 1 else 2", "[1]", "", "1 / 0"]
)
def test_only_arithmetic_is_a_formula(priced: Conn, make_ctx: MakeCtx, formula: str) -> None:
    compute_amount(make_ctx(), var="balance", basis="b", formula="750000 - 50000")
    with pytest.raises(ArgumentError):
        compute_amount(make_ctx(), var="y", basis="y", formula=formula)


def test_a_figure_of_an_earlier_closed_case_is_a_source(world: Conn, make_ctx: MakeCtx) -> None:
    world.execute("INSERT INTO core.case_file VALUES ('CASE-01-LS', 'Previous file', 'Completed')")
    world.execute(
        "INSERT INTO core.document (doc_id, doc_type, case_id, partner_id, created_by, status,"
        " currency, total_amount) VALUES ('H-01', 'advance_request', 'CASE-01-LS', 'SUP-01',"
        " 'EMP-01', 'Executed', 'VND', 10000000)"
    )
    world.commit()
    out = compute_amount(make_ctx(), var="left", basis="l", formula="10000000 - 50000")
    assert out["value"] == 9950000


def test_a_number_of_another_open_case_is_no_source(world: Conn, make_ctx: MakeCtx) -> None:
    # X-01-1 of CASE-02 is priced 30000, which is also ITEM-02's catalogue price: use another.
    world.execute("UPDATE core.document SET total_amount = 4321000 WHERE doc_id = 'X-01'")
    world.commit()
    with pytest.raises(ToolDenied, match="4321000"):
        compute_amount(make_ctx(), var="z", basis="z", formula="4321000 - 50000")


def test_without_a_formula_the_amount_is_recorded_but_is_no_source(
    priced: Conn, make_ctx: MakeCtx
) -> None:
    compute_amount(make_ctx(), var="guess", basis="g", value=700000)
    assert _released(priced) == {}
    assert one(priced, "SELECT kind, ref FROM core.event") == {"kind": "RECORDED", "ref": "guess"}
    with pytest.raises(ToolDenied, match="platform rule 3"):
        create_document(
            make_ctx(), doc_type="payment_request", doc_id="PAY-08",
            lines=[{"description": "Guess", "quantity": 1, "unit_price": 700000}],
        )


def test_a_computed_amount_never_takes_the_name_of_a_released_fact(
    priced: Conn, make_ctx: MakeCtx
) -> None:
    """M2: a computed amount named like a released fact would hide that fact from every
    later formula; the name is refused and the fact keeps its value."""
    priced.execute(
        "INSERT INTO core.money_source (case_id, name, value) VALUES ('CASE-01', 'limit', 500000)"
    )
    priced.commit()
    with pytest.raises(ArgumentError, match="limit"):
        compute_amount(make_ctx(), var="limit", basis="b", formula="750000 - 50000")
    assert _released(priced) == {"limit": 500000}
    out = compute_amount(make_ctx(), var="excess", basis="e", formula="750000 - limit")
    assert out["value"] == 250000
