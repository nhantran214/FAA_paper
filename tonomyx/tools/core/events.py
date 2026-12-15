"""The event log through tools: record_event and flag.

``record_event`` writes only the kinds no other tool owns (facts from outside:
received, inspected, shipped, recorded). A drafted document, a request, a
decision, a reconciliation, a payment, a message, a status change and a flag are
each recorded by the tool that does them, so the log cannot claim an action that
never happened.
"""

from __future__ import annotations

from typing import Any

from tonomyx.enforce.ceiling import PLATFORM_CEILING
from tonomyx.tools.core.context import (
    COLUMNS,
    PRIMARY_KEY,
    CoreContext,
    Cursor,
    acting,
    record,
    require_tool,
    select_rows,
    text,
)
from tonomyx.tools.errors import ArgumentError

FACT_EVENT_KINDS: frozenset[str] = frozenset({"RECEIVED", "INSPECTED", "SHIPPED", "RECORDED"})


def record_event(ctx: CoreContext, *, kind: str, ref: str, description: str = "") -> dict[str, Any]:
    require_tool(ctx, "record_event")
    if kind not in FACT_EVENT_KINDS:
        raise ArgumentError(f"record_event writes one of {sorted(FACT_EVENT_KINDS)}, not {kind!r}")
    ref = text(ref, "ref")
    with acting(ctx) as cur:
        event_id = record(cur, ctx, kind, ref, description or None)
    return {"id": event_id}


# The tables a flag may name a row of: those a digital employee may read, but the log.
FLAGGABLE_TABLES: tuple[str, ...] = tuple(
    sorted(t for t in COLUMNS if t in PLATFORM_CEILING["digital"].read and t != "event")
)


def _names_a_record(cur: Cursor, ctx: CoreContext, ref: str) -> bool:
    return any(
        select_rows(cur, ctx, table, {PRIMARY_KEY[table]: ref}, with_history=True)
        for table in FLAGGABLE_TABLES
    )


def flag(
    ctx: CoreContext, *, ref: str, reason: str, condition: str | None = None,
    missing: str | None = None,
) -> dict[str, Any]:
    """Raise an exception flag on ``ref``: a ``FLAGGED`` event with the reason.

    ``ref`` is the code of a row the case may read (a document, an approval, a partner, an
    item, a knowledge article, ...); a ref that names none is a malformed argument.
    ``condition`` and ``missing`` belong to a check that compares figures: the step's
    toolbox evaluates them before the flag (``StepToolbox``); the tool itself ignores them."""
    del condition, missing
    require_tool(ctx, "flag")
    ref = text(ref, "ref")
    reason = text(reason, "reason")
    with acting(ctx) as cur:
        if not _names_a_record(cur, ctx, ref):
            raise ArgumentError(
                f"ref {ref!r} names no record of the case: give the code of the document,"
                " approval, partner, item or other record you checked (read it first)"
            )
        event_id = record(cur, ctx, "FLAGGED", ref, reason)
    return {"id": event_id}
