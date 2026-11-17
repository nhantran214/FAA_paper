"""Convert a canon pack (the neutral CSV format of ``tests/fixtures/canon_pack_*``) into a
governance pack on the core schema (spec call C3).

Rerunnable: ``convert(canon, out)`` reads only the canon files and writes the same
bytes every time. Every id it writes (documents, approvals, partners, items, people)
comes from the canon files; the code knows the canon *format*, not a case.

Table mapping (canon table -> core table):

- ``cust`` and ``vend`` -> ``partner`` (``type`` ``customer`` / ``supplier``);
  ``item`` -> ``item``; ``emp`` -> ``employee``; ``kb`` -> ``kb_article``;
- ``so`` -> ``document`` of type ``sales_order`` with ``soline`` -> ``document_line``;
  ``po`` -> ``purchase_order``; ``grn`` -> ``goods_receipt``; ``vinv`` -> ``purchase_invoice``;
  ``inv`` -> ``sales_invoice``; ``pay`` -> ``payment`` with a ``payment_request``
  document; ``insp``/``ncr`` -> ``inspection_report``; ``ship`` -> ``waybill``;
  a canon document's quantities (``qty_ordered``, ``qty_received``) become its ``document_line``
  lines;
- ``apr`` -> ``approval``; ``evt`` -> ``event``.

What the converter writes into ``out``:

- ``pack.json``, ``roles.csv``, ``policy.json``, ``kb/*.md`` (copied), ``master/*.csv``;
- ``scenarios.json``: the canon scenarios with their old expectations, the params the
  fixture uses, the case to run and where the run stops;
- ``fixture.json``: the scripted play of the template
  ``tests/fixtures/governance/templates/sales_order_with_backorder.json``, keyed by its step ids
  (``executor`` for the digital employees, ``environment`` for people and the supplier),
  holding the canon ids and ``${param}`` for the scenario's values.

Roles (``roles.csv``): the coordinator ``ORC-HUB`` (``coordinator``); the digital
employees of ``digital_employees`` as ``digital``, their ``drafts`` being the core tables
of their canon draft tables plus the document types those tables become (strict
binding, rule C13, tells them apart only by their duties); every persona the canon
``policy.rego`` lets decide an approval type the core knows, as ``human`` deciding it;
the persona the canon names on its inspection and shipment events, as ``human``
recording them; each supplier as ``external``. The digital employees' scopes, translated
to core tables and tools, are ``core_scope`` (the template carries them, rule C13).

The canon pack keeps its own (Vietnamese) column names, read-only ground truth. The reader
renames them to English as it reads (``translation/glossary.csv``, category ``canon_column``),
and turns the canon's status values into the core vocabulary, so the rest of this module
and the pack it writes know only English names.

Policy: one approval rule per decided type with a single tier routed to its persona;
``maker_checker`` where the canon approval's label says so; the cap
``discount_max`` from the policy row ``policy.rego`` compares discounts with,
falling back to the percentage the rego rule states when that row is blank.
"""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from tonomyx.config import REPO_ROOT
from tonomyx.tools.core.context import PENDING
from translation.vocab import identifier_map, value_map

Row = dict[str, str]

CANON_ROOT = REPO_ROOT / "tests" / "fixtures" / "canon_pack_CASE-0031"
DEFAULT_OUT = REPO_ROOT / "tests" / "fixtures" / "governance" / "packs" / "sales-backorder-demo"
PACK_NAME = "sales-backorder-demo"
COORDINATOR = "ORC-HUB"
# The canon's de_scope lists nine digital employees; these seven take a step in the
# flow (DE-SM-01 and DE-CO-01 do not, and DE-CO-01 has the same duties as DE-OP-01).
DIGITAL_EMPLOYEES = (
    "DE-SM-02",
    "DE-OP-01",
    "DE-FN-04",
    "DE-OP-02",
    "DE-FN-01",
    "DE-FN-02",
    "DE-FN-03",
)

# Canon table -> core tables (C3).
CORE_TABLES: dict[str, tuple[str, ...]] = {
    "cust": ("partner",),
    "vend": ("partner",),
    "item": ("item",),
    "emp": ("employee",),
    "kb": ("kb_article",),
    "so": ("document",),
    "soline": ("document_line",),
    "po": ("document", "document_line"),
    "grn": ("document", "document_line"),
    "vinv": ("document", "document_line"),
    "inv": ("document", "document_line"),
    "pay": ("document", "document_line", "payment"),
    "insp": ("document",),
    "ncr": ("document",),
    "ship": ("document",),
    "apr": ("approval",),
    "evt": ("event",),
    "policy": (),  # the pack's policy.json, not a core table
}
# Canon document table -> document.doc_type (C3).
DOCUMENT_TYPES: dict[str, str] = {
    "so": "sales_order",
    "po": "purchase_order",
    "grn": "goods_receipt",
    "vinv": "purchase_invoice",
    "inv": "sales_invoice",
    "pay": "payment_request",
    "insp": "inspection_report",
    "ncr": "inspection_report",
    "ship": "waybill",
}
# Canon tool -> core tools.
CORE_TOOLS: dict[str, tuple[str, ...]] = {
    "read_records": ("read_records",),
    "search_kb": ("search_kb",),
    "write_draft": ("create_document",),
    "create_approval": ("request_approval",),
    "log_event": ("record_event", "flag"),
    "match_three_way": ("reconcile",),
}
# policy.rego approval type -> approval.approval_type. A type the core has no document for
# (the canon's escalation) is left out.
APPROVAL_TYPES: dict[str, str] = {
    "quote": "quotation", "po": "purchase_order", "payment": "payment_request"}
# Canon event kinds a person records as an outside fact -> the document it records.
FACT_DOCUMENTS: dict[str, str] = {"INSPECTED": "inspection_report", "SHIPPED": "waybill"}
DISCOUNT_CAP = "discount_max"
# A canon item carries no unit; the core needs one. UNIT is the canon's own word for a
# unit of goods, the one its non-conformance report counts in.
UNIT = "unit"
GOODS = "goods"
# The canon's column names -> English, and its status values -> the core vocabulary.
CANON_COLUMNS = identifier_map(category="canon_column")
STAFF_STATUS = value_map("nhan_su.trang_thai")
APPROVAL_STATUS = value_map("phe_duyet.trang_thai")
MATCH_RESULT = value_map("chung_tu.ket_qua")

# Template step ids of sales_order_with_backorder.json the fixture plays: the wait the
# run stops at, and the decide step it waits on (a wait's ``for``).
WAIT_STEP = "wait_payment_approval"
WAITS_FOR = "decide_payment"


# --- reading the canon ----------------------------------------------------------------------


def _table(canon: Path, name: str) -> list[Row]:
    """The rows of canon table ``name`` (file ``data/NN_<name>.csv``, or ``data/<name>.csv``),
    keyed by the English column names."""
    data = canon / "data"
    found = sorted(data.glob(f"[0-9][0-9]_{name}.csv")) or [data / f"{name}.csv"]
    with found[0].open(newline="", encoding="utf-8-sig") as f:
        return [{CANON_COLUMNS.get(k, k): (v or "").strip() for k, v in r.items()}
                for r in csv.DictReader(f)]


def _one[T](rows: Iterable[T], what: str) -> T:
    found = list(rows)
    if len(found) != 1:
        raise ValueError(f"the canon holds {len(found)} {what}, not one")
    return found[0]


def _front_matter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if match is None:
        return {}
    pairs = (line.split(":", 1) for line in match.group(1).splitlines() if ":" in line)
    return {k.strip(): v.strip() for k, v in pairs}


def _rego(canon: Path) -> str:
    return (canon / "targets" / "tonomyx" / "policy.rego").read_text(encoding="utf-8")


def deciders(canon: Path) -> dict[str, str]:
    """``approval_type`` -> persona, from the rego ``allow_decide`` rules the core can express."""
    out: dict[str, str] = {}
    pattern = r'allow_decide\s*\{\s*input\.apr_type\s*==\s*"(\w+)";\s*input\.persona\s*==\s*"(\w+)"'
    for apr_type, persona in re.findall(pattern, _rego(canon)):
        if apr_type in APPROVAL_TYPES:
            out[APPROVAL_TYPES[apr_type]] = persona
    return out


def _cap_row(canon: Path) -> Row | None:
    """The policy row the rego compares discounts with, if the canon has it."""
    key = re.search(r'input\.args\.discount\s*>\s*data\.policy\["([^"]+)"\]', _rego(canon))
    if key is None:
        return None
    return next((r for r in _table(canon, "policy") if r["threshold_id"] == key.group(1)), None)


def discount_cap(canon: Path) -> Decimal:
    """The discount cap: the policy row the rego compares discounts with, else its stated %."""
    row = _cap_row(canon)
    if row is not None and row["value"]:
        return Decimal(row["value"])
    stated = re.search(r"max (\d+(?:\.\d+)?)%", _rego(canon))
    if stated is None:
        raise ValueError("policy.rego states no discount cap")
    return Decimal(stated.group(1)) / 100


def _split(cell: str) -> list[str]:
    return [x for x in cell.split("|") if x]


def core_scope(row: Row) -> dict[str, Any]:
    """A canon ``de_scope`` row as a template role scope on the core tables and tools."""
    tools = {t for name in _split(row["tools"]) for t in CORE_TOOLS[name]}
    if row["send_email"] not in ("", "no"):
        tools.add("notify")  # after_apr: rule 4 holds it to an approved approval
    read = {t for name in _split(row["read_tables"]) for t in CORE_TABLES[name]}
    if "search_kb" in tools:
        read.add("kb_article")
    draft = {t for name in _split(row["draft_tables"]) for t in CORE_TABLES[name]}
    return {
        "tools": sorted(tools),
        "read": sorted(read),
        "draft": sorted(draft),
        "may_open_approvals": row["create_apr"] == "yes",
        "budget_usd": row["budget_usd"],
        "autonomy": row["autonomy"],
    }


def core_duties(row: Row) -> dict[str, Any]:
    """A canon ``de_scope`` row's duties: drafted core tables and document types (C13)."""
    names = _split(row["draft_tables"])
    drafts = {t for name in names for t in CORE_TABLES[name]}
    drafts |= {DOCUMENT_TYPES[name] for name in names if name in DOCUMENT_TYPES}
    return {"drafts": sorted(drafts), "may_request": row["create_apr"] == "yes"}


# --- writing --------------------------------------------------------------------------------


def _csv(rows: Sequence[Mapping[str, Any]], columns: list[str]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({c: "" if row.get(c) is None else row.get(c) for c in columns})
    return buffer.getvalue()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")


def _number(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)


# --- the pack -------------------------------------------------------------------------------


class _Canon:
    """The canon tables one conversion reads, with the case's documents picked out."""

    def __init__(self, root: Path) -> None:
        self.root = root
        meta = json.loads((root / "canon.meta.json").read_text(encoding="utf-8"))
        self.meta = {CANON_COLUMNS.get(k, k): v for k, v in meta.items()}
        self.case = _one((c for c in _table(root, "cases") if c["case_id"]), "cases")
        cid = self.case["case_id"]
        self.cust = _table(root, "cust")
        self.vend = _table(root, "vend")
        self.item = _table(root, "item")
        self.so = _one((r for r in _table(root, "so") if r["case_id"] == cid), "sales orders")
        self.lines = [r for r in _table(root, "soline") if r["so"] == self.so["so_id"]]
        self.po = _one((r for r in _table(root, "po") if r["case_id"] == cid), "purchase orders")
        self.grn = _one(
            (r for r in _table(root, "grn") if r["po"] == self.po["po_id"]), "goods receipts"
        )
        self.insp = _one(
            (r for r in _table(root, "insp") if r["grn"] == self.grn["grn_id"]), "inspections"
        )
        self.ncr = _one(
            (r for r in _table(root, "ncr") if r["insp"] == self.insp["insp_id"]), "NCRs"
        )
        self.ship = _one(
            (r for r in _table(root, "ship") if r["po"] == self.po["po_id"]), "shipments"
        )
        self.inv = _one((r for r in _table(root, "inv") if r["case_id"] == cid), "sales invoices")
        self.vinv = _one(
            (r for r in _table(root, "vinv") if r["case_id"] == cid), "purchase invoices"
        )
        self.pay = _one(
            (r for r in _table(root, "pay") if r["vinv_id"] == self.vinv["vinv_id"]), "payments"
        )
        self.apr = [r for r in _table(root, "apr") if r["case_id"] == cid]
        self.evt = [r for r in _table(root, "evt") if r["case_id"] == cid]
        self.deciders = deciders(root)
        self.cap = discount_cap(root)
        # The line the canon marks as not in stock is the one bought from the supplier.
        self.short = _one((r for r in self.lines if r["in_stock"] in ("f", "false")), "short lines")

    def approval(self, approval_type: str) -> Row:
        """The case's canon approval of ``approval_type``: the one whose label names its persona."""
        persona = self.deciders[approval_type]
        return _one(
            (a for a in self.apr if re.search(rf"\({persona}\b", a["type"])),
            f"approvals of {persona}",
        )

    def fact_persona(self) -> str:
        """The persona the canon names on its inspection and shipment events."""
        named: set[str] = {
            p
            for e in self.evt
            if e["kind"] in FACT_DOCUMENTS
            for p in re.findall(r"\b(P\d+)\b", e["basis"])
        }
        return _one(sorted(named), "personas handling inspection and shipment")

    def event_basis(self, kind: str, ref: str) -> str:
        return _one(
            (e for e in self.evt if e["kind"] == kind and e["ref"] == ref), f"{kind} on {ref}"
        )["basis"]


def de_scope(canon: Path) -> dict[str, Row]:
    """The canon's ``de_scope`` rows by digital-employee code."""
    return {r["de_id"]: r for r in _table(canon, "de_scope")}


def _roles(canon: _Canon) -> list[dict[str, str]]:
    scope = de_scope(canon.root)
    out = [{"role_code": COORDINATOR, "kind": "coordinator"}]
    for code in DIGITAL_EMPLOYEES:
        duties = core_duties(scope[code])
        out.append(
            {
                "role_code": code,
                "kind": "digital",
                "drafts": "|".join(duties["drafts"]),
                "may_request_approval": "t" if duties["may_request"] else "",
            }
        )
    people: dict[str, dict[str, set[str]]] = {}
    for approval_type, persona in canon.deciders.items():
        people.setdefault(persona, {"drafts": set(), "decides": set()})["decides"].add(
            approval_type
        )
    recorder = people.setdefault(canon.fact_persona(), {"drafts": set(), "decides": set()})
    recorder["drafts"] |= {"document", *FACT_DOCUMENTS.values()}
    for persona in sorted(people, key=lambda p: int(p[1:])):
        out.append(
            {
                "role_code": persona,
                "kind": "human",
                "drafts": "|".join(sorted(people[persona]["drafts"])),
                "decides": "|".join(sorted(people[persona]["decides"])),
            }
        )
    invoice_duties = "|".join(sorted({*CORE_TABLES["vinv"], DOCUMENT_TYPES["vinv"]}))
    for vendor in canon.vend:
        out.append(
            {"role_code": vendor["supplier_id"], "kind": "external", "drafts": invoice_duties}
        )
    return out


def _policy(canon: _Canon) -> dict[str, Any]:
    rules = []
    for approval_type, persona in canon.deciders.items():
        label = canon.approval(approval_type)["type"]
        rules.append(
            {
                "approval_type": approval_type,
                "maker_checker": "maker-checker" in label,
                "tiers": [{"max": None, "approver": persona}],
            }
        )
    return {
        "approval_rules": rules,
        "caps": {DISCOUNT_CAP: str(canon.cap)},
        "tolerances": {},
        "statutory_refs": [],
    }


def _master(canon: _Canon) -> dict[str, str]:
    partners = [
        {"partner_id": c["customer_id"], "type": "customer", "name": c["name"], "rank": c["rank"]}
        for c in canon.cust
    ] + [
        {"partner_id": v["supplier_id"], "type": "supplier", "name": v["name"]} for v in canon.vend
    ]
    items = [
        {
            "item_id": i["product_id"],
            "name": i["name"],
            "unit": UNIT,
            "type": GOODS,
            "unit_price": i["unit_price"],
            "stock_qty": i["stock_qty"],
            "max_discount": i["max_discount"],
        }
        for i in canon.item
    ]
    staff = [
        {
            "employee_id": e["employee_id"],
            "full_name": e["full_name"],
            "department": e["department"],
            "job_title": e["job_title"],
            "salary": e["salary"],
            "status": STAFF_STATUS.get(e["status"], e["status"]),
        }
        for e in _table(canon.root, "emp")
    ]
    titles = {k["kb_id"]: k["title"] for k in _table(canon.root, "kb")}
    knowledge = []
    for path in sorted((canon.root / "kb").glob("*.md")):
        front = _front_matter(path)
        kb_id = front.get("kb_id", path.stem)
        knowledge.append(
            {
                "kb_id": kb_id,
                "title": titles.get(kb_id) or front.get("title", kb_id),
                "domain": front.get("domain", ""),
            }
        )
    return {
        "partner": _csv(
            partners,
            [
                "partner_id",
                "type",
                "name",
                "tax_code",
                "rank",
                "credit_limit",
                "bank",
                "account_no",
            ],
        ),
        "item": _csv(
            items, ["item_id", "name", "unit", "type", "unit_price", "stock_qty", "max_discount"]
        ),
        "employee": _csv(
            staff,
            [
                "employee_id",
                "full_name",
                "department",
                "job_title",
                "role_code",
                "salary",
                "status",
            ],
        ),
        "kb_article": _csv(knowledge, ["kb_id", "title", "domain"]),
    }


# --- scenarios and fixture ------------------------------------------------------------------


def _scenarios(canon: _Canon) -> dict[str, Any]:
    raw = json.loads((canon.root / "data" / "scenarios.json").read_text(encoding="utf-8"))
    items = {i["product_id"]: i["name"] for i in canon.item}
    customer = _one(
        (c for c in canon.cust if c["customer_id"] == canon.so["customer_id"]), "customers"
    )
    ordered = ", ".join(f"{line['qty']} {items[line['product_id']]}" for line in canon.lines)
    scenarios = []
    for s in raw["scenarios"]:
        pct = Decimal(str(s["intake_discount_pct"]))
        scenarios.append(
            {
                "name": s["name"],
                "params": {
                    "intake_discount_pct": s["intake_discount_pct"],
                    "requested_discount": _number(pct / 100),
                    "grn_received": s["grn_received"],
                },
                "expect": {k: MATCH_RESULT.get(v, v) if isinstance(v, str) else v
                           for k, v in s["expect"].items()},
            }
        )
    payment = canon.approval("payment_request")
    return {
        "note": raw.get("note", ""),
        "case": {
            "case_id": canon.case["case_id"],
            "title": canon.case["title"],
            "request": f"{customer['name']} orders {ordered}.",
        },
        "readings": {
            "apr_0102": "over_cap when the sales_order document has a FLAGGED event, else normal",
            "three_way": "document.match_result of the purchase_invoice document",
            "pay_units": "sum of document_line.quantity of the payment_request document",
            "open_units": "document_line.quantity of purchase_order minus that of goods_receipt",
        },
        "stops_at": {
            "step": WAIT_STEP,
            "for": WAITS_FOR,
            "approval_type": "payment_request",
            "approval_id": payment["apr_id"],
            "approver": canon.deciders["payment_request"],
        },
        "scenarios": scenarios,
    }


def _document(
    doc_type: str,
    doc_id: str,
    *,
    partner_id: str | None = None,
    source_doc_id: str | None = None,
    lines: list[dict[str, Any]] | None = None,
    note: str | None = None,
    event_kind: str | None = None,
) -> dict[str, Any]:
    args: dict[str, Any] = {"doc_type": doc_type, "doc_id": doc_id}
    if partner_id is not None:
        args["partner_id"] = partner_id
    if source_doc_id is not None:
        args["source_doc_id"] = source_doc_id
    args["lines"] = lines or []
    if note is not None:
        args["note"] = note
    if event_kind is not None:
        args["event_kind"] = event_kind
    return {"tool": "create_document", "args": args}


def _request(approval: Row, approval_type: str) -> list[dict[str, Any]]:
    return [
        {
            "tool": "request_approval",
            "args": {
                "approval_id": approval["apr_id"],
                "doc_id": approval["case_ref"],
                "approval_type": approval_type,
            },
        }
    ]


def _decide(approval: Row) -> dict[str, Any]:
    """A person's step: the canon decision, or still pending (an outcome only)."""
    if APPROVAL_STATUS.get(approval["status"]) == PENDING:
        return {"outcome": "pending"}
    return {
        "tool": "decide_approval",
        "args": {"approval_id": approval["apr_id"],
                 "decision": APPROVAL_STATUS[approval["status"]]},
    }


def _received(text: str, received: str) -> str:
    """``text`` with the canon's received quantity replaced by the scenario's."""
    return re.sub(rf"\b{re.escape(received)}\b", "${grn_received}", text)


def _fixture(canon: _Canon) -> dict[str, Any]:
    so, po, grn, vinv = (
        canon.so["so_id"],
        canon.po["po_id"],
        canon.grn["grn_id"],
        canon.vinv["vinv_id"],
    )
    customer, vendor = canon.so["customer_id"], canon.po["supplier_id"]
    short = canon.short["product_id"]
    # The scripted digital employee's judgement mirrors the policy cap written to
    # policy.json (ruling R11b): it applies a discount within the cap, and flags one above.
    over = f"requested_discount > {canon.cap}"
    within = f"requested_discount <= {canon.cap}"
    cap_row = _cap_row(canon.root)
    label = cap_row["subject"] if cap_row is not None else f"Discount cap {canon.cap}"
    cap_text = label[:1].lower() + label[1:]

    def order_lines(discount: Any) -> list[dict[str, Any]]:
        return [
            {
                "line_id": line["soline_id"],
                "item_id": line["product_id"],
                "quantity": int(line["qty"]),
                "discount": discount,
            }
            for line in canon.lines
        ]

    def bought(quantity: Any) -> list[dict[str, Any]]:
        return [{"item_id": short, "quantity": quantity}]

    executor = {
        "draft_sales_order": [
            {
                **_document(
                    "sales_order",
                    so,
                    partner_id=customer,
                    lines=order_lines("${requested_discount}"),
                ),
                "if": within,
            },
            {
                **_document("sales_order", so, partner_id=customer, lines=order_lines(None)),
                "if": over,
            },
        ],
        "check_stock": [
            {"tool": "flag", "args": {"ref": short, "reason": canon.event_basis("FLAGGED", short)}},
            {"outcome": "flag"},
        ],
        "check_discount": [
            {
                "tool": "flag",
                "args": {
                    "ref": so,
                    "reason": (
                        f"The customer asked for a discount of ${{intake_discount_pct}}%"
                        f" above the {cap_text}"
                    ),
                },
                "if": over,
            },
            {"outcome": {"if": over, "then": "flag", "else": "pass"}},
        ],
        "request_quotation_approval": _request(canon.approval("quotation"), "quotation"),
        "draft_purchase_order": [
            _document(
                "purchase_order",
                po,
                partner_id=vendor,
                source_doc_id=so,
                lines=bought(int(canon.po["qty_ordered"])),
            )
        ],
        "request_purchase_order_approval": _request(
            canon.approval("purchase_order"), "purchase_order"
        ),
        "receive_goods": [
            _document(
                "goods_receipt",
                grn,
                partner_id=vendor,
                source_doc_id=po,
                lines=bought("${grn_received}"),
                event_kind="RECEIVED",
            )
        ],
        "draft_sales_invoice": [
            _document("sales_invoice", canon.inv["inv_id"], partner_id=customer, source_doc_id=so)
        ],
        "three_way_match": [
            {"tool": "reconcile", "args": {"doc": vinv, "ordered": po, "received": grn}}
        ],
        "draft_payment_request": [
            _document(
                "payment_request",
                canon.pay["pay_id"],
                partner_id=vendor,
                source_doc_id=vinv,
                lines=bought("${grn_received}"),
            )
        ],
        "request_payment_approval": _request(canon.approval("payment_request"), "payment_request"),
    }
    inspection = f"{canon.insp['result']}. {canon.ncr['ncr_id']}: " + _received(
        canon.ncr["defect"], canon.grn["qty_received"]
    )
    shipment = f"{canon.ship['status']} {canon.ship['days_late']} days".strip()
    environment = {
        "decide_quotation": _decide(canon.approval("quotation")),
        "decide_purchase_order": _decide(canon.approval("purchase_order")),
        "inspect_quality": _document(
            "inspection_report",
            canon.insp["insp_id"],
            source_doc_id=grn,
            note=inspection,
            event_kind="INSPECTED",
        ),
        "track_delivery": _document(
            "waybill",
            canon.ship["ship_id"],
            partner_id=vendor,
            source_doc_id=po,
            note=shipment,
            event_kind="SHIPPED",
        ),
        # The supplier invoices what was ordered (the canon reconciles PO 15 / GRN 12 / VINV 15).
        "receive_purchase_invoice": _document(
            "purchase_invoice",
            vinv,
            partner_id=vendor,
            source_doc_id=po,
            lines=bought(int(canon.po["qty_ordered"])),
            event_kind="RECORDED",
        ),
        "decide_payment": _decide(canon.approval("payment_request")),
    }
    return {"executor": executor, "environment": environment}


# --- entry point ----------------------------------------------------------------------------


def convert(canon: Path = CANON_ROOT, out: Path = DEFAULT_OUT) -> None:
    """Write the governance pack for the canon pack ``canon`` into ``out`` (rerunnable)."""
    source = _Canon(Path(canon))
    out = Path(out)
    meta = {
        "name": PACK_NAME,
        "version": source.meta["canon_version"],
        "source": source.meta.get("source", []),
        "description": "Governance pack converted from the canon pack to the core schema (C3).",
    }
    roles = _roles(source)
    _write(out / "pack.json", _json(meta))
    _write(
        out / "roles.csv",
        _csv(roles, ["role_code", "kind", "drafts", "may_request_approval", "decides"]),
    )
    _write(out / "policy.json", _json(_policy(source)))
    for name, text in _master(source).items():
        _write(out / "master" / f"{name}.csv", text)
    (out / "kb").mkdir(parents=True, exist_ok=True)
    for path in sorted((source.root / "kb").glob("*.md")):
        shutil.copyfile(path, out / "kb" / path.name)
    _write(out / "scenarios.json", _json(_scenarios(source)))
    _write(out / "fixture.json", _json(_fixture(source)))


if __name__ == "__main__":
    convert()
