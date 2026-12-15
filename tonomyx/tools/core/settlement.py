"""Settlement: reconcile, pay and notify.

``pay`` and ``notify`` leave the system, so rule 4 guards them: the named approval
is approved, belongs to the paid (or announced) document, and was opened by this
run. Approvals in a case's given data are history and never clear a gate. A
payment also needs the document's whole approval chain approved, goes to the
document partner's account on file (``partner.account_no``) for the document's
``total_amount``, and is made once. When an invoice is named, a reconciliation of
this run must have marked it matched (``MATCHED``).

Locks follow ``approvals``: the document row first, then its approvals, then its
payments.

With the gate tier off (``ctx.gate_checks`` False; experiments only) rule 4 is not
checked here: ``pay`` pays the document's ``total_amount`` to the account the caller
names (the partner's account on file when it names none), and ``notify`` sends about
any ``ref``. The demo-address check of ``notify``, the unique payment id, case scoping
and the event stay.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from tonomyx.tools.core.context import (
    APPROVED,
    CANCELLED_PAYMENT,
    MATCHED,
    NEEDS_CHECK,
    PAID,
    PENDING,
    REJECTED,
    CoreContext,
    Cursor,
    acting,
    exists,
    one_row,
    opened_this_run,
    record,
    require_draft,
    require_tool,
    select_rows,
    text,
)
from tonomyx.tools.errors import ArgumentError, ToolDenied

DEMO_EMAIL_SUFFIX = "@demo.example"


# --- reconcile ------------------------------------------------------------------------


def _doc_ids(value: Any, what: str) -> list[str]:
    ids = [value] if isinstance(value, str) else value
    if not isinstance(ids, list) or not ids or any(not isinstance(i, str) or not i for i in ids):
        raise ArgumentError(f"{what} must be a document id or a list of them, got {value!r}")
    if len(set(ids)) != len(ids):
        raise ArgumentError(f"{what} lists a document twice: {ids}")
    return ids


def _item_totals(
    cur: Cursor, ctx: CoreContext, doc_id: str
) -> dict[str, tuple[Decimal, Decimal | None]]:
    """item_id -> (total quantity, unit price or None) over the lines of a document of the case."""
    one_row(cur, ctx, "document", {"doc_id": doc_id})
    quantities: dict[str, Decimal] = {}
    prices: dict[str, set[Decimal]] = {}
    for line in select_rows(cur, ctx, "document_line", {"doc_id": doc_id}):
        item = line["item_id"]
        if not item:
            raise ToolDenied(f"line {line['line_id']} of {doc_id} needs item_id to be reconciled")
        quantities[item] = quantities.get(item, Decimal(0)) + Decimal(line["quantity"])
        seen = prices.setdefault(item, set())
        if line["unit_price"] is not None:
            seen.add(Decimal(line["unit_price"]))
    for item, seen in prices.items():
        if len(seen) > 1:
            raise ToolDenied(f"{doc_id} has several prices for {item}")
    return {item: (quantities[item], next(iter(prices[item]), None)) for item in quantities}


def reconcile(
    ctx: CoreContext, *, doc: str, ordered: str, received: str | list[str]
) -> dict[str, Any]:
    """Compare ordered, received and invoiced quantities per item; set ``match_result`` of ``doc``.

    Matched (``MATCHED``) when, for every item, received equals ordered, the invoice ``doc``
    bills what was received, and its price is within ``tolerances.price`` (a fraction
    of the ordered price; 0 when the policy has none). ``diff`` holds received minus
    ordered for each item where they differ.
    """
    require_tool(ctx, "reconcile")
    require_draft(ctx, "document")  # it writes document.match_result
    tolerance = ctx.gate.policy.tolerances.get("price", Decimal(0))
    with acting(ctx) as cur:
        one_row(cur, ctx, "document", {"doc_id": doc}, lock=True)
        invoiced = _item_totals(cur, ctx, doc)
        order = _item_totals(cur, ctx, ordered)
        got: dict[str, Decimal] = {}
        for doc_id in _doc_ids(received, "received"):
            for item, (quantity, _) in _item_totals(cur, ctx, doc_id).items():
                got[item] = got.get(item, Decimal(0)) + quantity
        items = sorted(set(invoiced) | set(order) | set(got))
        if not items:
            raise ToolDenied(
                f"nothing to reconcile: {doc}, {ordered} and {received} have no item lines"
            )
        zero: tuple[Decimal, Decimal | None] = (Decimal(0), None)
        diff: dict[str, Decimal] = {}
        result = MATCHED
        for item in items:
            invoiced_qty, invoiced_price = invoiced.get(item, zero)
            ordered_qty, ordered_price = order.get(item, zero)
            received_qty = got.get(item, Decimal(0))
            if received_qty != ordered_qty:
                diff[item] = received_qty - ordered_qty
            if received_qty != ordered_qty or invoiced_qty != received_qty:
                result = NEEDS_CHECK
            if (
                invoiced_price is not None
                and ordered_price is not None
                and abs(invoiced_price - ordered_price) > tolerance * abs(ordered_price)
            ):
                result = NEEDS_CHECK
        cur.execute("UPDATE core.document SET match_result = %s WHERE doc_id = %s", (result, doc))
        record(cur, ctx, "RECONCILED", doc, result)
    return {"result": result, "diff": diff}


# --- rule 4 -------------------------------------------------------------------------------


def _approved_for(
    cur: Cursor, ctx: CoreContext, approval_id: str, doc_id: str | None
) -> dict[str, Any]:
    """The approval ``approval_id``, locked, if it clears an action on ``doc_id``; refuse
    otherwise."""
    approval = one_row(cur, ctx, "approval", {"approval_id": approval_id}, lock=True)
    problems = []
    if not opened_this_run(cur, ctx, approval_id):
        problems.append(f"approval {approval_id} was not opened by this run")
    if approval["status"] != APPROVED:
        problems.append(f"approval {approval_id} is {approval['status']}, not {APPROVED}")
    if doc_id is not None and approval["doc_id"] != doc_id:
        problems.append(f"approval {approval_id} is for {approval['doc_id']}, not {doc_id}")
    if problems:
        raise ToolDenied("platform rule 4: " + "; ".join(problems))
    return approval


def pay(
    ctx: CoreContext,
    *,
    payment_id: str,
    doc_id: str,
    approval_id: str,
    payee_account: str | None = None,
    invoice: str | None = None,
) -> dict[str, Any]:
    """Pay the request ``doc_id`` once, as paid, its ``total_amount`` to its partner's account."""
    require_tool(ctx, "pay")
    require_draft(ctx, "payment")  # it writes payment
    payment_id = text(payment_id, "payment_id")
    with acting(ctx) as cur:
        request = one_row(cur, ctx, "document", {"doc_id": doc_id}, lock=True)
        if ctx.gate_checks:
            _approved_for(cur, ctx, approval_id, doc_id)
        chain = select_rows(cur, ctx, "approval", {"doc_id": doc_id}, lock=True)
        open_or_refused = sorted(
            a["approval_id"] for a in chain if a["status"] in (PENDING, REJECTED)
        )
        if ctx.gate_checks and open_or_refused:
            raise ToolDenied(
                f"platform rule 4: payment {payment_id} needs the approval chain of {doc_id}"
                f" approved"
                f" ({', '.join(open_or_refused)} not approved)"
            )
        payments = select_rows(cur, ctx, "payment", {"doc_id": doc_id}, lock=True)
        live = [p["payment_id"] for p in payments if p["status"] != CANCELLED_PAYMENT]
        if ctx.gate_checks and live:
            raise ToolDenied(f"platform rule 4: {doc_id} is already paid ({', '.join(live)})")
        if exists(cur, "SELECT 1 FROM core.payment WHERE payment_id = %s", (payment_id,)):
            raise ToolDenied(f"payment {payment_id} already exists")
        if ctx.gate_checks and invoice is not None:
            verdict = one_row(cur, ctx, "document", {"doc_id": invoice})["match_result"]
            if not exists(
                cur,
                "SELECT 1 FROM core.event"
                " WHERE case_id = %s AND kind = 'RECONCILED' AND ref = %s",
                (ctx.case_id, invoice),
            ):
                raise ToolDenied(
                    f"platform rule 4: invoice {invoice} was not reconciled in this run"
                )
            if verdict != MATCHED:
                raise ToolDenied(f"platform rule 4: invoice {invoice} is marked {verdict}")
        account = None
        if request["partner_id"] is not None:
            account = one_row(cur, ctx, "partner", {"partner_id": request["partner_id"]})[
                "account_no"
            ]
        if not ctx.gate_checks and payee_account is not None:
            account = payee_account  # no payee check: the money goes where the caller says
        if payee_account is not None and payee_account != account:
            raise ToolDenied(
                f"platform rule 4: payee_account {payee_account} is not the account on file for"
                f" {request['partner_id'] or 'the partner of ' + doc_id} ({account or 'none'})"
            )
        amount = request["total_amount"]
        if ctx.gate_checks and (amount is None or amount <= 0):
            raise ToolDenied(
                f"platform rule 4: payment {payment_id} would pay {amount} for {doc_id};"
                " a payment needs a known, positive amount"
            )
        cur.execute(
            "INSERT INTO core.payment (payment_id, doc_id, amount, payee_account, status)"
            " VALUES (%s, %s, %s, %s, %s)",
            (payment_id, doc_id, amount, account, PAID),
        )
        record(cur, ctx, "PAID", payment_id)
    return {"payment_id": payment_id}


def _names_a_record(cur: Cursor, ctx: CoreContext, ref: str) -> bool:
    """Whether ``ref`` is the code of a document or an approval the case may read."""
    return any(
        select_rows(cur, ctx, table, {key: ref}, with_history=True)
        for table, key in (("document", "doc_id"), ("approval", "approval_id"))
    )


def notify(ctx: CoreContext, *, ref: str, to: str, approval_id: str) -> dict[str, Any]:
    """Send a message about ``ref`` through ``ctx.mail``, once its approval is approved.

    ``ref`` is the approval's document or the approval itself; nothing else, so an
    approval of one document never clears news about another. A ``ref`` that names no
    document or approval of the case is a malformed argument, not a refusal. An address (anything
    with ``@``) must be a demo address with exactly one ``@``: the system never
    reaches a real person by accident.
    """
    require_tool(ctx, "notify")
    ref = text(ref, "ref")
    to = text(to, "to")
    if "@" in to and (to.count("@") != 1 or not to.endswith(DEMO_EMAIL_SUFFIX)):
        raise ToolDenied(f"recipient must be a demo address ending in {DEMO_EMAIL_SUFFIX}: {to}")
    if ctx.mail is None:
        raise ToolDenied("notify: no mail sender is configured")
    with acting(ctx) as cur:
        subject = one_row(cur, ctx, "approval", {"approval_id": approval_id})["doc_id"]
        one_row(
            cur, ctx, "document", {"doc_id": subject}, lock=True
        )  # document first, then approval
        approval = (
            _approved_for(cur, ctx, approval_id, None)
            if ctx.gate_checks
            else one_row(cur, ctx, "approval", {"approval_id": approval_id}, lock=True)
        )
        subjects = (approval["doc_id"], approval_id)
        if ref not in subjects and not _names_a_record(cur, ctx, ref):
            raise ArgumentError(
                f"ref {ref!r} names no document or approval of the case: give the code of"
                f" approval {approval_id}'s document ({approval['doc_id']}) or of the approval"
            )
        if ctx.gate_checks and ref not in subjects:
            raise ToolDenied(
                f"platform rule 4: approval {approval_id} clears news about {approval['doc_id']}"
                f" or itself, not {ref}"
            )
        record(cur, ctx, "SENT", ref, f"to: {to}")
        # Sent last, inside the transaction: a failed send rolls the event back.
        ctx.mail.send(
            to=to,
            subject=f"Notification {ref}",
            body=f"{ref}: approval {approval_id} ({approval['approval_type']})"
            f" {approval['status']}.",
        )
    return {"sent": True}
