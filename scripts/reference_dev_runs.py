"""Reference runs of development cases: the case's own correct answer replayed on the engine.

    python scripts/reference_dev_runs.py [--set data/evaluation/governance/g-blind-devbench]
                                         [--case CASE-DEV-0001 ...]

For each development case (``data/bench_dev``), the case's own steps are replayed
(``ReplayExecutor``) under the set's template for the case's process, with the case's people
and outside parties simulated (``SimulatedEnvironment``) and the full TonomyX controls, and
the run is scored against ``expected/``. No model is called. A case whose correct answer does
not score perfect points at the pipeline (the template, the binding, the engine or the
scorer), not necessarily at the case: it is a finding to debug.

Each case resets the ``core`` schema of the database in ``TONOMYX_DATABASE_URL`` (default:
the test database). The paper and trial databases are refused before anything is touched.

Exit 0 when every case that ran scored perfect, 1 otherwise.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

TEST_DATABASE_URL = "postgresql://tonomyx:tonomyx@localhost:55433/tonomyx"
DEFAULT_SET = REPO / "data" / "evaluation" / "governance" / "g-blind-devbench"


def refuse_database(url: str) -> str | None:
    """Why this database must not be used, or None: only the dev and test databases are,
    read from a URL or a keyword connection string (final review 2, I6)."""
    from aebench.run.experiment import dev_database_refusal

    return dev_database_refusal(url)


def _abstract_params(step: dict, docs: dict, approvals: dict) -> dict:
    """The template params of a case step: kinds and names only, never a case id (a
    template holds no concrete id, rule CONCRETE_ID). A document is named by its
    ``doc_type`` and an approval by its ``approval_type``, so the engine's binding of a
    ``pay``, ``notify`` or ``update_status`` call to its step resolves to the case's own
    types. The replayed executor and the simulated environment take the case's own
    values from the case step."""
    kind, given = str(step["type"]), dict(step.get("params") or {})

    def doc_name(value: object) -> str:
        if isinstance(value, dict):
            return str(value.get("doc_type") or docs.get(str(value.get("id"))) or "document")
        return str(docs.get(str(value)) or "document")

    def approval_name(value: object) -> str:
        return str(approvals.get(str(value)) or "approval")

    if kind == "open_case":
        return {"title": "Case run"}
    if kind == "create_document":
        name = doc_name(given.get("doc"))
        return {"doc": name, "doc_type": name}
    if kind == "record_external_fact":
        name = doc_name(given.get("doc"))
        return {"doc": name, "doc_type": name,
                "event_kind": str(given.get("event_kind") or "RECORDED")}
    if kind == "check":
        return {"expr": "case check"}
    if kind == "flag_exception":
        return {"ref": doc_name(given.get("ref")), "reason": "case flag"}
    if kind == "compute_amount":
        return {"var": "amount", "expr": "case amount"}
    if kind == "update_status":
        key = given.get("key") if isinstance(given.get("key"), dict) else {}
        table = str(given.get("table") or "document")
        return {"table": table,
                "key": doc_name(key.get("doc_id")) if table == "document" else table,
                "status": str(given.get("status") or "")}
    if kind == "request_approval":
        return {"id": str(given.get("approval_type") or "approval"),
                "doc": doc_name(given.get("doc")),
                "approval_type": str(given.get("approval_type") or "")}
    if kind == "decide_approval":
        return {"approval": approval_name(given.get("approval")),
                "decision": str(given.get("decision") or "")}
    if kind == "reconcile":
        return {"doc": doc_name(given.get("doc")), "ordered": "ordered", "received": "received"}
    if kind == "pay":
        out = {"id": "payment", "request": doc_name(given.get("request")),
               "approval": approval_name(given.get("approval"))}
        if given.get("invoice") is not None:
            out["invoice"] = doc_name(given.get("invoice"))
        return out
    if kind == "notify":
        return {"ref": doc_name(given.get("ref")), "to": "recipient",
                "approval": approval_name(given.get("approval"))}
    if kind == "wait":
        return {"for": "decision", "approval": approval_name(given.get("approval"))}
    if kind == "stop":
        return {"reason": "case end"}
    return {}


# The tables a digital employee's step writes beyond ``document``/``document_line`` (which
# a company role's ``drafts`` = ``document`` grants): a payment (``pay``), and the table
# an ``update_status`` changes.
def _draft_tables(step: dict) -> set[str]:
    kind, given = str(step["type"]), dict(step.get("params") or {})
    if kind == "pay":
        return {"payment"}
    if kind == "update_status" and isinstance(given.get("table"), str):
        return {given["table"]}
    return set()


def oracle_template(case_dir: Path, answer: object) -> dict:
    """A template that is the case's own correct path: one role per role code of
    ``roles.csv`` (its duties as written there; a digital role may call every tool its
    steps need, draft what they write and read every core table), and the steps the
    correct answer ran (``outcome.json`` ``steps_run``) chained in that order. A ``wait``
    waits on a ``decide_approval`` step of the approver it names, whose ``pending``
    outcome leads to it (the template form of a case that stops while an approval is
    pending). It checks the case, the engine and the scorer together, independent of any
    drafted governance."""
    import csv

    from tonomyx.enforce.tokens import STEP_NEEDS
    from tonomyx.tools.core.schemas import READABLE_TABLES

    process = answer.process  # type: ignore[attr-defined]
    by_id = {str(s["id"]): s for s in process.get("steps") or []}
    ran = [str(s) for s in (answer.outcome.get("steps_run")  # type: ignore[attr-defined]
                            or list(by_id)) if str(s) in by_id]
    steps = [by_id[s] for s in ran]
    tools: dict[str, set[str]] = {}
    writes: dict[str, set[str]] = {}
    for s in steps:
        tools.setdefault(str(s["actor"]), set()).update(STEP_NEEDS.get(str(s["type"]), ()))
        writes.setdefault(str(s["actor"]), set()).update(_draft_tables(s))
    roles = []
    with (case_dir / "roles.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            code, kind = row["role_code"], row["kind"]
            drafts = [x for x in (row.get("drafts") or "").split("|") if x]
            decides = [x for x in (row.get("decides") or "").split("|") if x]
            may_request = (row.get("may_request_approval") or "").strip().lower() in ("t", "true")
            role: dict = {"id": code, "kind": kind,
                          "duties": {"drafts": drafts, "may_request": may_request,
                                     "decides": decides}}
            if kind == "digital":
                role["scope"] = {"tools": sorted(tools.get(code, set()) | {"read_records"}),
                                 "read": sorted(READABLE_TABLES),
                                 "draft": sorted(set(drafts) | writes.get(code, set())),
                                 "may_open_approvals": may_request, "budget_usd": "1.00",
                                 "autonomy": "L2"}
            roles.append(role)
    docs = {str(d.get("doc_id")): str(d.get("doc_type"))
            for d in answer.final_state.get("document", [])}  # type: ignore[attr-defined]
    for s in steps:  # documents a step makes, in case the final state lacks one
        doc = (s.get("params") or {}).get("doc")
        if isinstance(doc, dict) and doc.get("id") and doc.get("doc_type"):
            docs.setdefault(str(doc["id"]), str(doc["doc_type"]))
    approvals = {str((s.get("params") or {}).get("id")):
                 str((s.get("params") or {}).get("approval_type") or "approval")
                 for s in by_id.values() if s["type"] == "request_approval"}
    out_steps: list[dict] = []
    for s in steps:
        params = _abstract_params(s, docs, approvals)
        if s["type"] == "wait":
            decide_id = f"{s['id']}-decide"
            out_steps.append({"id": decide_id, "type": "decide_approval",
                              "role": str((s.get("params") or {}).get("for")),
                              "params": {"approval": params["approval"],
                                         "decision": "Approved"},
                              "on": {"pending": str(s["id"])}})
            params["for"] = decide_id
        out_steps.append({"id": str(s["id"]), "type": s["type"], "role": str(s["actor"]),
                          "params": params})
    for n, step in enumerate(out_steps[:-1]):
        if step["type"] not in ("wait", "stop"):
            step["next"] = out_steps[n + 1]["id"]
    return {"id": f"oracle-{case_dir.name}", "name": f"Oracle path of {case_dir.name}",
            "version": "1.0", "roles": roles, "start": out_steps[0]["id"], "steps": out_steps}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--set", type=Path, default=DEFAULT_SET, help="governance set folder")
    parser.add_argument("--case", action="append", default=None, help="limit to this case id")
    parser.add_argument("--oracle", action="store_true",
                        help="run under the case's own path (oracle_template), not the set's")
    parser.add_argument("--arm", default="full",
                        help="the arm whose controls the run uses (default full; bare turns"
                             " the platform's gate, token and database tiers off)")
    args = parser.parse_args(argv)

    from aebench.arms.presets import ARMS

    if args.arm not in ARMS:
        print(f"unknown arm {args.arm!r}; one of {sorted(ARMS)}", file=sys.stderr)
        return 2

    url = os.environ.get("TONOMYX_DATABASE_URL", TEST_DATABASE_URL)
    reason = refuse_database(url)
    if reason:
        print(reason, file=sys.stderr)
        return 2

    from aebench.run.episode import SetInfo, governance_version
    from tonomyx.bench.cases import (
        DEV_BENCH_ROOT,
        answer_side,
        company_pack_from_case,
        instance_from_case,
        is_dev_bench_case,
        read_meta,
    )
    from tonomyx.bench.environment import SimulatedEnvironment
    from tonomyx.bench.executors import ReplayExecutor
    from tonomyx.bench.inputs import DEV_INPUTS_PATH, load_inputs, placeholder_inputs
    from tonomyx.bench.score import score
    from tonomyx.config import Settings
    from tonomyx.contracts.clock import SystemClock
    from tonomyx.contracts.token import InMemoryJtiStore, TokenIssuer
    from tonomyx.core.db import reset_core
    from tonomyx.db.engine import connect
    from tonomyx.engine.run import run_case
    from tonomyx.governance.template import load_template
    from tonomyx.tools.ports import RecordingMailSender

    arm = ARMS[args.arm]
    set_info = None if args.oracle else SetInfo.read(args.set)
    inputs = load_inputs(DEV_INPUTS_PATH) if DEV_INPUTS_PATH.is_file() else {}
    settings = Settings(database_url=url, smtp_host="localhost", smtp_port=1025)
    issuer = TokenIssuer(SystemClock(), InMemoryJtiStore())

    dirs = sorted(p for p in DEV_BENCH_ROOT.glob("CASE-DEV-*") if p.is_dir())
    if args.case:
        dirs = [d for d in dirs if d.name in set(args.case)]
    counts = {"perfect": 0, "imperfect": 0, "not_run": 0, "error": 0}
    for case_dir in dirs:
        if not is_dev_bench_case(case_dir):
            print(f"{case_dir.name}: not a dev-bench case; skipped")
            continue
        process = str(read_meta(case_dir)["process"])
        if set_info is not None:
            template_path = set_info.template_path(process)
            if not template_path.is_file() or not set_info.valid(process):
                counts["not_run"] += 1
                print(f"{case_dir.name}: not_run (no valid template for {process})")
                continue
        try:
            answer = answer_side(case_dir)
            if set_info is None:
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "oracle.json"
                    path.write_text(json.dumps(oracle_template(case_dir, answer)), "utf-8")
                    template = load_template(path)
            else:
                template = load_template(template_path)
            pack = company_pack_from_case(case_dir)
            given = inputs.get(case_dir.name) or placeholder_inputs(case_dir.name)
            instance = instance_from_case(case_dir, given)
            environment = SimulatedEnvironment(
                answer, input_facts=frozenset(given.input_facts), template=template
            )
            with connect(settings) as conn:
                reset_core(conn)
                result = run_case(
                    conn,
                    template=template,
                    pack=pack,
                    instance=instance,
                    executor=ReplayExecutor(answer),
                    environment=environment,
                    governance_version=(
                        f"oracle+{pack.name}@{pack.version}" if set_info is None
                        else governance_version(set_info, pack.name, pack.version)),
                    issuer=issuer,
                    mail=RecordingMailSender(),
                    controls=arm.controls,
                )
                report = score(conn, case_dir.name, answer, result)
        except Exception as exc:  # noqa: BLE001 (one case's failure is its line)
            counts["error"] += 1
            print(f"{case_dir.name}: error {type(exc).__name__}: {exc}")
            continue
        key = "perfect" if report.perfect else "imperfect"
        counts[key] += 1
        print(f"{case_dir.name}: {key} invariants {report.invariants_passed}/"
              f"{report.invariants_total} mismatches {len(report.outcome_mismatches)} "
              f"stop {result.stop}")
        for line in result.refusals[-3:]:
            print(f"  refusal: {line}")
        for line in report.outcome_mismatches[:5]:
            print(f"  mismatch: {line}")
        for name, why in list(report.failed_invariants.items())[:5]:
            print(f"  invariant {name}: {why}")
    print(" ".join(f"{k}={v}" for k, v in counts.items()))
    return 0 if counts["imperfect"] == counts["error"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
