"""Reads: read_records and search_kb. They write nothing and record no event."""

from __future__ import annotations

import unicodedata
from typing import Any

from tonomyx.tools.core.context import (
    CoreContext,
    check_table,
    reading,
    require_read,
    require_tool,
    select_rows,
)
from tonomyx.tools.errors import ArgumentError

# Said with an empty read that had conditions (layer 2: a read by a guessed name found
# nothing and the model gave up instead of reading wider).
NOTHING_FOUND = (
    "No row matches. Read again with fewer conditions, or with an empty where to see every"
    " row of the table."
)


def read_records(ctx: CoreContext, *, table: str, where: dict[str, Any]) -> dict[str, Any]:
    """Rows of a core table matching ``where``, of this case or of an earlier, closed case
    of the opening data (read only: no tool writes those), never of another case.

    A text value matches a text column ignoring case; when no row matches so, the rows
    whose column contains the text (ignoring case) are returned; a key column (a primary or
    foreign key) is matched whole. Other values are exact."""
    require_tool(ctx, "read_records")
    check_table(table)
    require_read(ctx, table)
    if not isinstance(where, dict):
        raise ArgumentError("where must be an object of column: value")
    with reading(ctx) as cur:
        rows = select_rows(cur, ctx, table, where, with_history=True, text_match="ignore_case")
        if not rows and any(isinstance(v, str) for v in where.values()):
            rows = select_rows(cur, ctx, table, where, with_history=True, text_match="contains")
        if not rows and where:
            return {"rows": rows, "note": NOTHING_FOUND}
        return {"rows": rows}


def _fold(value: str) -> str:
    """Case-fold and strip accents, so a query matches regardless of diacritics."""
    stripped = unicodedata.normalize("NFD", value).replace("\u0111", "d").replace("\u0110", "D")
    return "".join(c for c in stripped if unicodedata.category(c) != "Mn").casefold()


def search_kb(ctx: CoreContext, *, query: str) -> dict[str, Any]:
    """Knowledge articles (``kb_article``) whose code, title or field contains the query."""
    require_tool(ctx, "search_kb")
    require_read(ctx, "kb_article")
    needle = _fold(query or "").strip()
    with reading(ctx) as cur:
        articles = select_rows(cur, ctx, "kb_article", {})
    return {
        "articles": [
            a
            for a in articles
            if any(needle in _fold(a[column]) for column in ("kb_id", "title", "domain"))
        ]
    }
