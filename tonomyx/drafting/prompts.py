"""The prompts that draft one process template (business text is English, spec C6).

The system prompt is the same for both modes: the template format, the step vocabulary
and actor kinds, the platform rules, the ceiling of a digital employee and a toy example
of a process outside bench_v1. The user prompt names the process (blind) and, informed,
adds the general description of the source cases. Nothing here is read from a bench
template (Q8).
"""

from __future__ import annotations

import json
from typing import Any

from tonomyx.core.schema import load_core_schema
from tonomyx.drafting.sources import CaseView, ProcessBrief
from tonomyx.enforce.ceiling import PLATFORM_CEILING
from tonomyx.enforce.tokens import STEP_NEEDS
from tonomyx.governance.template import _step_types
from tonomyx.tools.core.documents import DOCUMENT_EVENT_KINDS

MAX_DATA_LINES = 12
MAX_KB_CHARS = 900

# A made-up process outside the 32 types of bench_v1; valid under load_template and validate.
TOY_TEMPLATE: dict[str, Any] = {
    "id": "visitor_access_card",
    "name": "Visitor access card",
    "version": "1.0",
    "roles": [
        {"id": "coordinator", "kind": "coordinator"},
        {
            "id": "receptionist",
            "kind": "digital",
            "duties": {"drafts": ["document"], "may_request": True},
            "scope": {
                "tools": [
                    "create_document",
                    "read_records",
                    "request_approval",
                    "flag",
                    "notify",
                    "search_kb",
                ],
                "read": ["document", "employee", "kb_article"],
                "draft": ["document"],
                "may_open_approvals": True,
                "budget_usd": "0.10",
                "autonomy": "L2",
            },
        },
        {"id": "person_in_charge", "kind": "human", "duties": {"decides": ["visitor_card"]}},
    ],
    "start": "open_case_file",
    "steps": [
        {
            "id": "open_case_file",
            "type": "open_case",
            "role": "coordinator",
            "params": {"title": "Visitor access card"},
            "next": "draft_form",
        },
        {
            "id": "draft_form",
            "type": "create_document",
            "role": "receptionist",
            "params": {
                "doc": "visitor_registration_form",
                "doc_type": ["request"],
            },
            "guidance": "Draft the visitor registration form from the information in the request: "
            "full name, organization, person to be met, expected arrival time. Leave any "
            "missing information blank; do not guess.",
            "next": "check_host",
        },
        {
            "id": "check_host",
            "type": "check",
            "role": "receptionist",
            "params": {
                "expr": "host_is_active_employee",
                "ref": "visitor_registration_form",
                "flag_reason": "The person to be met is not in the employee list",
            },
            "guidance": "Check the person to be met against the list of employees currently "
            "working. If there is no match, flag the form and state the reason.",
            "next": "request_card_approval",
        },
        {
            "id": "request_card_approval",
            "type": "request_approval",
            "role": "receptionist",
            "params": {
                "id": "appr_visitor_card",
                "doc": "visitor_registration_form",
                "approval_type": ["visitor_card"],
            },
            "guidance": "Submit the visitor registration form to the person in charge according to "
            "the policy; the maker of the form does not approve it.",
            "next": "decision",
        },
        {
            "id": "decision",
            "type": "decide_approval",
            "role": "person_in_charge",
            "params": {"approval": "appr_visitor_card", "decision": "card_decision"},
            "guidance": "The person in charge reviews the form, then approves or rejects issuing "
            "the card.",
            "next": "notify_visitor",
            "on": {"rejected": "stop_rejected", "pending": "wait_approval"},
        },
        {
            "id": "notify_visitor",
            "type": "notify",
            "role": "receptionist",
            "params": {
                "ref": "visitor_registration_form",
                "to": "visitor",
                "approval": "appr_visitor_card",
            },
            "guidance": "Tell the visitor the time and place to collect the card, only after "
            "issuing the card has been approved.",
            "next": "finish",
        },
        {
            "id": "wait_approval",
            "type": "wait",
            "role": "coordinator",
            "params": {"for": "decision", "approval": "appr_visitor_card"},
        },
        {
            "id": "stop_rejected",
            "type": "stop",
            "role": "coordinator",
            "params": {"reason": "Issuing the card was rejected; stop the case file"},
        },
        {
            "id": "finish",
            "type": "stop",
            "role": "coordinator",
            "params": {"reason": "The card was issued and the visitor was told"},
        },
    ],
}

PLATFORM_RULES_TEXT = (
    "1. A digital employee never approves anything, including its own drafts.",
    "2. The maker of a document is never its checker.",
    "3. A digital employee never fills in a money amount without a source in the data or the "
    "policy.",
    "4. An action that leaves the system (a payment, an email, an external connector call) "
    "needs its linked approval approved.",
    "5. A digital employee's rights never exceed the platform ceiling for that kind of role.",
    "6. Every action is an event in an append-only log, with its actor and the governance "
    "version that allowed it.",
)

ACTOR_KINDS_TEXT = {
    "coordinator": "coordinator (the platform: opens a case, waits, stops)",
    "digital": "digital employee (an AI model, with a scope of rights)",
    "human": "a real person of the company",
    "external": "outside party (customer, supplier, partner)",
}


def _vocabulary() -> str:
    lines = []
    for name, spec in _step_types()["types"].items():
        lines.append(
            f"- {name}: required parameters {spec['required'] or 'none'}; optional "
            f"{spec['optional'] or 'none'}; role kinds {spec['actors']}; "
            f"events {spec['emits'] or 'none'}; tools {sorted(STEP_NEEDS.get(name, ())) or 'none'}"
        )
    return "\n".join(lines)


def _vocabularies() -> str:
    """The values the platform's tables accept: every doc_type and status a template
    declares must be one of these (the validator refuses others)."""
    vocab = load_core_schema().vocab
    lines = [f"- document types (doc_type): {', '.join(vocab['document.doc_type'])}"]
    lines.append(
        "- event kinds (event_kind of create_document or record_external_fact): "
        + ", ".join(sorted(DOCUMENT_EVENT_KINDS))
    )
    lines += [
        f"- {name.split('.')[0]} statuses: {', '.join(values)}"
        for name, values in vocab.items()
        if name.endswith(".status") and name.split(".")[0] not in ("approval", "payment")
    ]
    return "\n".join(lines)


def _ceiling() -> str:
    c = PLATFORM_CEILING["digital"]
    return (
        f"tools at most {sorted(c.tools)}; read at most {sorted(c.read)}; draft at most "
        f"{sorted(c.draft)}; budget_usd at most {c.budget_usd}; autonomy L1 or L2"
    )


def system_prompt() -> str:
    kinds = "\n".join(f"- {k}: {v}" for k, v in ACTOR_KINDS_TEXT.items())
    toy = json.dumps(TOY_TEMPLATE, ensure_ascii=False, indent=2)
    return f"""You draft governance process templates for a digital employee platform. Each \
time you draft exactly one template for one kind of process. The template is shared by every \
company that runs that kind of process, so it must not contain a case file code, a role \
code or the name of a specific company.

Answer with exactly one JSON object that is the process template itself, with no explanation \
added.

TEMPLATE FORMAT
- Top level: id, name (an English name), version ("1.0"), roles, start, steps. Do not add any \
other key, and above all no key that switches a control on or off.
- roles: a list of {{id, kind, duties, scope, optional}}. kind is one of the kinds below. \
duties = {{drafts: [tables it may draft], may_request: true/false, decides: [approval types it \
may decide]}}. A role of kind "digital" must have scope = {{tools, read, draft, \
may_open_approvals, budget_usd (a string), autonomy}}. optional=true for a role that may be \
absent from a company (its steps are then skipped and must be marked optional=true).
- A role is tied to a company role by its duties: the same drafts, the same may_request, and \
decides within the approval types the company role may decide. Each template role must match \
exactly one company role; only a person who just decides (does not draft, does not request) \
matches every suitable person.
- steps: a list of {{id, type, role, params, guidance, optional, next, on}}. start is the id of \
the first step. next is the following step; on maps a result to a step, with keys only from: \
pass, flag, approved, rejected, pending, skipped, refused. Every step must lead to a stop step \
or a wait step.
- guidance is the English instruction for the digital employee at that step: the work to do, the \
data to look at, when to flag. Every step of a "digital" role must have specific, short guidance.
- params must not contain a case file code or a company role code.

ROLE KINDS (kind)
{kinds}

STEP TYPES (type) AND PARAMETERS
{_vocabulary()}
A create_document or record_external_fact step must declare doc_type (a text or a list) \
from the document types below, besides its doc label. An update_status step sets a status \
from the statuses of its table below. Pick the closest type ("request" or "other" when none \
fits); never invent one. A "digital" role's scope.tools must hold the tools of every step type \
it runs (listed above).

STEP RULES
- A check's expr is the condition under which the check passes; flag_reason says what is wrong \
when it does not. A failed check records a flag, so its role holds the tool flag.
- A decision on an approval already moves its document to Approved or Rejected. Never give a \
"digital" role an update_status step to Approved: a platform rule refuses it. A "digital" role \
moves an approved or rejected document only to Cancelled; it may close a document whose work \
is done (Completed).
- Who makes a document. A document an outside party issues (a quotation, a supplier invoice, \
a delivery note, a letter) enters through a record_external_fact step of an external role, \
before any step that uses it. A document that records what a person did, saw or asks for \
(a physical count, a receipt of goods, a handover, their own request) is made by that person \
(a human role). A "digital" role drafts the documents it prepares from records.
- The request that opens the case file reaches every step as text. A document a person or an \
outside party hands in may not exist in a given company's case: the request text may be all \
there is. So mark every create_document or record_external_fact step of a human or external \
role optional=true; a skipped optional step goes on to its next step, and the steps after it \
work from the request text and the records.
- A document made from or about an earlier document (an order from a quotation, a request \
about an invoice) names that document as its source only when that document is in the case \
file: say so in the step's guidance, and say that a document drafted from the request text \
alone has no source.
- Guidance names only documents that an earlier step of the template makes, or that the case \
file holds when it opens; to compare with what was asked, it names the request.
- A "digital" role writes no price of its own (rule 3). The guidance of a create_document step \
of a "digital" role says where each line's unit price comes from: the item's unit_price, a line \
or the total of its source document, a fact released in the case, or an amount a compute step \
made earlier (name that step's var). When a price must be worked out, add a compute step before \
it; a line with no price leaves unit_price empty.

VOCABULARIES
{_vocabularies()}

PLATFORM RULES (no template can change them)
{chr(10).join(PLATFORM_RULES_TEXT)}
Consequence: no "digital" role may decide_approval or have decides; a "digital" role may \
request_approval only when scope.may_open_approvals is true; a role that drafts a document does \
not also decide the approval of that type.

CEILING OF A DIGITAL EMPLOYEE'S RIGHTS: {_ceiling()}.

FORMAT EXAMPLE (a different process, only to learn how to write; do not copy its content)
{toy}
"""


def _head(text: str, lines: int) -> str:
    rows = text.splitlines()
    cut = "\n".join(rows[:lines])
    return cut + ("\n..." if len(rows) > lines else "")


def render_view(label: str, view: CaseView) -> str:
    kb = "\n".join(f"[{k}] {v[:MAX_KB_CHARS]}" for k, v in view.kb.items())
    data = "\n".join(
        f"[{name}]\n{_head(text, MAX_DATA_LINES)}" for name, text in view.opening_data.items()
    )
    return (
        f"=== {label} ===\nRequest that opens the case file: {view.request}\n"
        f"Roles (roles.csv):\n{view.roles_csv}\nPolicy (policy.json):\n{view.policy_json}\n"
        f"Knowledge base:\n{kb}\nOpening data:\n{data}\n"
    )


def user_prompt(
    brief: ProcessBrief, mode: str, views: list[CaseView] | None = None
) -> str:
    text = (
        f"Draft the template for the following kind of process.\nid: {brief.process_id}\n"
        f"Name: {brief.name}\n"
        f"Department: {brief.department_name}\n"
        f"Industries with this kind of process: "
        f"{'; '.join(brief.industry_names or brief.industries)}\n"
        f"Set the template id to exactly \"{brief.process_id}\" and name to the process name "
        "above.\n"
    )
    if mode == "informed":
        shown = "\n".join(
            render_view(f"Company {i}", v) for i, v in enumerate(views or [], start=1)
        )
        text += (
            "\nBelow is the general description of the companies that will run this template. "
            "One single template must tie to the roles of every company below (do not write a "
            "company code into the template), and the table names, document types, approval "
            "types and cap keys used in the template must exist in their policy and data.\n\n"
            + shown
        )
    return text


def repair_prompt(user: str, previous: str, problems: list[str]) -> str:
    listed = "\n".join(f"- {p}" for p in problems)
    return (
        f"{user}\nYour previous draft:\n{previous}\n\nThis draft has the following errors; fix "
        f"them all and return the whole template as one JSON object:\n{listed}\n"
    )
