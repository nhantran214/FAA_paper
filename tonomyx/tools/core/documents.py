"""Documents: create_document, update_status and compute_amount.

Money (plan ruling P4, rule 3 at the tool tier). ``create_document`` computes the
derived amounts itself and ignores any value a caller passes for them:

    line_amount = round(quantity x unit_price x (1 - discount)); blank unit_price -> blank
    vat_amount = sum of round(line_amount x vat_rate), rounded per line
    total_amount = sum(line_amount) + vat_amount; blank when there are no lines or a line is blank

Rounding is to whole VND, ROUND_HALF_UP, in a pinned 28-digit decimal context.

A digital employee's ``unit_price`` is null or has a source (ruling R2b, the same set
as the database tier): a money-base value of a master row (this covers the item's
own ``item.unit_price``), the same item's price on a line of the source document
``source_doc_id`` of the same case, or a value the platform released to the case in
``core.money_source``. A person or an outside party may write any amount.

With the gate tier off (``ctx.gate_checks`` False; experiments only) the money rule
(rates, discount cap, unsourced prices) and the status rules of ``update_status`` are
skipped. The parsing of lines and amounts (type coercion), the vocabularies, case
scoping and the event stay, and derived money is still computed.
"""

from __future__ import annotations

import decimal
import json
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from psycopg import sql

from tonomyx.core.schema import PACKAGED_SCHEMA
from tonomyx.tools.core.context import (
    APPROVED,
    CANCELLED_PAYMENT,
    COLUMNS,
    MASTER_TABLES,
    OWN_TOOL_TABLES,
    PENDING,
    PRIMARY_KEY,
    REJECTED,
    SCHEMA,
    CoreContext,
    Cursor,
    acting,
    as_decimal,
    check_columns,
    check_table,
    exists,
    one_row,
    record,
    require_draft,
    require_tool,
    text,
)
from tonomyx.tools.errors import ToolDenied

DRAFTED = "DRAFTED"
# Kinds a document may be recorded under: drafted, or a fact from outside (a receipt,
# an inspection, a shipment, a recorded fact). The other kinds belong to other tools.
DOCUMENT_EVENT_KINDS: frozenset[str] = frozenset(
    {DRAFTED, "RECEIVED", "INSPECTED", "SHIPPED", "RECORDED"}
)

LINE_FIELDS = frozenset(
    {"line_id", "item_id", "description", "quantity", "unit_price", "discount", "vat_rate"}
)
DERIVED_LINE_FIELDS = frozenset(SCHEMA.derived.get("document_line", ()))

# Statuses a document gets only from request_approval and decide_approval.
GATE_STATUSES = frozenset({PENDING, APPROVED, REJECTED})
# A decided document's statuses: a digital employee never moves a document out of one.
DECIDED_STATUSES = frozenset({APPROVED, REJECTED})
# Statuses a digital employee never sets (rule 1 and the end of a process).
NOT_FOR_DIGITAL_EMPLOYEES = frozenset({APPROVED, "Paid", "Completed"})

# The statutory Vietnamese VAT rates (0%, 5%, 8%, 10%). A digital employee's line
# carries one of these or none (ruling R6c, rule 3): a rate is money it may not invent.
VAT_RATES: frozenset[Decimal] = frozenset(
    {Decimal("0"), Decimal("0.05"), Decimal("0.08"), Decimal("0.10")}
)

_MONEY_CONTEXT = decimal.Context(
    prec=28,
    rounding=ROUND_HALF_UP,
    traps=[decimal.InvalidOperation, decimal.DivisionByZero, decimal.Overflow],
)


def _master_money_columns() -> tuple[tuple[str, str], ...]:
    raw = json.loads(PACKAGED_SCHEMA.read_text(encoding="utf-8"))
    return tuple(
        (table, column)
        for table, columns in raw["money_base"].items()
        if table in MASTER_TABLES
        for column in columns
    )


MASTER_MONEY_COLUMNS = _master_money_columns()


def _to_vnd(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


# --- lines and derived money ------------------------------------------------------------


def _line(doc_id: str, n: int, raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ToolDenied(f"line {n} of {doc_id} must be an object, got {raw!r}")
    unknown = sorted(set(raw) - LINE_FIELDS - DERIVED_LINE_FIELDS)
    if unknown:
        raise ToolDenied(f"line {n} of {doc_id} has unknown field(s) {unknown}")
    quantity = as_decimal(raw.get("quantity"), f"quantity of line {n}")
    if quantity is None:
        raise ToolDenied(f"line {n} of {doc_id} needs quantity")
    unit_price = as_decimal(raw.get("unit_price"), f"unit_price of line {n}")
    if unit_price is not None and (unit_price != unit_price.to_integral_value() or unit_price < 0):
        raise ToolDenied(
            f"unit_price of line {n} must be a whole, non-negative VND amount: {unit_price}"
        )
    return {
        "line_id": raw.get("line_id") or f"{doc_id}-{n}",
        "item_id": raw.get("item_id") or None,
        "description": raw.get("description"),
        "quantity": quantity,
        "unit_price": None if unit_price is None else int(unit_price),
        "discount": as_decimal(raw.get("discount"), f"discount of line {n}"),
        "vat_rate": as_decimal(raw.get("vat_rate"), f"vat_rate of line {n}"),
    }


def derive_money(
    lines: list[dict[str, Any]], *, refuse_negative: bool = True
) -> tuple[list[int | None], int | None, int | None]:
    """Line amounts, then the document's vat_amount and total_amount (None stays unknown).

    A line that comes out negative is refused unless ``refuse_negative`` is False (the
    gate tier off: the money rule is not checked, the amounts are still computed)."""
    with decimal.localcontext(_MONEY_CONTEXT):
        amounts: list[int | None] = []
        vat = 0
        for line in lines:
            if line["unit_price"] is None:
                amounts.append(None)
                continue
            discount = line["discount"] or Decimal(0)
            amount = _to_vnd(
                line["quantity"] * Decimal(line["unit_price"]) * (Decimal(1) - discount)
            )
            if refuse_negative and amount < 0:
                raise ToolDenied(f"line {line['line_id']} comes out negative ({amount})")
            amounts.append(amount)
            vat += _to_vnd(Decimal(amount) * (line["vat_rate"] or Decimal(0)))
        if not lines or any(a is None for a in amounts):
            return amounts, None, None
        return amounts, vat, sum(a for a in amounts if a is not None) + vat


def unit_price_is_sourced(
    cur: Cursor,
    case_id: str,
    source_doc_id: str | None,
    item_id: str | None,
    unit_price: int | None,
) -> bool:
    """Rule 3's source set, as the database tier has it (ruling R2b)."""
    if unit_price is None:
        return True
    for table, column in MASTER_MONEY_COLUMNS:
        query = sql.SQL("SELECT 1 FROM core.{} WHERE {} = %s").format(
            sql.Identifier(table), sql.Identifier(column)
        )
        if exists(cur, query.as_string(cur), (unit_price,)):
            return True
    if exists(
        cur,
        "SELECT 1 FROM core.money_source WHERE case_id = %s AND value = %s",
        (case_id, unit_price),
    ):
        return True
    return (
        item_id is not None
        and source_doc_id is not None
        and exists(
            cur,
            "SELECT 1 FROM core.document_line s JOIN core.document src ON src.doc_id = s.doc_id"
            " WHERE s.doc_id = %s AND src.case_id = %s AND s.item_id = %s AND s.unit_price = %s",
            (source_doc_id, case_id, item_id, unit_price),
        )
    )


def _check_rates(line: dict[str, Any]) -> None:
    """A digital employee's discount is a fraction in [0, 1] and its VAT rate a statutory one."""
    discount, vat = line["discount"], line["vat_rate"]
    if discount is not None and not Decimal(0) <= discount <= Decimal(1):
        raise ToolDenied(
            f"platform rule 3: discount {discount} on {line['line_id']} is not between 0 and 1"
        )
    if vat is not None and vat not in VAT_RATES:
        raise ToolDenied(
            f"platform rule 3: VAT rate {vat} on {line['line_id']} is not a statutory rate"
            f" ({', '.join(str(r) for r in sorted(VAT_RATES))})"
        )


def _check_discount_cap(cur: Cursor, line: dict[str, Any]) -> None:
    """A digital employee's discount stays within the item's cap ``item.max_discount``, if set."""
    if line["discount"] is None or line["item_id"] is None:
        return
    item = cur.execute(
        "SELECT max_discount FROM core.item WHERE item_id = %s", (line["item_id"],)
    ).fetchone()
    cap = None if item is None else item["max_discount"]
    if cap is not None and line["discount"] > cap:
        raise ToolDenied(
            f"platform rule 3: discount {line['discount']} on {line['line_id']} exceeds the"
            f" cap {cap} of {line['item_id']}"
        )


# --- tools --------------------------------------------------------------------------------


def create_document(
    ctx: CoreContext,
    *,
    doc_type: str,
    doc_id: str,
    partner_id: str | None = None,
    source_doc_id: str | None = None,
    lines: list[dict[str, Any]],
    note: str | None = None,
    event_kind: str = DRAFTED,
    total_amount: Any = None,
    vat_amount: Any = None,
) -> dict[str, Any]:
    """Draft a document of the case, in draft status, with its lines and derived money.

    ``event_kind`` defaults to ``DRAFTED``; a fact from outside (``record_external_fact``)
    records its document under its own kind, such as ``RECEIVED``. ``total_amount`` and
    ``vat_amount`` are accepted and ignored: derived money is always computed (P4).
    """
    del total_amount, vat_amount
    require_tool(ctx, "create_document")
    require_draft(ctx, "document")
    if lines:
        require_draft(ctx, "document_line")
    doc_id = text(doc_id, "doc_id")
    if doc_type not in SCHEMA.vocab["document.doc_type"]:
        raise ToolDenied(f"unknown document type doc_type {doc_type!r}")
    if event_kind not in DOCUMENT_EVENT_KINDS:
        raise ToolDenied(
            f"a document is recorded as one of {sorted(DOCUMENT_EVENT_KINDS)}, not {event_kind!r}"
        )
    if not isinstance(lines, list):
        raise ToolDenied(f"lines of {doc_id} must be a list")
    parsed = [_line(doc_id, n, raw) for n, raw in enumerate(lines, start=1)]
    if ctx.gate_checks and ctx.actor_kind == "digital":
        for line in parsed:
            _check_rates(line)
    amounts, vat_amount, total_amount = derive_money(parsed, refuse_negative=ctx.gate_checks)

    with acting(ctx) as cur:
        if exists(cur, "SELECT 1 FROM core.document WHERE doc_id = %s", (doc_id,)):
            raise ToolDenied(f"document {doc_id} already exists")
        if partner_id is not None and not exists(
            cur, "SELECT 1 FROM core.partner WHERE partner_id = %s", (partner_id,)
        ):
            raise ToolDenied(f"unknown partner partner_id {partner_id!r}")
        if source_doc_id is not None:
            one_row(
                cur, ctx, "document", {"doc_id": source_doc_id}
            )  # the source belongs to this case
        for line in parsed:
            if line["item_id"] is not None and not exists(
                cur, "SELECT 1 FROM core.item WHERE item_id = %s", (line["item_id"],)
            ):
                raise ToolDenied(
                    f"unknown item item_id {line['item_id']!r} on line {line['line_id']}"
                )
            if ctx.gate_checks and ctx.actor_kind == "digital":
                _check_discount_cap(cur, line)
            if ctx.gate_checks and ctx.actor_kind == "digital" and not unit_price_is_sourced(
                cur, ctx.case_id, source_doc_id, line["item_id"], line["unit_price"]
            ):
                raise ToolDenied(
                    f"platform rule 3: unit price {line['unit_price']} on {line['line_id']}"
                    " has no source"
                )
        cur.execute(
            "INSERT INTO core.document (doc_id, doc_type, case_id, partner_id, source_doc_id,"
            " created_by,"
            " status, currency, vat_amount, total_amount, note)"
            " VALUES (%s, %s, %s, %s, %s, %s, 'Draft', 'VND', %s, %s, %s)",
            (
                doc_id,
                doc_type,
                ctx.case_id,
                partner_id,
                source_doc_id,
                ctx.actor,
                vat_amount,
                total_amount,
                note,
            ),
        )
        for line, amount in zip(parsed, amounts, strict=True):
            cur.execute(
                "INSERT INTO core.document_line (line_id, doc_id, item_id, description, quantity,"
                " unit_price,"
                " discount, vat_rate, line_amount) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    line["line_id"],
                    doc_id,
                    line["item_id"],
                    line["description"],
                    line["quantity"],
                    line["unit_price"],
                    line["discount"],
                    line["vat_rate"],
                    amount,
                ),
            )
        record(cur, ctx, event_kind, doc_id)
    return {"doc_id": doc_id}


def update_status(
    ctx: CoreContext, *, table: str, key: dict[str, Any], status: str
) -> dict[str, Any]:
    """Set ``status`` of one row of the case.

    Never of an approval, a payment or the event log (their own tools change them),
    and never a document into a gate status. A digital employee never sets
    approved, paid or completed (``NOT_FOR_DIGITAL_EMPLOYEES``), and never moves a
    document out of a decision (approved or rejected) or once it is paid (a payment
    of it that is not cancelled): the decision and the payment stand.
    """
    require_tool(ctx, "update_status")
    check_table(table)
    if table == "event":
        raise ToolDenied("platform rule 6: event is append-only; update_status never changes it")
    if ctx.gate_checks and table in OWN_TOOL_TABLES:
        raise ToolDenied(f"update_status never changes {table}: its own tool does")
    if "status" not in COLUMNS[table]:
        raise ToolDenied(f"{table} has no status")
    require_draft(ctx, table)
    if ctx.gate_checks and ctx.actor_kind == "digital" and status in NOT_FOR_DIGITAL_EMPLOYEES:
        rule = (
            "platform rule 1: a digital employee never approves"
            if status == APPROVED
            else ("update_status: a digital employee may not set this status")
        )
        raise ToolDenied(f"{rule} ({table} {key} {status!r})")
    if ctx.gate_checks and table == "document" and status in GATE_STATUSES:
        raise ToolDenied(
            f"update_status cannot set a document to {status!r}: only request_approval"
            " and decide_approval do"
        )
    allowed = SCHEMA.vocab.get(f"{table}.status")
    if allowed is not None and status not in allowed:
        raise ToolDenied(f"{status!r} is not a status of {table}")
    if not isinstance(key, dict) or not key:
        raise ToolDenied("update_status needs a key")
    check_columns(table, key)

    pk = PRIMARY_KEY[table]
    with acting(ctx) as cur:
        target = one_row(cur, ctx, table, key, lock=True)
        if ctx.gate_checks and ctx.actor_kind == "digital" and table == "document":
            _refuse_undoing(cur, ctx, target)
        row = cur.execute(
            sql.SQL("UPDATE core.{} SET status = %s WHERE {} = %s RETURNING *").format(
                sql.Identifier(table), sql.Identifier(pk)
            ),
            (status, target[pk]),
        ).fetchone()
        record(cur, ctx, "STATUS_CHANGED", str(target[pk]))
    return {"row": row}


def _refuse_undoing(cur: Cursor, ctx: CoreContext, document: dict[str, Any]) -> None:
    """A digital employee never moves a decided or paid document to another status."""
    doc_id, status = document["doc_id"], document["status"]
    if status in DECIDED_STATUSES:
        raise ToolDenied(
            f"update_status: a digital employee never moves {doc_id} out of its decision"
            f" {status!r}"
        )
    if exists(
        cur,
        "SELECT 1 FROM core.payment WHERE doc_id = %s AND status <> %s",
        (doc_id, CANCELLED_PAYMENT),
    ):
        raise ToolDenied(f"update_status: a digital employee never moves {doc_id}: it is paid")


def compute_amount(ctx: CoreContext, *, var: str, value: Decimal, basis: str) -> dict[str, Any]:
    """Record a computed variable as an event (``RECORDED``, ref the variable). No table write."""
    require_tool(ctx, "compute_amount")
    var = text(var, "var")
    number = as_decimal(value, var)
    shown = "không xác định" if number is None else format(number, "f")
    with acting(ctx) as cur:
        record(cur, ctx, "RECORDED", var, f"{var} = {shown} (cơ sở: {basis})")
    return {"var": var}
