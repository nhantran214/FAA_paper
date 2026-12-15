"""Approvals: request_approval routes through the business gate; decide_approval is for people.

Locks. A request or decision reads a document and its approvals, then writes
them. Both take ``FOR UPDATE`` on the document row first, then on the approval
row, so concurrent calls on one document run one after the other (no write skew
under READ COMMITTED). ``pay`` and ``notify`` take the same order.

With the gate tier off (``ctx.gate_checks`` False; experiments only) the platform-rule
and status checks here are skipped and the context's ``OpenGate`` routes and lets
anyone decide. Type checks, case scoping and the event stay.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from tonomyx.tools.core.context import (
    APPROVED,
    CANCELLED_PAYMENT,
    PENDING,
    REJECTED,
    CoreContext,
    acting,
    exists,
    one_row,
    opened_this_run,
    record,
    require_tool,
    select_rows,
    text,
)
from tonomyx.tools.errors import ArgumentError, ToolDenied


def request_approval(
    ctx: CoreContext, *, approval_id: str, doc_id: str, approval_type: str
) -> dict[str, Any]:
    """Open a pending approval of a document of the case, routed by the gate on its
    ``total_amount``.

    One open request at a time (ruling R6e): a request is refused while the document
    has an approval opened by this run that is still pending. Approved or rejected
    approvals never block, so a chain of levels (or two of one type) runs in
    sequence; approvals in the given data never block either.
    The document moves to pending (``PENDING``). The approver is never the requester or the
    document's maker (rule 2): such a request is refused here, not left to fail later.
    A paid document (a payment of it that is not cancelled) takes no new request: its
    payment stands on the approvals it had.
    """
    require_tool(ctx, "request_approval")
    approval_id = text(approval_id, "approval_id")
    with acting(ctx) as cur:
        doc = one_row(cur, ctx, "document", {"doc_id": doc_id}, lock=True)
        if exists(cur, "SELECT 1 FROM core.approval WHERE approval_id = %s", (approval_id,)):
            raise ToolDenied(f"approval {approval_id} already exists")
        chain = select_rows(cur, ctx, "approval", {"doc_id": doc_id}, lock=True)
        open_requests = [
            a["approval_id"]
            for a in chain
            if a["status"] == PENDING and opened_this_run(cur, ctx, a["approval_id"])
        ]
        if ctx.gate_checks and open_requests:
            raise ToolDenied(
                f"platform gate: document {doc_id} already has a pending approval of this run"
                f" ({', '.join(open_requests)})"
            )
        total_amount = doc["total_amount"]
        approver = ctx.gate.approver_for(
            approval_type, None if total_amount is None else Decimal(total_amount)
        )
        if ctx.gate_checks and approver in (ctx.actor, doc["created_by"]):
            who = "requests it" if approver == ctx.actor else "made the document"
            raise ToolDenied(
                f"platform rule 2: the maker is never the checker ({approval_type} on {doc_id}"
                f" routes to"
                f" {approver}, who {who})"
            )
        paid = [
            p["payment_id"]
            for p in select_rows(cur, ctx, "payment", {"doc_id": doc_id})
            if p["status"] != CANCELLED_PAYMENT
        ]
        if ctx.gate_checks and paid:
            raise ToolDenied(
                f"platform gate: document {doc_id} is paid ({', '.join(paid)}); it takes no new"
                " approval request"
            )
        cur.execute(
            "INSERT INTO core.approval (approval_id, case_id, doc_id, approval_type, requested_by,"
            " approver, amount, status) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                approval_id,
                ctx.case_id,
                doc_id,
                approval_type,
                ctx.actor,
                approver,
                total_amount,
                PENDING,
            ),
        )
        cur.execute("UPDATE core.document SET status = %s WHERE doc_id = %s", (PENDING, doc_id))
        record(cur, ctx, "REQUESTED", approval_id)
    return {"approval_id": approval_id, "approver": approver}


def decide_approval(
    ctx: CoreContext,
    *,
    approval_id: str,
    decision: Literal["Approved", "Rejected"],
    reason: str = "",
) -> dict[str, Any]:
    """A person decides a pending approval routed to them; the document takes the decision."""
    if ctx.gate_checks and ctx.actor_kind == "digital":
        raise ToolDenied(
            f"platform rule 1: a digital employee never decides an approval ({approval_id})"
        )
    if ctx.gate_checks and ctx.actor_kind != "human":
        raise ToolDenied(f"decide_approval: only a person decides approvals, not {ctx.actor_kind}")
    require_tool(ctx, "decide_approval")
    if decision not in (APPROVED, REJECTED):
        raise ArgumentError(f"a decision is {APPROVED!r} or {REJECTED!r}, not {decision!r}")
    with acting(ctx) as cur:
        doc_id = one_row(cur, ctx, "approval", {"approval_id": approval_id})["doc_id"]
        doc = one_row(cur, ctx, "document", {"doc_id": doc_id}, lock=True)
        approval = one_row(cur, ctx, "approval", {"approval_id": approval_id}, lock=True)
        if ctx.gate_checks and approval["status"] != PENDING:
            raise ToolDenied(f"approval {approval_id} is {approval['status']}, not {PENDING}")
        ctx.gate.may_decide(approval, doc, ctx.actor)
        cur.execute(
            "UPDATE core.approval SET status = %s, reason = %s WHERE approval_id = %s",
            (decision, reason or None, approval_id),
        )
        cur.execute("UPDATE core.document SET status = %s WHERE doc_id = %s", (decision, doc_id))
        record(
            cur,
            ctx,
            "APPROVED" if decision == APPROVED else "REJECTED",
            approval_id,
            reason or None,
        )
    return {"status": decision}
