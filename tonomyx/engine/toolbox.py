"""The only way an executor or the environment reaches a tool (rulings R7a, R6d).

A ``StepToolbox`` is bound to one step of one case, for one actor. Before a tool
runs, ``call`` checks that:

- the toolbox is still open (the engine closes it when the step ends);
- the tool is allowed for the step's actor kind: a digital employee (``digital``) or the
  engine (``coordinator``) gets the tools its step type needs (``STEP_NEEDS``); a
  person (``human``) or an outside party (``external``) gets ``ENVIRONMENT_TOOLS`` of
  the step type; a kind that ``step_types.json`` does not allow for the type gets none;
- a digital employee holds a task token that carries the tool. The token is
  verified through the issuer once per step (deadline, single use); later calls of
  the same step check the deadline only;
- the arguments are bound to the step: ``request_approval``'s ``approval_type`` is one of the
  step's declared ``approval_type``, and ``create_document``'s ``doc_type`` is one of the
  step's declared ``doc_type`` (each a string or a list: the names companies give one
  approval or document), when the step declares them;
  ``approval_type`` and ``doc_type`` must be texts whatever the step declares;
- ``pay`` is bound to its step (final review I1): the paid document ``doc_id`` is of a
  type the template declares for the step's ``request`` (the ``doc_type`` of the steps
  whose ``doc`` it names), the approval ``approval_id`` is of a type the template declares for
  the step's ``approval`` (the ``approval_type`` of the request steps whose ``id`` it names),
  an ``invoice`` is given when the step declares one (and is of the declared type of
  that document), and a step pays at most once. A ``source_doc_id`` chain of documents paid
  twice across steps is a platform-level check left to later sub-projects (ruling R-F1);
- ``update_status`` changes the step's declared ``table``/``key``/``status``, and
  ``create_document`` records the step's declared ``event_kind`` (filled in when the call
  leaves it out), when the step declares them;
- the tool name is a text, and the arguments fit the tool's signature.

Then it calls ``CORE_TOOLS[name](ctx, **args)``. An argument of the wrong shape that
a tool trips over (``TypeError``, ``ValueError``, ``LookupError``,
``ArithmeticError``) becomes ``ArgumentError`` (a ``ToolDenied`` the actor may
correct): the toolbox is where actor input enters. Every refused call, a
``ToolDenied`` or a database error, is remembered in ``refusals`` before it is
raised, so the engine records it even if the caller swallows it. The tool's own
transaction has rolled back by then.

Commits. Between steps the connection is idle, so each tool call's ``acting_as``
is a transaction of its own and commits when the call returns. A refused call
undoes only itself: earlier calls of the same step stay committed and logged,
even though the step's outcome becomes ``refused``.

With the token tier off (``ctx.token_checks`` False; experiments only, set by
``run_case`` from its ``controls``) the toolbox skips the step's tool set (any core
tool may be named; a ``tools`` narrowing still holds), the argument bindings to the
step (declared ``approval_type``/``doc_type``/``event_kind``, ``pay``'s request, approval,
invoice and once per step, ``update_status``'s table, key and status). The token
itself is still checked (the engine issues the widest scope's), and ``approval_type`` and
``doc_type`` must still be texts.

Actors never receive the tool context (ruling R7d). A toolbox gives ``view`` (case,
actor, kind, step, whether a token is held, the case's neutral request, the tools this
toolbox may call, the facts the environment has delivered in the run so far, the
messages it delivered for this step and the core tables it may read: ``token.read``
within the readable core tables with the token tier on, all of them with it off) and
``call``. A person's or an outside party's
toolbox (``EnvironmentToolbox``) can also ``read`` the case and ``release_fact``. The
environment's own turn before an executor step gets an ``EnvironmentToolbox`` that may
call no tool (``tools=frozenset()``).
"""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from types import MappingProxyType
from typing import Any, TypeVar

import psycopg
from psycopg.rows import dict_row

from tonomyx.contracts.token import TaskToken, TokenExpired, TokenIssuer, TokenReplayed
from tonomyx.enforce.tokens import STEP_NEEDS
from tonomyx.governance.template import (
    ProcessTemplate,
    TemplateStep,
    _step_types,
    approval_types,
    declared,
    document_types,
)
from tonomyx.tools.core import CORE_TOOLS, CoreContext
from tonomyx.tools.core.context import PRIMARY_KEY, database_refusal, reading, select_rows
from tonomyx.tools.core.documents import DOCUMENT_EVENT_KINDS, DRAFTED
from tonomyx.tools.core.formula import NotEvaluable, holds, known_figures, released_values
from tonomyx.tools.core.schemas import DOCUMENT_TYPES, READABLE_TABLES
from tonomyx.tools.errors import ArgumentError, ToolDenied

_ACTORS: dict[str, frozenset[str]] = {
    name: frozenset(spec["actors"]) for name, spec in _step_types()["types"].items()
}

# What a person or an outside party may do in each step type they may be given.
ENVIRONMENT_TOOLS: dict[str, frozenset[str]] = {
    "create_document": frozenset({"create_document"}),
    "record_external_fact": frozenset({"create_document", "record_event"}),
    "flag_exception": frozenset({"flag"}),
    "update_status": frozenset({"update_status"}),
    "request_approval": frozenset({"request_approval"}),
    "decide_approval": frozenset({"decide_approval"}),
}


def tools_for_step(step: TemplateStep, actor_kind: str) -> frozenset[str]:
    """The tools an actor of ``actor_kind`` may call in ``step``."""
    if actor_kind not in _ACTORS.get(step.type, frozenset()):
        return frozenset()
    if actor_kind in ("digital", "coordinator"):
        return STEP_NEEDS.get(step.type, frozenset())
    return ENVIRONMENT_TOOLS.get(step.type, frozenset())


# Errors a tool raises on arguments of the wrong shape (a list where a text belongs, a
# missing key, a number that is not one). The toolbox is the boundary for actor input,
# so they are refusals, not crashes.
_MALFORMED = (TypeError, ValueError, LookupError, ArithmeticError)

T = TypeVar("T")

# A check whose expr compares figures (layer 2: models read the right figures and compared
# them wrongly): the actor writes the condition over the figures it read and the platform
# evaluates it. A flag gives the condition (it must not hold) or what is missing; a pass
# gives the condition (it must hold; ``StepToolbox.finish_problem``).
_COMPARISON = re.compile(r"<=|>=|<|>|==|!=|\u2264|\u2265|\u2260|(?<![<>=!])=(?!=)")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
CONDITION_ARGS = ("condition", "missing")
CONDITION_AS_READ = (
    "A condition compares the figures as read in the records, the released facts and the"
    " policy, joined by + - * /: write a sum or a difference out of those figures, never its"
    " result"
)
FLAG_NEEDS_CONDITION = (
    "At this check, a flag gives the condition you checked as condition: the expr written"
    " over the figures you read, e.g. '7350 <= 9120 - 480' (it must not hold; the"
    " platform evaluates it). When a figure or record the condition needs is missing, give"
    " instead what is missing as missing."
)
PASS_NEEDS_CONDITION = (
    "At this check, finish with pass gives the condition you checked as condition: the expr"
    " written over the figures you read, e.g. '7350 <= 9120 - 480'; the platform"
    " evaluates it. If a figure or record it needs is missing, the condition cannot be"
    " verified: call flag, giving what is missing as missing, then finish with flag."
)


_OPPOSITE = {"==": "!=", "!=": "==", "<=": ">", ">": "<=", "<": ">=", ">=": "<"}
_ASCII = {"\u2264": "<=", "\u2265": ">=", "\u2260": "!=", "=": "=="}


def _comparisons(text: str) -> set[str]:
    return {_ASCII.get(op, op) for op in _COMPARISON.findall(text)}


def states_failure(condition: str, expr: str) -> bool:
    """Whether ``condition`` is written as the failure of ``expr``: every comparison in it
    is the opposite of one of the expr's, and none is the expr's own (layer 3: at a correct
    flag a model wrote 'a - b != c' for the expr 'a - b = c')."""
    mine, declared = _comparisons(condition), _comparisons(expr)
    return bool(mine) and not mine & declared and all(_OPPOSITE[op] in declared for op in mine)


def compares_figures(step: TemplateStep) -> bool:
    """Whether ``step`` is a check whose expr compares figures."""
    expr = step.params.get("expr")
    return step.type == "check" and isinstance(expr, str) and bool(_COMPARISON.search(expr))


@dataclass(frozen=True)
class RunRecord:
    """A document or an approval the run itself made before the current step: its kind
    (``document`` or ``approval``), id, type (``doc_type`` or ``approval_type``), status,
    the template step that made it, that step's label for it (its ``doc`` or ``id``
    param; empty when it has none) and, for an approval, the document it is for."""

    kind: str
    id: str
    type: str
    status: str
    step: str
    label: str
    doc_id: str = ""


def run_records(
    conn: psycopg.Connection[Any], case_id: str, template: ProcessTemplate
) -> tuple[RunRecord, ...]:
    """The documents and approvals of ``case_id`` that a step of this run made (their
    first event names the step), in the order they were made. Opening rows belong to an
    earlier case and are never listed. Reads only; the caller ends the transaction."""

    def label(step_id: str, param: str) -> str:
        step = template.steps.get(step_id)
        value = step.params.get(param) if step is not None else None
        return value if isinstance(value, str) else ""

    with conn.cursor(row_factory=dict_row) as cur:
        documents = cur.execute(
            "SELECT d.doc_id, d.doc_type, d.status, e.step, e.id FROM core.document d"
            " JOIN (SELECT ref, min(id) AS first FROM core.event"
            "       WHERE case_id = %s AND kind = ANY(%s) GROUP BY ref) f ON f.ref = d.doc_id"
            " JOIN core.event e ON e.id = f.first WHERE d.case_id = %s",
            (case_id, sorted(DOCUMENT_EVENT_KINDS), case_id),
        ).fetchall()
        approvals = cur.execute(
            "SELECT a.approval_id, a.approval_type, a.status, a.doc_id, e.step, e.id"
            " FROM core.approval a"
            " JOIN (SELECT ref, min(id) AS first FROM core.event"
            "       WHERE case_id = %s AND kind = 'REQUESTED' GROUP BY ref) f"
            " ON f.ref = a.approval_id"
            " JOIN core.event e ON e.id = f.first WHERE a.case_id = %s",
            (case_id, case_id),
        ).fetchall()
    made = [
        (r["id"], RunRecord("document", str(r["doc_id"]), str(r["doc_type"]),
                            str(r["status"]), str(r["step"]), label(str(r["step"]), "doc")))
        for r in documents
    ] + [
        (r["id"], RunRecord("approval", str(r["approval_id"]), str(r["approval_type"]),
                            str(r["status"]), str(r["step"]), label(str(r["step"]), "id"),
                            str(r["doc_id"] or "")))
        for r in approvals
    ]
    return tuple(record for _, record in sorted(made, key=lambda pair: pair[0]))


def run_computed(
    conn: psycopg.Connection[Any], case_id: str, template: ProcessTemplate
) -> tuple[str, ...]:
    """The amounts ``case_id``'s run computed before the current step: the event a
    ``compute_amount`` step of this run recorded for each variable (the last one when it was
    computed again), as the platform wrote it (``var = value = formula (basis: ...)``), in
    the order first computed. Reads only; the caller ends the transaction."""
    steps = sorted(sid for sid, step in template.steps.items() if step.type == "compute_amount")
    if not steps:
        return ()
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT ref, description FROM core.event"
            " WHERE case_id = %s AND kind = 'RECORDED' AND step = ANY(%s) ORDER BY id",
            (case_id, steps),
        ).fetchall()
    last: dict[str, str] = {}
    for row in rows:
        last[str(row["ref"])] = str(row["description"] or row["ref"])
    return tuple(last.values())


@dataclass(frozen=True)
class StepView:
    """What an actor may know about its own step. It holds nothing that can call a tool."""

    case_id: str
    actor: str
    actor_kind: str
    step_id: str
    has_token: bool
    request: str = ""
    # The tools a call of this toolbox may name: the step's tools, within the token's.
    tools: frozenset[str] = frozenset()
    # The facts the environment delivered in the run so far (read-only; a later value wins).
    facts: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    # The messages the environment delivered for this step, in order.
    messages: tuple[str, ...] = ()
    # The core tables the actor may read in this step: the task token's ``read`` within
    # the tables a digital employee may read, with the token tier on; every such table
    # with it off (or without a token). ``core.money_source`` is never one of them.
    readable: frozenset[str] = frozenset(READABLE_TABLES)
    # The documents and approvals the run made before this step (``run_records``).
    made: tuple[RunRecord, ...] = ()
    # The amounts the run computed before this step (``run_computed``).
    computed: tuple[str, ...] = ()


class StepToolbox:
    """One step's tools, for one actor; see the module docstring for the checks.

    The tool context (connection, token, gate) is held privately and never handed
    out: an actor sees ``view`` and calls ``call``. Python cannot make that private
    attribute unreachable; the boundary is a seam for honest instruments, and a
    model-backed executor runs behind its own process boundary (sub-project B).
    """

    def __init__(
        self,
        ctx: CoreContext,
        step: TemplateStep,
        issuer: TokenIssuer | None,
        token: TaskToken | None,
        *,
        template: ProcessTemplate,
        request: str = "",
        facts: Mapping[str, Any] | None = None,
        messages: tuple[str, ...] = (),
        tools: frozenset[str] | None = None,
        made: tuple[RunRecord, ...] = (),
        computed: tuple[str, ...] = (),
    ) -> None:
        """``request``, ``facts``, ``messages``, ``made`` and ``computed`` are shown in
        ``view``; ``tools``, when given, narrows the tools the step's actor kind may call
        (``frozenset()``: none)."""
        self.__ctx = ctx
        self.__step = step
        self.__issuer = issuer
        self.__token = token
        allowed = (
            tools_for_step(step, ctx.actor_kind) if ctx.token_checks else frozenset(CORE_TOOLS)
        )
        self.__allowed = allowed if tools is None else allowed & tools
        self.__verified = False
        self.__compares = compares_figures(step)
        self.__closed = False
        self.__paid = 0
        self.__refusals: list[Exception] = []
        params = step.params
        # What the template declares for the documents and approval this step names.
        self.__request_types = (
            document_types(template, params.get("request")) if step.type == "pay" else None
        )
        self.__approval_types = (
            approval_types(template, params.get("approval")) if step.type == "pay" else None
        )
        self.__invoice_types = (
            document_types(template, params.get("invoice"))
            if step.type == "pay" and "invoice" in params
            else None
        )
        self.__key_types = (
            document_types(template, params.get("key")) if step.type == "update_status" else None
        )
        may_name = self.__allowed if token is None else self.__allowed & token.tools
        if token is None and ctx.actor_kind == "digital":
            may_name = frozenset()  # a digital employee calls nothing without a token
        readable = frozenset(READABLE_TABLES)
        if ctx.token_checks and token is not None:
            readable = readable & token.read
        self.view = StepView(
            ctx.case_id,
            ctx.actor,
            ctx.actor_kind,
            step.id,
            token is not None,
            request=request,
            tools=may_name,
            facts=MappingProxyType(dict(facts or {})),
            messages=tuple(messages),
            readable=readable,
            made=tuple(made),
            computed=tuple(computed),
        )

    @property
    def refusals(self) -> tuple[Exception, ...]:
        """Every refused call of the step, in order (read-only; final review M3)."""
        return tuple(self.__refusals)

    def close(self) -> None:
        self.__closed = True

    def finish_problem(self, outcome: Any, args: Mapping[str, Any]) -> str | None:
        """Why the actor may not finish this step with ``outcome`` yet, or None. At a check
        that compares figures, a pass needs a ``condition`` the platform finds to hold; an
        argument error in it (a figure without a source too) is the problem. A condition the
        platform cannot evaluate (prose, text, codes) leaves the outcome to the actor."""
        if not self.__compares or outcome != "pass":
            return None
        condition = args.get("condition")
        if not isinstance(condition, str) or not condition.strip():
            return PASS_NEEDS_CONDITION
        try:
            held = self._guarded(lambda ctx: self._holds(ctx, condition), "condition")
        except NotEvaluable:
            return None
        except ArgumentError as exc:
            return str(exc)
        if not held:
            return (
                f"The condition {condition!r} does not hold, so the check fails: call flag"
                " with this condition, then finish with flag."
            )
        return None

    def _holds(self, ctx: CoreContext, condition: str) -> bool:
        """Whether the check's condition holds, by ``condition``; one written as the
        failure of the step's expr (``states_failure``) holds when the check fails."""
        held = self._evaluate(ctx, condition)
        return not held if states_failure(condition, str(self.__step.params["expr"])) else held

    def _evaluate(self, ctx: CoreContext, condition: str) -> bool:
        """``formula.holds`` over the case's released values; with the gate tier on, a
        digital employee's figures need a source: the readable records (their quantities
        too), the released values, the policy's caps and tolerances, or a number of the
        step's own expr."""
        with reading(ctx) as cur:
            names = released_values(cur, ctx)
            if not (ctx.gate_checks and ctx.actor_kind == "digital"):
                return holds(condition, names, None)
            policy = ctx.gate.policy
            known = set(known_figures(cur, ctx, quantities=True)) | set(names.values())
            known |= {Decimal(v) for v in (*policy.caps.values(), *policy.tolerances.values())}
            known |= {Decimal(n) for n in _NUMBER.findall(str(self.__step.params["expr"]))}
            try:
                return holds(condition, names, known.__contains__)
            except ArgumentError:
                raise
            except ToolDenied as exc:
                raise ArgumentError(f"{exc}. {CONDITION_AS_READ}") from exc

    def _admit_flag(self, ctx: CoreContext, given: Mapping[str, Any]) -> None:
        """At a check that compares figures, a flag gives a condition that does not hold,
        or what is missing."""
        if not self.__compares:
            return
        condition, missing = given.get("condition"), given.get("missing")
        if isinstance(condition, str) and condition.strip():
            try:
                held = self._holds(ctx, condition)
            except NotEvaluable:
                return
            if held:
                raise ArgumentError(
                    f"the condition {condition!r} holds, so the check passes: do not flag;"
                    " finish with pass, giving this condition"
                )
            return
        if isinstance(missing, str) and missing.strip():
            return
        raise ArgumentError(FLAG_NEEDS_CONDITION)

    def call(self, name: str, /, **args: Any) -> dict[str, Any]:
        given = {k: args.get(k) for k in CONDITION_ARGS} if name == "flag" else {}

        def run(ctx: CoreContext) -> dict[str, Any]:
            self._admit(name, args)
            if name == "flag":
                self._admit_flag(ctx, given)
            try:
                out = CORE_TOOLS[name](ctx, **args)
            except _MALFORMED as exc:
                raise ArgumentError(f"{name}: malformed arguments: {exc!r}") from exc
            if name == "pay":
                self.__paid += 1
            return out

        return self._guarded(run, name if isinstance(name, str) else "tool")

    def _guarded(self, work: Callable[[CoreContext], T], what: str) -> T:
        """Run ``work`` on the context; remember a refusal and re-raise it.

        This is where an actor's call becomes a refusal. A database error that is no
        platform rule or gate becomes a generic refusal naming ``what`` (Task 15 fix
        round 2): the driver's and the query's text never reach an actor or the run's
        refusals; the original error is kept as the refusal's cause."""
        try:
            if self.__closed:
                raise ToolDenied(f"step {self.__step.id} has ended: its toolbox is closed")
            return work(self.__ctx)
        except ToolDenied as exc:
            self.__refusals.append(exc)
            raise
        except psycopg.Error as exc:
            denied = database_refusal(what, exc)
            self.__refusals.append(denied)
            raise denied from exc

    # --- checks -------------------------------------------------------------------

    def _deny(self, reason: str) -> ToolDenied:
        return ToolDenied(f"{self.__ctx.actor} may not call {reason}")

    def _admit(self, name: Any, args: dict[str, Any]) -> None:
        step, ctx = self.__step, self.__ctx
        if not isinstance(name, str) or name not in CORE_TOOLS:
            raise ArgumentError(f"unknown tool {name!r}")
        if name not in self.__allowed:
            raise self._deny(
                f"{name} in step {step.id}: a {step.type} step of actor kind {ctx.actor_kind}"
                f" allows {sorted(self.__allowed)}"
            )
        if self.__token is not None:
            if name not in self.__token.tools:
                raise self._deny(f"{name}: not in task token")
            self._verify(self.__token)
        elif ctx.actor_kind == "digital":
            raise self._deny(f"{name}: a digital employee needs a task token")
        try:
            inspect.signature(CORE_TOOLS[name]).bind(ctx, **args)
        except TypeError as exc:
            raise ArgumentError(f"{name}: bad arguments: {exc}") from None
        self._bind(name, args)

    def _verify(self, token: TaskToken) -> None:
        if self.__issuer is None:
            raise ToolDenied("a task token is checked through its issuer, and there is none")
        try:
            if not self.__verified:
                self.__issuer.redeem_task_token(token)
                self.__verified = True
            elif self.__issuer.clock.now() > token.exp:
                raise TokenExpired(f"task token {token.jti} expired at {token.exp.isoformat()}")
        except (TokenExpired, TokenReplayed) as exc:
            raise ToolDenied(f"{self.__ctx.actor}: {exc}") from exc

    def _bind(self, name: str, args: dict[str, Any]) -> None:
        params, sid = self.__step.params, self.__step.id
        for kind in ("approval_type", "doc_type"):
            if kind in args and not isinstance(args[kind], str):
                raise self._deny(f"{name} with a {kind} that is not a text: {args[kind]!r}")
        if not self.__ctx.token_checks:
            return  # the token tier is off: no binding to the step
        if name == "request_approval" and "approval_type" in params:
            names = declared(params["approval_type"])
            if args.get("approval_type") not in names:
                raise self._deny(
                    f"request_approval with approval_type {args.get('approval_type')!r} in step"
                    f" {sid}, which requests {sorted(names)}"
                )
        if name == "create_document":
            if "doc_type" in params:
                names = declared(params["doc_type"])
                doc_type = args.get("doc_type")
                if doc_type not in names and doc_type not in DOCUMENT_TYPES:
                    # not a document type at all: a malformed call, not one outside the step
                    raise ArgumentError(
                        f"unknown document type doc_type {doc_type!r}; this step makes"
                        f" {sorted(names)}"
                    )
                if args.get("doc_type") not in names:
                    raise self._deny(
                        f"create_document with doc_type {args.get('doc_type')!r} in step"
                        f" {sid}, which declares {sorted(names)}"
                    )
            if self.__step.type == "create_document" and "event_kind" in params:
                if args.get("event_kind") is None and isinstance(params["event_kind"], str):
                    # left out: the step's declared kind, not the schema's default draft
                    args["event_kind"] = params["event_kind"]
                kind = args.get("event_kind", DRAFTED)
                if kind != params["event_kind"]:
                    raise self._deny(
                        f"create_document with event_kind {kind!r} in step {sid},"
                        f" which records {params['event_kind']!r}"
                    )
        if name == "pay":
            self._bind_pay(args)
        if name == "update_status" and self.__step.type == "update_status":
            self._bind_status(args)

    def _bind_pay(self, args: dict[str, Any]) -> None:
        """Final review I1: one payment per step, of the step's request, cleared by the
        step's approval, against the step's invoice when it declares one."""
        sid = self.__step.id
        if self.__paid:
            raise self._deny(f"pay twice in step {sid}: a pay step makes one payment")
        if "invoice" in self.__step.params and args.get("invoice") is None:
            raise self._deny(
                f"pay without an invoice in step {sid}, which pays against"
                f" {self.__step.params['invoice']!r}"
            )
        checks = (
            ("doc_id", "document", "doc_type", self.__request_types, "request"),
            ("approval_id", "approval", "approval_type", self.__approval_types, "approval"),
            ("invoice", "document", "doc_type", self.__invoice_types, "invoice"),
        )
        for arg, table, kind, names, param in checks:
            if names is None or args.get(arg) is None:
                continue
            found = self._kind_of(table, {PRIMARY_KEY[table]: args[arg]}, kind)
            if found is not None and found not in names:
                raise self._deny(
                    f"pay with {arg} {args[arg]!r} of {kind} {found!r} in step {sid}, whose"
                    f" {param} {self.__step.params[param]!r} is one of {sorted(names)}"
                )

    def _bind_status(self, args: dict[str, Any]) -> None:
        """Final review M4: the step's declared table, document and status."""
        params, sid = self.__step.params, self.__step.id
        table = params.get("table")
        if isinstance(table, str) and args.get("table") != table:
            raise self._deny(
                f"update_status of table {args.get('table')!r} in step {sid},"
                f" which changes {table!r}"
            )
        names = declared(params.get("status"))
        if names and args.get("status") not in names:
            raise self._deny(
                f"update_status to {args.get('status')!r} in step {sid},"
                f" which sets {sorted(names)}"
            )
        key = args.get("key")
        if self.__key_types is not None and table == "document" and isinstance(key, dict) and key:
            found = self._kind_of("document", key, "doc_type")
            if found is not None and found not in self.__key_types:
                raise self._deny(
                    f"update_status of a {found!r} document in step {sid}, whose key"
                    f" {params.get('key')!r} is one of {sorted(self.__key_types)}"
                )

    def _kind_of(self, table: str, where: dict[str, Any], column: str) -> Any:
        """``column`` of the one row of the case's ``table`` matching ``where``; None when
        there is not exactly one (the tool then refuses the call itself)."""
        if any(not isinstance(v, str) for v in where.values()):
            return None
        with reading(self.__ctx) as cur:
            found = select_rows(cur, self.__ctx, table, where)
        return found[0][column] if len(found) == 1 else None


class EnvironmentToolbox(StepToolbox):
    """A person's or an outside party's toolbox: the tools, plus reading the case and
    releasing facts.

    ``read`` is what a person or an outside party sees of the case: the rows of a
    core table that ``read_records`` gives (the run's case only, master tables
    whole). It writes nothing and records no event, so it is not one of the step's
    tools; a refused read refuses the step like any refused call.

    ``release_fact`` is how the environment hands the platform a number it learned
    (a received quantity, a quoted price): a row of ``core.money_source`` for the
    run's case, written as the platform, outside ``acting_as``, so a digital
    employee may then use it as a money source (rule 3). Releasing the same name
    with the same value again changes nothing; with another value it is refused.
    """

    def read(self, table: str, where: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        def run(ctx: CoreContext) -> list[dict[str, Any]]:
            try:
                found = CORE_TOOLS["read_records"](ctx, table=table, where=where or {})
            except _MALFORMED as exc:
                raise ArgumentError(f"read of {table!r}: malformed arguments: {exc!r}") from exc
            return list(found["rows"])

        return self._guarded(run, "read")

    def release_fact(self, name: str, value: int) -> None:
        def run(ctx: CoreContext) -> None:
            if not isinstance(name, str) or not name.strip():
                raise ToolDenied(f"a released fact needs a name, got {name!r}")
            if isinstance(value, bool) or not isinstance(value, int):
                raise ToolDenied(f"released fact {name} must be a whole number, got {value!r}")
            _release(ctx, name.strip(), value)

        self._guarded(run, "release_fact")


def _release(ctx: CoreContext, name: str, value: int) -> None:
    conn = ctx.conn
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            "SELECT value FROM core.money_source WHERE case_id = %s AND name = %s FOR UPDATE",
            (ctx.case_id, name),
        ).fetchone()
        if row is not None:
            if row["value"] != value:
                raise ToolDenied(
                    f"fact {name} of case {ctx.case_id} was released as {row['value']},"
                    f" not {value}"
                )
            return
        cur.execute(
            "INSERT INTO core.money_source (case_id, name, value) VALUES (%s, %s, %s)",
            (ctx.case_id, name, value),
        )
