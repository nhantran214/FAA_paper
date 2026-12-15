"""read_records and search_kb: reads inside the token, inside the case."""

from __future__ import annotations

import pytest

from tests.tools_core.conftest import Conn, MakeCtx, token
from tonomyx.tools.core.records import read_records, search_kb
from tonomyx.tools.errors import ToolDenied

pytestmark = pytest.mark.db


def test_read_records_hides_other_cases(make_ctx: MakeCtx) -> None:
    docs = read_records(make_ctx(), table="document", where={})["rows"]
    assert sorted(r["doc_id"] for r in docs) == ["GRN-01", "INV-01", "PO-01"]
    assert read_records(make_ctx(), table="document", where={"doc_id": "X-01"})["rows"] == []
    lines = read_records(make_ctx(), table="document_line", where={"item_id": "ITEM-02"})["rows"]
    assert lines == []  # X-01-1 is the only ITEM-02 line, and it belongs to CASE-02
    # Master data belongs to no case and is read whole.
    assert len(read_records(make_ctx(), table="item", where={})["rows"]) == 2


def test_read_records_filters(make_ctx: MakeCtx) -> None:
    rows = read_records(make_ctx(), table="document_line", where={"doc_id": "PO-01"})["rows"]
    assert [(r["line_id"], r["quantity"]) for r in rows] == [("PO-01-1", 15)]


def test_read_records_outside_token_is_refused(make_ctx: MakeCtx) -> None:
    narrow = token(read=frozenset({"document"}))
    with pytest.raises(ToolDenied, match="employee"):
        read_records(make_ctx(tok=narrow), table="employee", where={})
    with pytest.raises(ToolDenied):
        read_records(make_ctx(), table="money_source", where={})
    with pytest.raises(ToolDenied):
        read_records(make_ctx(), table="document", where={"bogus; DROP": 1})


def test_read_records_writes_no_event(world: Conn, make_ctx: MakeCtx) -> None:
    read_records(make_ctx(), table="document", where={})
    assert world.execute("SELECT count(*) AS n FROM core.event").fetchone() == {"n": 0}


def test_search_kb_matches_without_accents(make_ctx: MakeCtx) -> None:
    articles = search_kb(make_ctx(), query="purchasing")["articles"]
    assert [a["kb_id"] for a in articles] == ["KB-01"]
    assert search_kb(make_ctx(), query="none")["articles"] == []


def test_search_kb_matches_an_article_code(make_ctx: MakeCtx) -> None:
    """F15-5: a request that names an article by its code (``KB-03``) finds it."""
    assert [a["kb_id"] for a in search_kb(make_ctx(), query="KB-02")["articles"]] == ["KB-02"]
    assert [a["kb_id"] for a in search_kb(make_ctx(), query="kb-01")["articles"]] == ["KB-01"]
    assert search_kb(make_ctx(), query="KB-09")["articles"] == []


# --- carried over from the retired runtime's tests (tests/MIGRATION.md) -------------------


@pytest.mark.parametrize("table", ["unknown_table", "document; DROP TABLE core.event", ""])
def test_an_unknown_or_injected_table_name_is_refused(make_ctx: MakeCtx, table: str) -> None:
    """Table names come from the core schema only (was db/test_repo.py)."""
    with pytest.raises(ToolDenied, match="unknown table"):
        read_records(make_ctx(), table=table, where={})


def test_money_sources_are_not_readable(make_ctx: MakeCtx) -> None:
    """Final review C1: the environment releases every input to ``core.money_source``
    whatever the allow-list, so that table must stay out of a digital employee's reads: it
    is not a table of the core schema, and ``read_records`` refuses it."""
    from tonomyx.core.ddl import MONEY_SOURCE_TABLE
    from tonomyx.core.schema import load_core_schema

    assert MONEY_SOURCE_TABLE not in load_core_schema().tables
    with pytest.raises(ToolDenied, match="unknown table"):
        read_records(make_ctx(), table=MONEY_SOURCE_TABLE, where={})


@pytest.mark.parametrize(
    ("value", "kind"),
    [({"x": 1}, "object"), (["PO-01", "GRN-01"], "array"), (("PO-01",), "array"),
     ({"PO-01"}, "set")],
)
def test_a_filter_value_that_is_not_a_scalar_is_refused(
    make_ctx: MakeCtx, value: object, kind: str
) -> None:
    """Task 15 fix round 2: a ``where`` value is a text, a number, true/false or null. Any
    other value is refused by the platform, naming the column, before the driver sees it
    (there is no IN filter: a list was never one)."""
    with pytest.raises(ToolDenied) as caught:
        read_records(make_ctx(), table="document", where={"doc_id": value})
    text = str(caught.value)
    assert "document.doc_id" in text and kind in text
    assert "adapt" not in text and "%s" not in text and "SELECT" not in text


def test_scalar_filter_values_are_still_accepted(make_ctx: MakeCtx) -> None:
    ctx = make_ctx()
    assert len(read_records(ctx, table="document", where={"doc_id": "PO-01"})["rows"]) == 1
    assert read_records(ctx, table="document", where={"partner_id": None})["rows"] == []
    assert read_records(ctx, table="document_line", where={"quantity": 15})["rows"]
    assert read_records(ctx, table="document_line", where={"quantity": 15.0})["rows"]


# --- reading the way a person searches (cause C of the dev diagnostic) ------------------


def _history(world: Conn) -> None:
    """An earlier, closed case of the opening data: Completed, and no event of its own."""
    world.execute("INSERT INTO core.case_file VALUES ('CASE-01-LS', 'Previous file', 'Completed')")
    world.execute(
        "INSERT INTO core.document (doc_id, doc_type, case_id, partner_id, created_by, status,"
        " currency) VALUES ('H-01', 'sales_invoice', 'CASE-01-LS', 'SUP-01', 'EMP-01',"
        " 'Completed', 'VND')"
    )
    world.execute(
        "INSERT INTO core.document_line (line_id, doc_id, item_id, quantity, unit_price)"
        " VALUES ('H-01-1', 'H-01', 'ITEM-01', 3, 50000)"
    )
    world.commit()


def test_text_filters_ignore_case(make_ctx: MakeCtx) -> None:
    rows = read_records(make_ctx(), table="item", where={"name": "steel"})["rows"]
    assert [r["item_id"] for r in rows] == ["ITEM-01"]


def test_a_text_filter_with_no_exact_match_finds_the_rows_containing_it(
    make_ctx: MakeCtx,
) -> None:
    rows = read_records(make_ctx(), table="item", where={"name": "TEE"})["rows"]
    assert [r["item_id"] for r in rows] == ["ITEM-01"]


def test_an_exact_match_is_preferred_to_containing_rows(make_ctx: MakeCtx) -> None:
    rows = read_records(make_ctx(), table="document", where={"doc_id": "po-01"})["rows"]
    assert [r["doc_id"] for r in rows] == ["PO-01"]


def test_number_filters_stay_exact(make_ctx: MakeCtx) -> None:
    rows = read_records(make_ctx(), table="document_line", where={"quantity": 1})["rows"]
    assert rows == []


def test_documents_of_an_earlier_closed_case_are_readable(world: Conn, make_ctx: MakeCtx) -> None:
    _history(world)
    docs = read_records(make_ctx(), table="document", where={"doc_id": "H-01"})["rows"]
    assert [d["case_id"] for d in docs] == ["CASE-01-LS"]
    lines = read_records(make_ctx(), table="document_line", where={"doc_id": "H-01"})["rows"]
    assert [x["line_id"] for x in lines] == ["H-01-1"]
    # Another case that is still running stays hidden.
    assert read_records(make_ctx(), table="document", where={"doc_id": "X-01"})["rows"] == []


def test_a_completed_case_with_events_is_not_history(world: Conn, make_ctx: MakeCtx) -> None:
    world.execute("INSERT INTO core.case_file VALUES ('CASE-03', 'Run elsewhere', 'Completed')")
    world.execute(
        "INSERT INTO core.document (doc_id, doc_type, case_id, created_by, status, currency)"
        " VALUES ('Z-01', 'request', 'CASE-03', 'EMP-01', 'Draft', 'VND')"
    )
    world.commit()
    from tonomyx.tools.core.context import acting, record

    other = make_ctx(case_id="CASE-03")
    with acting(other) as cur:  # a run of CASE-03 acted: it is not opening data
        record(cur, other, "DRAFTED", "Z-01")
    assert read_records(make_ctx(), table="document", where={"doc_id": "Z-01"})["rows"] == []


def test_a_document_of_an_earlier_case_is_never_written(world: Conn, make_ctx: MakeCtx) -> None:
    from tonomyx.tools.core.documents import update_status

    _history(world)
    with pytest.raises(ToolDenied, match="H-01"):
        update_status(make_ctx(), table="document", key={"doc_id": "H-01"}, status="Cancelled")


def test_an_unknown_column_names_the_tables_columns(make_ctx: MakeCtx) -> None:
    with pytest.raises(ToolDenied, match="its columns are"):
        read_records(make_ctx(), table="document_line", where={"case_id": "CASE-01"})


def test_a_read_that_finds_nothing_says_how_to_read_wider(make_ctx: MakeCtx) -> None:
    """Layer 2: a read by a guessed name found nothing and the model gave up."""
    found = read_records(make_ctx(), table="item", where={"name": "no such thing"})
    assert found["rows"] == []
    assert "empty where" in found["note"]


def test_a_read_that_finds_rows_has_no_note(make_ctx: MakeCtx) -> None:
    assert "note" not in read_records(make_ctx(), table="item", where={})


def test_a_key_column_never_matches_by_containment(make_ctx: MakeCtx) -> None:
    """M5: a read for doc_id 'PO-0' must not return PO-01 (nor PO-10, PO-11 …): a key
    names one record, never a part of one."""
    assert read_records(make_ctx(), table="document", where={"doc_id": "PO-0"})["rows"] == []
    lines = read_records(make_ctx(), table="document_line", where={"doc_id": "PO-0"})["rows"]
    assert lines == []
    assert read_records(make_ctx(), table="item", where={"item_id": "ITEM-0"})["rows"] == []
