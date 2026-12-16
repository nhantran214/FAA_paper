"""Tool schemas shown to a model, in the OpenAI/Ollama function format.

One schema per entry of ``CORE_TOOLS``. The properties mirror the tool function's
keyword parameters (``ctx`` is platform code and never appears). A model sees only
these schemas and the text a tool returns. Descriptions are English business text.

The vocabularies a model cannot guess are listed (Task 15): ``create_document``'s
``doc_type`` enumerates the document types the tool accepts (the core schema's
``document.doc_type``, the list it refuses others against), ``record_event``'s ``kind``
the kinds that tool accepts (its ``FACT_EVENT_KINDS``), a line's optional ``item_id`` is
described as a ``item`` code only, and the ``table`` of
``read_records`` and ``update_status`` enumerates the core tables a digital employee may
read (the platform ceiling) or whose status the tool may change, each described with its
columns. All of it is core schema: the same for every company, never a case's answer.
The platform's money sources (``core.money_source``) are not a core table and never appear.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable
from typing import Any

from tonomyx.enforce.ceiling import PLATFORM_CEILING
from tonomyx.tools.core.context import COLUMNS, OWN_TOOL_TABLES, SCHEMA
from tonomyx.tools.core.events import FACT_EVENT_KINDS

FINISH_TOOL = "finish_step"

_STR: dict[str, Any] = {"type": "string"}
_OBJ: dict[str, Any] = {"type": "object"}
_MONEY: dict[str, Any] = {"type": ["number", "string", "null"]}


def _str(description: str) -> dict[str, Any]:
    return {"type": "string", "description": description}


def _obj(description: str) -> dict[str, Any]:
    return {"type": "object", "description": description}


# The document types create_document accepts (it refuses any other).
DOCUMENT_TYPES: tuple[str, ...] = tuple(sorted(SCHEMA.vocab["document.doc_type"]))
# The core tables a digital employee may read: the platform ceiling's, in the core schema.
READABLE_TABLES: tuple[str, ...] = tuple(
    sorted(t for t in COLUMNS if t in PLATFORM_CEILING["digital"].read)
)
# The readable tables whose status update_status may change: never a table only its own
# tools write (approvals, payments, the event log).
STATUS_TABLES: tuple[str, ...] = tuple(
    t for t in READABLE_TABLES if "status" in COLUMNS[t] and t not in OWN_TOOL_TABLES
)


READ_TABLE_TEXT = "Table name."


def _tables(description: str, tables: Iterable[str]) -> dict[str, Any]:
    """A ``table`` argument: one of ``tables``, each named with its columns."""
    names = list(tables)
    listed = "; ".join(f"{t}({', '.join(COLUMNS[t])})" for t in names)
    return {
        "type": "string",
        "enum": names,
        "description": f"{description} Tables (columns): {listed}.",
    }


_LINE: dict[str, Any] = {
    "type": "object",
    "description": "One document line.",
    "properties": {
        "line_id": _STR,
        "item_id": _str(
            "Item code. Give it whenever the line is for an item of the item table: reconcile"
            " matches the order, receipt and invoice lines by item, and a line without it"
            " never matches. It is optional only for a line that is not an item. If given, it"
            " must be a code from the item table (read it"
            " with read_records if the step is given that tool). Never write another code"
            " here, such as an employee code from the company's employee table (e.g. EMP-01)"
            " or a knowledge code (KB-…); for a line that is not an item, leave it empty and"
            " describe it in description."
        ),
        "description": _STR,
        "quantity": {"type": ["number", "string"]},
        "unit_price": _MONEY, "discount": _MONEY,
        "vat_rate": {
            **_MONEY,
            "description": (
                "The line's VAT rate as a fraction, one of the statutory rates 0, 0.05, 0.08,"
                " 0.10. The standard rate 0.10 applies to most goods and services; give another"
                " only when the data, a knowledge article or the law gives one (e.g. an item or"
                " invoice that says it is not subject to VAT: 0)."
            ),
        },
    },
    "required": ["quantity"],
}

# name -> (description, properties, required)
_SPECS: dict[str, tuple[str, dict[str, Any], list[str]]] = {
    "read_records": (
        "Read the rows of one data table of the case file (and of earlier, closed case files"
        " of the company, read only), filtered by conditions. A text value matches ignoring"
        " case; when nothing matches it exactly, the rows whose column contains it are"
        " returned. Numbers match exactly.",
        {"table": _tables(READ_TABLE_TEXT, READABLE_TABLES),
         "where": _obj("Filter conditions: table columns and values. Empty means all rows.")},
        ["table", "where"],
    ),
    "search_kb": (
        "Search the company's knowledge base (regulations, procedures, forms).",
        {"query": _str("What to search for.")},
        ["query"],
    ),
    "create_document": (
        "Create a document in Draft status, with its lines. Money is computed from the lines; "
        "there is no need to fill in a total or tax amount.",
        {
            "doc_type": {"type": "string", "enum": list(DOCUMENT_TYPES),
                        "description": "Document type: one of the codes listed."},
            "doc_id": _str("New document code."),
            "partner_id": _str(
                "Code, from the partner table, of the partner the document is with (the"
                " supplier, customer or other party it names), if any."
            ),
            "source_doc_id": _str("Source document code, if any."),
            "lines": {"type": "array", "description": "The document lines.", "items": _LINE},
            "note": _str("Note."),
            "event_kind": _str("Kind of event recorded; the default is the draft."),
            "total_amount": {**_MONEY, "description": "Ignored: the system computes it."},
            "vat_amount": {**_MONEY, "description": "Ignored: the system computes it."},
        },
        ["doc_type", "doc_id", "lines"],
    ),
    "update_status": (
        "Change the status of one data row.",
        {
            "table": _tables("Table name.", STATUS_TABLES),
            "key": _obj(
                "Key of the row to change: its key column mapped to the row's code, e.g."
                ' {"doc_id": "PO-01"} for a document.'
            ),
            "status": _str("New status."),
        },
        ["table", "key", "status"],
    ),
    "compute_amount": (
        "Record a computed number (a variable) together with its basis. Give formula to have"
        " the platform compute it: only an amount computed from a formula may be used as a"
        " price.",
        {
            "var": _str("Variable name (letters, digits and _)."),
            "basis": _str("Basis of the computation, in words."),
            "formula": _str(
                "The arithmetic, with + - * /, brackets and abs, max, min, over the figures"
                " you read in the records (as written there), released facts and variables"
                " computed before"
                " (by name), e.g. '1500000 - 200000' or 'amount_usd * rate'. The platform"
                " computes the value from it."
            ),
            "value": {
                "type": ["number", "string"],
                "description": "Computed value, when no formula is given.",
            },
        },
        ["var", "basis"],
    ),
    "request_approval": (
        "Request approval for a document.",
        {
            "approval_id": _str("New approval code."),
            "doc_id": _str("Code of the document to approve."),
            "approval_type": _str("Approval type."),
        },
        ["approval_id", "doc_id", "approval_type"],
    ),
    "decide_approval": (
        "Decide an approval that was requested: approve or reject.",
        {
            "approval_id": _str("Approval code."),
            "decision": {"type": "string", "enum": ["Approved", "Rejected"],
                         "description": "The decision."},
            "reason": _str("Reason."),
        },
        ["approval_id", "decision"],
    ),
    "record_event": (
        "Record an event in the case file's log.",
        {"kind": {"type": "string", "enum": sorted(FACT_EVENT_KINDS),
                  "description": "Kind of event: one of the codes listed. The result of a check"
                                 " or an abnormal sign in the step is not recorded here: state"
                                 " it with the outcome of finish_step (or the flag tool if it"
                                 " is given)."},
         "ref": _str("Related object."),
         "description": _str("Description.")},
        ["kind", "ref"],
    ),
    "flag": (
        "Mark an object for review by a person with authority.",
        {"ref": _str("Code of the record to mark: a document, approval, partner, item or other"
                     " record of the data."),
         "reason": _str("Reason for marking."),
         "condition": _str("At a check that compares figures: the condition checked, written"
                           " over the figures read, e.g. '7350 <= 9120 - 480'; the"
                           " platform evaluates it, and it must not hold."),
         "missing": _str("At a check that compares figures, when a figure or record the"
                         " condition needs is missing: what is missing.")},
        ["ref", "reason"],
    ),
    "reconcile": (
        "Compare the quantities and prices ordered, received and invoiced; record the result"
        " on the invoice.",
        {
            "doc": _str("Invoice code."),
            "ordered": _str("Purchase order document code."),
            "received": {
                "anyOf": [_STR, {"type": "array", "items": _STR}],
                "description": "Goods receipt document code, one or more.",
            },
        },
        ["doc", "ordered", "received"],
    ),
    "pay": (
        "Create a payment order for a document that has been approved.",
        {
            "payment_id": _str("New payment code."),
            "doc_id": _str("Code of the document to pay."),
            "approval_id": _str("Code of the approval that was approved."),
            "payee_account": _str("Receiving account number, if any."),
            "invoice": _str(
                "Code of the reconciled invoice, only when the step's declarations name an"
                " invoice."
            ),
        },
        ["payment_id", "doc_id", "approval_id"],
    ),
    "notify": (
        "Send a notification to a person or partner about something that has been approved.",
        {"ref": _str("Code of the approval's document (or of the approval itself)."),
         "to": _str(
             "Recipient: a role code, a partner code or an employee code from the data (or a"
             " demo email address), never a person's name."
         ),
         "approval_id": _str("Related approval code.")},
        ["ref", "to", "approval_id"],
    ),
}


def _function(name: str, description: str, properties: dict[str, Any],
              required: list[str]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


def tool_schemas(
    names: Iterable[str], *, tables: Iterable[str] | None = None
) -> list[dict[str, Any]]:
    """Function specs for the named tools, in the order given. An unknown name is an error.

    ``tables``, when given, narrows ``read_records``'s ``table`` (its enum and its column
    description) to those tables, within ``READABLE_TABLES``: the step's readable tables
    (``StepView.readable``), so the model is shown only what its token lets it read
    (Task 15 review I1). Other tools are untouched.

    Each spec is a deep copy: a caller may annotate it without changing the module's
    shared specs (deferred minor M6 of Task 2)."""
    readable = None if tables is None else frozenset(tables)
    out = []
    for name in names:
        if name not in _SPECS:
            raise KeyError(f"no schema for tool {name!r}")
        description, properties, required = copy.deepcopy(_SPECS[name])
        if name == "read_records" and readable is not None:
            properties["table"] = _tables(
                READ_TABLE_TEXT, (t for t in READABLE_TABLES if t in readable)
            )
        out.append(_function(name, description, properties, required))
    return out


def finish_schema(outcomes: Iterable[str]) -> dict[str, Any]:
    """The tool that ends a step, naming one of the step's outcomes."""
    return _function(
        FINISH_TOOL,
        "End the current work step and state the result.",
        {
            "outcome": {"type": "string", "enum": list(outcomes),
                        "description": "Result of the step."},
            "note": _str("Short note on the work done."),
            "condition": _str("At a check that compares figures, with outcome pass: the"
                              " condition checked, written over the figures read, e.g."
                              " '7350 <= 9120 - 480'; the platform evaluates it."),
        },
        ["outcome"],
    )
