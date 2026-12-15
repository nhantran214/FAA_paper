"""The guided oracle set of the dev bench: each case's own path, with guidance from its steps.

    python scripts/oracle_dev_set.py [--out data/evaluation/governance/g-oracle-devbench]

Layer 2 of the dev diagnostic: a model runs as the digital employee under a template that
is the case's correct path (``reference_dev_runs.oracle_template``), so what fails is the
digital employee, not the drafting. A drafted template carries guidance; so does this one,
written mechanically from the case's step: the condition a check tests and the arithmetic a
computation does, in words; the type, source, partner and price sources of a document; the
approval, status, payment or notice a step makes. Documents and approvals are named by
labels (their type, ``earlier_<type>`` for one of an earlier closed case, ``<type>_2`` for a
second of a type), never by a case id. Nothing the case concludes is written: no flag
reason, no note, no stop reason, no figure the case reads.

The set has mode ``oracle``: dev experiments run it; it never joins a paper unlock. One
template per process (each dev case has its own process). A template that does not validate
is written with status ``invalid`` and is not run.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
for path in (REPO, REPO / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from reference_dev_runs import oracle_template  # noqa: E402

from tonomyx.tools.core.context import PRIMARY_KEY  # noqa: E402

DEFAULT_OUT = REPO / "data" / "evaluation" / "governance" / "g-oracle-devbench"
_INFIX = {"add": "+", "sub": "-", "mul": "*", "div": "/", "eq": "=", "ne": "!=",
          "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
_MASTER_KEYS = {"partner_id": "partner", "employee_id": "employee", "item_id": "item",
                "budget_id": "budget", "kb_id": "knowledge article"}
_DOC_COLUMNS = ("doc_id", "source_doc_id", "ref")


# --- expressions in words -------------------------------------------------------------------


def _value(column: str, value: Any, labels: dict[str, str], texts: dict[str, str]) -> str:
    if isinstance(value, str) and value in texts:
        return texts[value]
    if isinstance(value, str) and value in labels:
        return f"the {labels[value]}"
    if column in _MASTER_KEYS:
        return f"the {_MASTER_KEYS[column]}"
    if column == "doc_type" and isinstance(value, str):
        return value
    if isinstance(value, bool) or value is None:
        return json.dumps(value)
    if isinstance(value, int | float):
        return str(value)
    return f"the {column} in question"


def _where(where: dict[str, Any], labels: dict[str, str], texts: dict[str, str]) -> str:
    parts = [f"{col} is {_value(col, v, labels, texts)}" for col, v in sorted(where.items())]
    return " and ".join(parts) if parts else "any"


def describe(expr: Any, labels: dict[str, str], texts: dict[str, str] | None = None) -> str:
    """A case expression in words, with documents named by ``labels``, a text the case
    writes on a line named by ``texts`` (the line it is on), and no case id. A part repeated
    in an ``and``/``or`` is written once."""
    texts = texts or {}
    if isinstance(expr, bool) or expr is None:
        return json.dumps(expr)
    if isinstance(expr, int | float):
        return str(expr)
    if isinstance(expr, str):
        return json.dumps(expr)
    if isinstance(expr, list):
        return ", ".join(describe(e, labels, texts) for e in expr)
    if not isinstance(expr, dict):
        return str(expr)
    if "var" in expr:
        return str(expr["var"])
    if "fact" in expr:
        return f"the fact {expr['fact']}"
    if "statutory" in expr:
        return f"the statutory rate {expr['statutory']}"
    if "policy" in expr:
        return f"the policy value {expr['policy']}"
    if "field" in expr:
        ref = expr["field"]
        key = dict(ref.get("key") or {})
        col = ref.get("col")
        doc = key.get("doc_id")
        if doc in labels:
            return f"the {labels[doc]}'s {col}"
        named = next((_MASTER_KEYS[k] for k in key if k in _MASTER_KEYS), ref.get("table"))
        return f"the {named}'s {col}"
    if "sum" in expr:
        ref = expr["sum"]
        return (f"the sum of {ref.get('col')} over {ref.get('table')} rows whose"
                f" {_where(dict(ref.get('where') or {}), labels, texts)}")
    if "count" in expr:
        ref = expr["count"]
        return (f"the number of {ref.get('table')} rows whose"
                f" {_where(dict(ref.get('where') or {}), labels, texts)}")
    op, args = expr.get("op"), [describe(a, labels, texts) for a in expr.get("args") or []]
    if op in _INFIX:
        if op in ("mul", "div"):
            args = [a if a.startswith("(") or " " not in a or a.startswith("the ") and not any(
                w in a for w in ("larger of", "smaller of", "rounded", " + ", " - "))
                else f"({a})" for a in args]
        inner = f" {_INFIX[op]} ".join(args)
        return f"({inner})" if op in ("add", "sub") and len(args) > 1 else inner
    if op in ("and", "or"):
        args = list(dict.fromkeys(args))
        return f" {op} ".join(f"({a})" if " and " in a or " or " in a else a for a in args)
    if op == "not":
        return f"not ({args[0]})"
    if op == "max":
        return "the larger of " + " and ".join(args)
    if op == "min":
        return "the smaller of " + " and ".join(args)
    if op == "round_vnd":
        inner = args[0]
        if " " in inner and not inner.startswith("(") and not inner.startswith("the "):
            inner = f"({inner})"
        return f"{inner} rounded to whole VND"
    return f"{op} of " + ", ".join(args)


def _top(text: str) -> str:
    """An expression without the brackets around the whole of it."""
    if text.startswith("(") and text.endswith(")"):
        depth = 0
        for n, ch in enumerate(text):
            depth += {"(": 1, ")": -1}.get(ch, 0)
            if depth == 0 and n < len(text) - 1:
                return text
        return text[1:-1]
    return text


# --- labels ---------------------------------------------------------------------------------


Labels = dict[str, str]


def _labels(answer: Any, steps: list[dict]) -> tuple[Labels, Labels, Labels]:
    """Labels of the case's documents and approvals, and each document's type."""
    own = getattr(answer, "case_id", None)
    types: dict[str, str] = {}
    earlier: set[str] = set()
    for d in answer.final_state.get("document", []):
        types[str(d["doc_id"])] = str(d["doc_type"])
        if own is not None and d.get("case_id") not in (None, "", own):
            earlier.add(str(d["doc_id"]))
    made: list[str] = []
    for s in steps:
        doc = (s.get("params") or {}).get("doc")
        if s["type"] in ("create_document", "record_external_fact") and isinstance(doc, dict):
            types.setdefault(str(doc["id"]), str(doc.get("doc_type")))
            made.append(str(doc["id"]))
    labels: dict[str, str] = {}
    used: set[str] = set()

    def give(doc_id: str, base: str) -> None:
        label, n = base, 1
        while label in used:
            n += 1
            label = f"{base}_{n}"
        labels[doc_id] = label
        used.add(label)

    for doc_id in [d for d in types if d not in made]:
        give(doc_id, f"earlier_{types[doc_id]}" if doc_id in earlier else types[doc_id])
    for doc_id in made:
        if doc_id not in labels:
            give(doc_id, types[doc_id])
    approvals: dict[str, str] = {}
    for s in steps:
        params = s.get("params") or {}
        if s["type"] == "request_approval":
            base = str(params.get("approval_type") or "approval")
            label, n = base, 1
            while label in approvals.values():
                n += 1
                label = f"{base}_{n}"
            approvals[str(params.get("id"))] = label
    return labels, approvals, types


# --- guidance -------------------------------------------------------------------------------


def _price(price: Any, labels: dict[str, str]) -> str:
    if price is None:
        return "left blank"
    if isinstance(price, dict) and "fact" in price:
        return f"from the fact {price['fact']} (released to the case)"
    if isinstance(price, dict) and "var" in price:
        return f"at the amount {price['var']} computed earlier"
    if isinstance(price, dict):
        return f"at {describe(price, labels)}"
    return "at the price the records give"


def _document_guidance(step: dict, labels: dict[str, str], partner_kind: dict[str, str]) -> str:
    doc = step["params"]["doc"]
    label = labels[str(doc["id"])]
    parts = [f"Draft the {label} (type {doc.get('doc_type')})"]
    partner = doc.get("partner_id")
    if partner:
        kind = partner_kind.get(str(partner), "partner")
        parts[0] += (f" for the partner concerned (a {kind}): set partner_id to that {kind}'s"
                     " code from the partner table")
    else:
        parts[0] += "; it is with no partner: leave partner_id empty"
    source = doc.get("source_doc_id")
    if source in labels:
        parts.append(f"It is made from the {labels[source]}: name that document as its source"
                     " (source_doc_id)")
    if doc.get("note"):
        parts.append("Write a note on it saying what it is and naming, by their codes, the"
                     " people, partners and records it concerns")
    lines = doc.get("lines") or []
    if lines:
        with_item = any(line.get("item_id") for line in lines)
        each = [_price(line.get("unit_price"), labels) for line in lines]
        prices = (sorted(set(each)) if len(set(each)) == 1
                  else [f"line {n} priced {price}" for n, price in enumerate(each, 1)])
        rates = sorted({describe(line.get("vat_rate"), labels) for line in lines
                        if line.get("vat_rate") is not None})
        items = "one per item" if with_item else "without an item"
        priced = "; ".join(prices) if len(prices) > 1 else f"priced {prices[0]}"
        parts.append(f"It has {len(lines)} line(s), {items}, {priced}")
        if not with_item:
            # quantity 1 is the shape of a line priced at a whole amount, no case figure
            ones = [n for n, line in enumerate(lines, 1) if line.get("quantity") == 1]
            if len(ones) == len(lines):
                parts.append("Each line gives the description of what it covers, quantity 1")
            elif ones:
                parts.append("Each line gives the description of what it covers; line(s) "
                             f"{', '.join(map(str, ones))} quantity 1, the others their"
                             " quantity as the request states them")
            else:
                parts.append("Each line gives the description of what it covers and its"
                             " quantity, as the request states them")
        if rates:
            parts.append(f"VAT rate {', '.join(rates)}")
    else:
        parts.append("It has no lines")
    return ". ".join(parts) + "."


def _recipient(to: Any, answer: Any, roles: set[str], partner_kind: dict[str, str]) -> str:
    if to in roles:
        return f"role {to}"
    if to in partner_kind:
        return f"the {partner_kind[to]} concerned"
    employees = {str(e.get("employee_id")) for e in answer.final_state.get("employee", [])}
    return "the employee concerned" if to in employees else "the person concerned"


def _guided(step: dict, labels: dict[str, str], approvals: dict[str, str], answer: Any,
            roles: set[str], partner_kind: dict[str, str],
            texts: dict[str, str]) -> tuple[dict, str]:
    """The params and guidance of one case step."""
    kind, given = step["type"], dict(step.get("params") or {})

    employees = {str(e.get("employee_id")) for e in
                 (getattr(answer, "final_state", None) or {}).get("employee", [])}

    def doc(value: Any) -> str:
        """The label of a record: a document's, an approval's, else the kind of the partner
        or the employee it is (never its code)."""
        if isinstance(value, dict):
            value = value.get("id")
        value = str(value)
        if value in labels:
            return labels[value]
        if value in approvals:
            return approvals[value]
        if value in partner_kind:
            return partner_kind[value]
        if value in employees:
            return "employee"
        # Another record of the case (a knowledge article, an item): the kind of its table.
        for table, found in (getattr(answer, "final_state", None) or {}).items():
            key = PRIMARY_KEY.get(table)
            if table != "document" and key and any(str(r.get(key)) == value for r in found):
                return str(table)
        return "document"

    def appr(value: Any) -> str:
        return approvals.get(str(value), "approval")

    if kind == "create_document":
        d = given["doc"]
        return ({"doc": doc(d), "doc_type": str(d.get("doc_type"))},
                _document_guidance(step, labels, partner_kind))
    if kind == "record_external_fact":
        d = given["doc"]
        return ({"doc": doc(d), "doc_type": str(d.get("doc_type")),
                 "event_kind": str(given.get("event_kind") or "RECORDED")},
                f"The {step['actor']} provides the {doc(d)}.")
    if kind == "check":
        text = _top(describe(given.get("expr"), labels, texts))
        ref = doc(given.get("ref"))
        return ({"expr": text, "ref": ref, "flag_reason": f"The condition does not hold: {text}"},
                f"Check that {text}. Read the records it names. If it holds, finish with pass;"
                f" if not, flag the {ref} with the figures you found and finish with flag.")
    if kind == "compute_amount":
        text = _top(describe(given.get("expr"), labels, texts))
        var = str(given.get("var"))
        return ({"var": var, "expr": text},
                f"Compute {var} = {text}. Read the figures, then call compute_amount with the"
                " formula written over those figures (and names of facts or amounts computed"
                " before), so the platform computes the value.")
    if kind == "flag_exception":
        ref = doc(given.get("ref"))
        if ref in PRIMARY_KEY and ref != "document":
            return ({"ref": ref, "reason": "what is wrong with it"},
                    f"Raise an exception flag on the {ref} that is wrong: read the {ref}"
                    " records first, then flag that record, saying what is wrong with it.")
        return ({"ref": ref, "reason": "what is wrong with it"},
                f"Raise an exception flag on the {ref}, saying what is wrong with it.")
    if kind == "update_status":
        key = given.get("key") if isinstance(given.get("key"), dict) else {}
        table = str(given.get("table") or "document")
        label = doc(key.get("doc_id")) if table == "document" else table
        status = str(given.get("status") or "")
        return ({"table": table, "key": label, "status": status},
                f"Set the {label} to {status}.")
    if kind == "request_approval":
        atype = str(given.get("approval_type") or "")
        return ({"id": appr(given.get("id")), "doc": doc(given.get("doc")), "approval_type": atype},
                f"Request approval of type {atype} for the {doc(given.get('doc'))}; the policy"
                " routes it to its approver.")
    if kind == "decide_approval":
        return ({"approval": appr(given.get("approval")),
                 "decision": str(given.get("decision") or "")}, "")
    if kind == "reconcile":
        return ({"doc": doc(given.get("doc")), "ordered": doc(given.get("ordered")),
                 "received": doc(given.get("received"))},
                f"Reconcile the {doc(given.get('doc'))}: compare it with what the"
                f" {doc(given.get('ordered'))} ordered and the {doc(given.get('received'))}"
                " received, within the policy's tolerances.")
    if kind == "pay":
        out = {"id": "payment", "request": doc(given.get("request")),
               "approval": appr(given.get("approval"))}
        text = (f"Pay the approved {doc(given.get('request'))} (approval"
                f" {appr(given.get('approval'))}) to the payee's account on file")
        if given.get("invoice") is not None:
            out["invoice"] = doc(given.get("invoice"))
            text += f", against the {doc(given.get('invoice'))}"
        return out, text + "."
    if kind == "notify":
        to = _recipient(given.get("to"), answer, roles, partner_kind)
        return ({"ref": doc(given.get("ref")), "to": to, "approval": appr(given.get("approval"))},
                f"Notify {to} about the {doc(given.get('ref'))}, under approval"
                f" {appr(given.get('approval'))}.")
    if kind == "wait":
        return ({"approval": appr(given.get("approval"))}, "")
    if kind == "stop":
        return ({"reason": "End of the process"}, "")
    if kind == "open_case":
        return ({"title": "Case run"}, "")
    return ({}, "")


def guided_template(case_dir: Path, answer: Any) -> dict:
    """The case's own path (``oracle_template``) with labelled params and guidance."""
    tpl = {**oracle_template(case_dir, answer), "id": "oracle-path",
           "name": "The case's own path, with guidance"}
    case_steps = {str(s["id"]): s for s in answer.process.get("steps") or []}
    labels, approvals, _ = _labels(answer, list(case_steps.values()))
    partner_kind = {str(p.get("partner_id")): str(p.get("type") or "partner")
                    for p in answer.final_state.get("partner", [])}
    with (Path(case_dir) / "roles.csv").open(newline="", encoding="utf-8") as f:
        roles = {row["role_code"] for row in csv.DictReader(f)}
    texts: dict[str, str] = {}
    lines: list[tuple[str, Any]] = []  # the case's own documents first, then given ones
    for s in case_steps.values():
        doc = (s.get("params") or {}).get("doc")
        if isinstance(doc, dict):
            lines += [(str(doc.get("id")), r.get("description")) for r in doc.get("lines") or []]
    lines += [(str(r.get("doc_id")), r.get("description"))
              for r in answer.final_state.get("document_line", [])]
    for doc_id, text in lines:
        if isinstance(text, str) and text and doc_id in labels:
            texts.setdefault(text, f"the description of a line of the {labels[doc_id]}")
    for step in tpl["steps"]:
        sid = str(step["id"])
        if sid.endswith("-decide") and sid not in case_steps:
            wait = case_steps[sid[: -len("-decide")]]
            step["params"] = {"approval": approvals.get(str(wait["params"].get("approval")),
                                                        "approval"),
                              "decision": "Approved"}
            continue
        params, guidance = _guided(case_steps[sid], labels, approvals, answer, roles,
                                   partner_kind, texts)
        if step["type"] == "wait":
            params = {**params, "for": step["params"]["for"]}
        step["params"] = params
        if guidance:
            step["guidance"] = guidance
    return tpl


# --- the set --------------------------------------------------------------------------------


def _status(template: dict) -> str:
    from tonomyx.governance.template import load_template
    from tonomyx.governance.validate import validate

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "t.json"
        path.write_text(json.dumps(template), encoding="utf-8")
        try:
            loaded = load_template(path)
        except Exception:  # noqa: BLE001 (any refusal makes the template invalid)
            return "invalid"
    return "invalid" if any(f.level == "error" for f in validate(loaded)) else "valid"


def _refuse_another_set(out: Path) -> None:
    """Refuse a folder that holds anything but an unfrozen oracle set of this script (mode
    ``oracle``, engine fingerprint ``dev``): a drafted or frozen governance set is never
    overwritten (final review 2, I7)."""
    if not out.exists() or not any(out.iterdir()):
        return
    manifest_path = out / "manifest.json"
    manifest = (json.loads(manifest_path.read_text(encoding="utf-8"))
                if manifest_path.is_file() else {})
    if (manifest.get("mode") != "oracle" or manifest.get("engine_fingerprint") != "dev"
            or "frozen_at" in manifest or "set_hash" in manifest):
        raise ValueError(f"{out} is not an oracle set of this script; refusing to overwrite it")


def write_set(out: Path, templates: dict[str, dict]) -> Path:
    """Write ``templates`` (by process) as a set folder of mode ``oracle``; returns ``out``."""
    import hashlib

    out = Path(out)
    _refuse_another_set(out)
    (out / "templates").mkdir(parents=True, exist_ok=True)
    for stale in (out / "templates").glob("*.json"):
        stale.unlink()
    entries: dict[str, dict] = {}
    for process, template in sorted(templates.items()):
        path = out / "templates" / f"{process}.json"
        path.write_text(json.dumps(template, indent=1, ensure_ascii=False) + "\n", "utf-8")
        entries[process] = {"status": _status(template),
                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "rounds": 0}
    now = datetime.now(UTC).isoformat()
    manifest = {"name": out.name, "mode": "oracle", "model": "oracle",
                "model_digest": "none", "seed": None, "engine_fingerprint": "dev",
                "started_at": now, "drafted_at": now, "processes": entries,
                "note": "Built by scripts/oracle_dev_set.py from the dev cases' own paths;"
                        " a diagnostic set, never a drafted governance."}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", "utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    from tonomyx.bench.cases import DEV_BENCH_ROOT, answer_side, read_meta

    templates: dict[str, dict] = {}
    for case_dir in sorted(p for p in DEV_BENCH_ROOT.glob("CASE-DEV-*") if p.is_dir()):
        process = str(read_meta(case_dir)["process"])
        if process in templates:
            print(f"{case_dir.name}: process {process} already has a template", file=sys.stderr)
            return 1
        templates[process] = guided_template(case_dir, answer_side(case_dir))
    try:
        out = write_set(args.out, templates)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    bad = sorted(p for p, e in manifest["processes"].items() if e["status"] != "valid")
    print(f"{out}: templates={len(templates)} invalid={bad}")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
