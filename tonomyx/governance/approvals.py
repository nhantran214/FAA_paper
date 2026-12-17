"""Map a template's approval types to the company's when a process is installed.

A shared template is drafted without knowing any one company, so the approval types its
request steps declare are often not the names in the company's approval rules
(``policy.approval_rules``). The business gate routes only the company's types: a request
under any other name is refused, and its process can never finish. Installing the process
maps each request step to at most one company approval type, the step an administrator
does in production, as ``binding.map_roles`` does for roles. Rules, in this order:

1. ``name``: a name the step declares is a company approval type (the first in the
   company's order when several are).
2. ``document``: a ``doc_type`` the template declares for the document the step submits
   (its ``doc``) is a company approval type (the first in the company's order).
3. ``model``: ``choose`` (given by the caller; this module calls no model) picks one of the
   company's approval types from the step, its document types, its guidance and the step
   that decides it. An answer that is not one of them is ``none``.
4. ``none``: nothing is mapped; the step keeps its own names, and the gate refuses them as
   before.

The installed template is a copy: a mapped request step declares just the company's type,
and every template role that decides a mapped name decides the company's type in its
place, so role binding (rule 1 of ``map_roles``) then finds the company's approvers. The
mapping reads the template and the company pack only, never a company's own process or the
answer side.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from .pack import ApprovalRule, CompanyPack
from .template import (
    DOCUMENT_STEPS,
    Duties,
    ProcessTemplate,
    TemplateRole,
    TemplateStep,
    declared,
    thaw,
)


@dataclass(frozen=True)
class ApprovalRequest:
    """What a chooser is shown of one request step: its declared names, the declared types
    of the document it submits, its guidance, and the role and guidance of the step that
    decides it."""

    step_id: str
    declared: tuple[str, ...]
    doc_types: tuple[str, ...]
    guidance: str
    decider: str | None
    decider_guidance: str


@dataclass(frozen=True)
class ApprovalMapping:
    """The company approval type one request step (by its ``id``) is mapped to, and how:
    ``name``, ``document``, ``model`` or ``none``."""

    approval_id: str
    declared: tuple[str, ...]
    company: str | None
    how: str


Chooser = Callable[[ApprovalRequest, tuple[ApprovalRule, ...]], str | None]


def _doc_types(template: ProcessTemplate, doc: Any) -> frozenset[str]:
    found: set[str] = set()
    for s in template.steps.values():
        if s.type in DOCUMENT_STEPS and isinstance(doc, str) and s.params.get("doc") == doc:
            found |= declared(s.params.get("doc_type"))
    return frozenset(found)


def _decider(template: ProcessTemplate, approval_id: str) -> TemplateStep | None:
    for s in template.steps.values():
        if s.type == "decide_approval" and s.params.get("approval") == approval_id:
            return s
    return None


def _first_known(names: frozenset[str], company: tuple[str, ...]) -> str | None:
    return next((t for t in company if t in names), None)


def map_approval_types(
    template: ProcessTemplate, pack: CompanyPack, choose: Chooser | None = None
) -> tuple[ProcessTemplate, dict[str, ApprovalMapping]]:
    """The installed template and each request step's mapping, by its ``id`` (see the
    module docstring). ``template`` itself is left as it is."""
    company = tuple(pack.policy.approval_rules)
    rules = tuple(pack.policy.approval_rules.values())
    mappings: dict[str, ApprovalMapping] = {}
    steps: dict[str, TemplateStep] = dict(template.steps)
    for sid, s in template.steps.items():
        approval_id = s.params.get("id")
        if s.type != "request_approval" or not isinstance(approval_id, str):
            continue
        names = declared(s.params.get("approval_type"))
        doc_types = _doc_types(template, s.params.get("doc"))
        how, chosen = "none", None
        if (chosen := _first_known(names, company)) is not None:
            how = "name"
        elif (chosen := _first_known(doc_types, company)) is not None:
            how = "document"
        elif choose is not None:
            decider = _decider(template, approval_id)
            picked = choose(
                ApprovalRequest(
                    step_id=sid,
                    declared=tuple(sorted(names)),
                    doc_types=tuple(sorted(doc_types)),
                    guidance=s.guidance,
                    decider=decider.role if decider is not None else None,
                    decider_guidance=decider.guidance if decider is not None else "",
                ),
                rules,
            )
            if isinstance(picked, str) and picked in company:
                how, chosen = "model", picked
        mappings[approval_id] = ApprovalMapping(approval_id, tuple(sorted(names)), chosen, how)
        if chosen is not None:
            params = dict(thaw(s.params))
            params["approval_type"] = [chosen]
            steps[sid] = replace(s, params=params)
    renamed: dict[str, set[str]] = {}
    routed: dict[str, set[str]] = {}
    for m in mappings.values():
        if m.company is not None:
            for name in m.declared:
                renamed.setdefault(name, set()).add(m.company)
            # The role whose decide step names the request decides the company type, whatever
            # name it declared (final review I1).
            for d in template.steps.values():
                if d.type == "decide_approval" and d.params.get("approval") == m.approval_id:
                    routed.setdefault(d.role, set()).add(m.company)
    roles = tuple(_renamed_role(r, renamed, routed.get(r.id, set())) for r in template.roles)
    return replace(template, roles=roles, steps=steps), mappings


def _renamed_role(role: TemplateRole, renamed: Mapping[str, set[str]],
                  routed: set[str]) -> TemplateRole:
    decides = role.duties.decides
    if not decides & renamed.keys() and routed <= decides:
        return role
    new: set[str] = set(routed)
    for name in decides:
        new |= renamed.get(name, {name})
    return replace(role, duties=Duties(role.duties.drafts, role.duties.may_request,
                                       frozenset(new)))


def approval_binding(mappings: Mapping[str, ApprovalMapping]) -> dict[str, dict[str, Any]]:
    """The mappings as plain JSON: ``{id: {"declared", "company", "how"}}``."""
    return {
        k: {"declared": list(m.declared), "company": m.company, "how": m.how}
        for k, m in mappings.items()
    }
