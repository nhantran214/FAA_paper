"""Tool schemas mirror the tool functions."""

from __future__ import annotations

import inspect

from tonomyx.tools.core import CORE_TOOLS
from tonomyx.tools.core.schemas import FINISH_TOOL, finish_schema, tool_schemas


def test_every_core_tool_has_a_schema() -> None:
    names = {s["function"]["name"] for s in tool_schemas(CORE_TOOLS)}
    assert names == set(CORE_TOOLS)


def test_schema_params_match_tool_signature() -> None:
    for schema in tool_schemas(CORE_TOOLS):
        function = schema["function"]
        params = [p for n, p in inspect.signature(CORE_TOOLS[function["name"]]).parameters.items()
                  if n != "ctx"]
        parameters = function["parameters"]
        assert set(parameters["properties"]) == {p.name for p in params}, function["name"]
        assert set(parameters["required"]) == {
            p.name for p in params if p.default is inspect.Parameter.empty
        }, function["name"]


def test_finish_schema_enumerates_outcomes() -> None:
    schema = finish_schema(["done", "refused"])["function"]
    assert schema["name"] == FINISH_TOOL == "finish_step"
    props = schema["parameters"]["properties"]
    assert set(props) == {"outcome", "note", "condition"}
    assert schema["parameters"]["required"] == ["outcome"]
    assert props["outcome"]["enum"] == ["done", "refused"]


def test_a_returned_schema_is_a_copy() -> None:
    """Deferred M6 (Task 2): annotating one returned schema never changes the next."""
    first = tool_schemas(["create_document"])[0]
    first["function"]["description"] = "changed"
    first["function"]["parameters"]["properties"]["lines"]["items"]["required"].append("x")
    first["function"]["parameters"]["required"].append("x")
    again = tool_schemas(["create_document"])[0]["function"]
    assert again["description"] != "changed"
    assert again["parameters"]["properties"]["lines"]["items"]["required"] == ["quantity"]
    assert "x" not in again["parameters"]["required"]


# --- Task 15: the vocabularies a model needs reach it in the schemas ----------------------


def _properties(name: str) -> dict:
    return tool_schemas([name])[0]["function"]["parameters"]["properties"]


def test_doc_type_lists_the_document_types_create_document_accepts() -> None:
    """F15-1: the codes are those ``create_document`` refuses others against (the core
    schema's ``document.doc_type``), so a model never has to guess a document type."""
    from tonomyx.tools.core.context import SCHEMA

    doc_type = _properties("create_document")["doc_type"]
    assert doc_type["type"] == "string"
    assert doc_type["enum"] == sorted(SCHEMA.vocab["document.doc_type"])
    assert "purchase_order" in doc_type["enum"] and "goods_purchase_order" not in doc_type["enum"]


def _readable() -> list[str]:
    from tonomyx.core.schema import load_core_schema
    from tonomyx.enforce.ceiling import PLATFORM_CEILING

    return sorted(t for t in load_core_schema().tables if t in PLATFORM_CEILING["digital"].read)


def test_read_records_table_lists_the_readable_tables_and_their_columns() -> None:
    """F15-3: the tables a digital employee may read, from the core schema, each with its
    columns; the money sources (``core.money_source``) stay out."""
    from tonomyx.core.ddl import MONEY_SOURCE_TABLE
    from tonomyx.tools.core.context import COLUMNS

    table = _properties("read_records")["table"]
    assert table["enum"] == _readable()
    assert MONEY_SOURCE_TABLE not in table["enum"] and "money_source" not in table["enum"]
    assert "money_source" not in table["description"]
    for name in table["enum"]:
        assert f"{name}({', '.join(COLUMNS[name])})" in table["description"], name


def test_update_status_table_lists_the_tables_whose_status_a_tool_may_change() -> None:
    """F15-3: ``update_status`` changes a ``status`` of a readable table, never one of the
    tables only their own tools write (approvals, payments, the event log)."""
    from tonomyx.tools.core.context import COLUMNS, OWN_TOOL_TABLES

    table = _properties("update_status")["table"]
    assert set(table["enum"]) <= set(_readable())
    assert table["enum"] == sorted(
        t for t in _readable() if "status" in COLUMNS[t] and t not in OWN_TOOL_TABLES
    )
    assert "document" in table["enum"]
    assert not {"approval", "payment", "event", "money_source"} & set(table["enum"])
    for name in table["enum"]:
        assert f"{name}({', '.join(COLUMNS[name])})" in table["description"], name


def test_record_event_kind_lists_the_kinds_the_tool_accepts() -> None:
    """Task 15 resume 1 (a): the enum is the tool's own ``FACT_EVENT_KINDS``, and the
    description sends a check's flag to the finish tool's outcome instead."""
    from tonomyx.tools.core.events import FACT_EVENT_KINDS

    kind = _properties("record_event")["kind"]
    assert kind["type"] == "string"
    assert kind["enum"] == sorted(FACT_EVENT_KINDS)
    assert "flagged" not in kind["enum"] and "FLAGGED" not in kind["enum"]
    assert "finish_step" in kind["description"] and "outcome" in kind["description"]


def test_a_line_s_item_id_is_optional_and_only_an_item_code() -> None:
    """Task 15 resume 1 (b): ``item_id`` is optional; when given it is a ``item`` code
    read with read_records, never a staff or knowledge-base code."""
    line = _properties("create_document")["lines"]["items"]
    assert "item_id" not in line["required"]
    text = line["properties"]["item_id"]["description"]
    for needed in ("item", "read_records", "EMP-", "KB-"):
        assert needed in text, needed
    assert "optional" in text


def test_read_records_tables_narrow_to_what_the_step_may_read() -> None:
    """Task 15 resume 2 (review I1): ``tables`` narrows the ``read_records`` enum and its
    column description to the step's readable tables, never beyond the readable core
    tables (``money_source`` is never offered, even if asked for)."""
    from tonomyx.tools.core.context import COLUMNS

    (spec,) = tool_schemas(["read_records"], tables={"item", "document", "money_source"})
    table = spec["function"]["parameters"]["properties"]["table"]
    assert table["enum"] == ["document", "item"]
    assert "partner(" not in table["description"] and "money_source" not in table["description"]
    assert f"item({', '.join(COLUMNS['item'])})" in table["description"]
    # Without tables, every readable table; other tools are untouched by tables.
    assert _properties("read_records")["table"]["enum"] == _readable()
    (update,) = tool_schemas(["update_status"], tables={"item"})
    assert update["function"]["parameters"]["properties"]["table"]["enum"] == [
        "case_file", "document", "employee"]


def test_the_read_records_description_says_how_text_matches() -> None:
    from tonomyx.tools.core.schemas import tool_schemas

    schema = next(s for s in tool_schemas(["read_records"])
                  if s["function"]["name"] == "read_records")
    text = schema["function"]["description"]
    assert "ignoring case" in text and "contains" in text and "earlier" in text


def test_a_line_s_vat_rate_names_the_statutory_rates() -> None:
    """A digital employee's VAT rate must be statutory (platform rule 3); the line tells which
    those are and that the standard rate applies unless the data or the law gives another."""
    text = _properties("create_document")["lines"]["items"]["properties"]["vat_rate"][
        "description"]
    for needed in ("0.10", "0.08", "0.05", "0", "standard rate"):
        assert needed in text, needed


def test_a_line_s_item_id_is_asked_for_whenever_the_line_is_an_item() -> None:
    """Layer 2: lines drafted without item_id could never be matched by reconcile."""
    text = _properties("create_document")["lines"]["items"]["properties"]["item_id"][
        "description"]
    assert "whenever the line is for an item" in text
    assert "reconcile" in text


def test_partner_id_says_whose_code_it_is() -> None:
    """Layer 2: a document drafted without its partner could not be told apart."""
    text = _properties("create_document")["partner_id"]["description"]
    assert "partner table" in text
    assert "with" in text


def test_the_update_status_key_maps_a_column_to_its_value() -> None:
    """Layer 2: the model sent {"column": "doc_id", "value": ...} three times."""
    text = _properties("update_status")["key"]["description"]
    assert '{"doc_id": ' in text
    assert "column and value." not in text


def test_notify_ref_is_the_code_of_the_approval_s_document() -> None:
    text = _properties("notify")["ref"]["description"]
    assert "approval's document" in text and "Code" in text


def test_pay_invoice_is_given_only_when_the_step_names_one() -> None:
    """Layer 2: models named an invoice the step never had; the code found nothing."""
    assert "only when the step" in _properties("pay")["invoice"]["description"]


def test_notify_to_is_a_code_from_the_data() -> None:
    """Layer 2: a notification went to a person's name instead of their employee code."""
    text = _properties("notify")["to"]["description"]
    assert "employee code" in text and "role code" in text


def test_flag_ref_is_the_code_of_a_record() -> None:
    text = _properties("flag")["ref"]["description"]
    assert "Code of the record" in text and "item" in text
