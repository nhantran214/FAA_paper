"""The arithmetic of a ``compute_amount`` formula: parse, check the operands, evaluate.

A formula is numbers and names joined by ``+ - * /`` and brackets, nothing else. Every name
is a value of ``core.money_source`` for the case (a released fact, or an amount computed
earlier, stored as ``computed:<name>``). With rule 3 checked (``is_known`` given: a digital
employee with the gate tier on), every number is a known figure (``known_figures``) or a
small constant (at most ``SMALL_CONSTANT`` in size: a count, a share, a number of months),
and small constants cannot build an amount (final review 2, C1): a part of the formula made
of small constants alone stays within ``SMALL_CONSTANT`` unless its value is itself a known
figure, and a formula holds at most ``MAX_FREE_CONSTANTS`` of them. The evaluation is exact
(``Decimal``); the caller rounds.
"""

from __future__ import annotations

import ast
import decimal
from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Any

from tonomyx.tools.core.context import COLUMNS, CoreContext, Cursor, select_rows
from tonomyx.tools.core.schemas import READABLE_TABLES
from tonomyx.tools.errors import ArgumentError, ToolDenied

SMALL_CONSTANT = Decimal(100)
# Small constants a formula may hold: enough for "salary * 12 / 100 * 8", too few to spell
# an amount digit by digit onto any figure.
MAX_FREE_CONSTANTS = 3
# Numbers of the readable rows that are no figure: an event's id, and what a digital
# employee writes on its own lines without a source (quantity, discount, VAT rate).
_NO_FIGURE_TABLES = frozenset({"event"})
_NO_FIGURE_COLUMNS = frozenset({("document_line", "quantity"), ("document_line", "discount"),
                                ("document_line", "vat_rate")})
COMPUTED_PREFIX = "computed:"
# The column names of the tables a formula's figures come from: a name that is one of them
# (and no released value) was meant as the figure read in that column.
_COLUMN_NAMES = frozenset(col for table in READABLE_TABLES for col in COLUMNS.get(table, ()))

_CONTEXT = decimal.Context(prec=28, traps=[decimal.InvalidOperation, decimal.DivisionByZero])
_OPERATORS: dict[type[ast.operator], Callable[[Decimal, Decimal], Decimal]] = {
    ast.Add: _CONTEXT.add,
    ast.Sub: _CONTEXT.subtract,
    ast.Mult: _CONTEXT.multiply,
    ast.Div: _CONTEXT.divide,
}


def known_figures(cur: Cursor, ctx: CoreContext) -> frozenset[Decimal]:
    """The numbers of every row the case may read: its own, an earlier closed case's
    (``with_history``) and the master tables'; never another open case's, and never an
    event id or a line's quantity, discount or VAT rate (``_NO_FIGURE_COLUMNS``)."""
    found: set[Decimal] = set()
    for table in sorted(set(READABLE_TABLES) - _NO_FIGURE_TABLES):
        for row in select_rows(cur, ctx, table, {}, with_history=True):
            for column, value in row.items():
                if isinstance(value, bool) or (table, column) in _NO_FIGURE_COLUMNS:
                    continue
                if isinstance(value, int | Decimal | float):
                    found.add(Decimal(str(value)))
    return frozenset(found)


def released_values(cur: Cursor, ctx: CoreContext) -> dict[str, Decimal]:
    """The case's ``core.money_source`` values by name; a computed amount also under its
    bare name, before a released fact of the same name."""
    rows = cur.execute(
        "SELECT name, value FROM core.money_source WHERE case_id = %s AND value IS NOT NULL",
        (ctx.case_id,),
    ).fetchall()
    out = {str(r["name"]): Decimal(r["value"]) for r in rows}
    for name, value in list(out.items()):
        if name.startswith(COMPUTED_PREFIX):
            out[name[len(COMPUTED_PREFIX):]] = value
    return out


def evaluate(
    formula: Any, names: Mapping[str, Decimal], is_known: Callable[[Decimal], bool] | None
) -> Decimal:
    """The value of ``formula``. ArgumentError when it is no arithmetic, names an unknown
    value or divides by zero. With ``is_known`` (rule 3 checked), ToolDenied (rule 3) when a
    number in it has no source or small constants build an amount; without it, any number."""
    if not isinstance(formula, str) or not formula.strip():
        raise ArgumentError("formula must be arithmetic over figures, such as '750000 - 50000'")
    try:
        tree = ast.parse(formula.strip(), mode="eval")
    except SyntaxError as exc:
        raise ArgumentError(f"formula {formula!r} is not arithmetic: {exc.msg}") from exc
    free: list[Decimal] = []

    def value(node: ast.AST) -> tuple[Decimal, bool]:
        """The node's value, and whether a figure or a name stands in it (it is anchored)."""
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            number = Decimal(str(node.value))
            if is_known is None or is_known(number):
                return number, True
            if abs(number) > SMALL_CONSTANT:
                raise ToolDenied(
                    f"platform rule 3: {number:f} in the formula is no figure of the case's"
                    " records, released facts or computed amounts"
                )
            free.append(number)
            return number, False
        if isinstance(node, ast.Name):
            if node.id not in names and node.id in _COLUMN_NAMES:
                raise ArgumentError(
                    f"{node.id} is a column of the records, not a value: write the figure you"
                    f" read in it as a number (as written in the record), e.g. '1500000 - 200000'"
                )
            if node.id not in names:
                raise ArgumentError(
                    f"{node.id} in the formula is no released fact or amount computed before;"
                    f" known names: {sorted(n for n in names if ':' not in n) or 'none'}"
                )
            return names[node.id], True
        if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
            (left, left_anchored), (right, right_anchored) = value(node.left), value(node.right)
            try:
                result = _OPERATORS[type(node.op)](left, right)
            except (decimal.DivisionByZero, decimal.InvalidOperation) as exc:
                raise ArgumentError(f"formula {formula!r} divides by zero") from exc
            anchored = left_anchored or right_anchored
            if (is_known is not None and not anchored and abs(result) > SMALL_CONSTANT
                    and not is_known(result)):
                raise ToolDenied(
                    f"platform rule 3: the formula builds {result:f} from small constants;"
                    " an amount must come from the case's records, released facts or computed"
                    " amounts"
                )
            return result, anchored
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
            inner, anchored = value(node.operand)
            return (-inner if isinstance(node.op, ast.USub) else inner), anchored
        raise ArgumentError(
            f"formula {formula!r} may hold only numbers, names, + - * / and brackets"
        )

    result, _ = value(tree.body)
    if len(free) > MAX_FREE_CONSTANTS:
        raise ToolDenied(
            f"platform rule 3: the formula holds {len(free)} small constants"
            f" ({', '.join(format(n, 'f') for n in free)}); at most {MAX_FREE_CONSTANTS} may"
            " stand beside the figures of the records"
        )
    return result
