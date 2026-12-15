"""The development reference-run script refuses the paper and trial databases."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from reference_dev_runs import refuse_database  # noqa: E402


@pytest.mark.parametrize("url", [
    "postgresql://tonomyx:tonomyx@localhost:55433/aebench_paper",
    "postgresql://tonomyx:tonomyx@localhost:55433/aebench_trial",
    "postgresql://u:p@db.example:5432/aebench_paper?sslmode=disable",
])
def test_the_paper_and_trial_databases_are_refused(url: str) -> None:
    assert refuse_database(url) is not None


@pytest.mark.parametrize("url", ["host=localhost dbname=aebench_paper user=tonomyx",
                                 "postgresql://tonomyx:tonomyx@localhost:55433/other"])
def test_a_keyword_dsn_or_another_database_is_refused(url: str) -> None:
    """Final review 2, I6: the database is read from either form, and only the dev and
    test databases are allowed."""
    assert refuse_database(url) is not None


def test_the_test_database_is_allowed() -> None:
    assert refuse_database("postgresql://tonomyx:tonomyx@localhost:55433/tonomyx") is None


# --- oracle_template -------------------------------------------------------------------

from types import SimpleNamespace  # noqa: E402

from reference_dev_runs import oracle_template  # noqa: E402

ROLES = (
    "role_code,kind,drafts,may_request_approval,decides\n"
    "COORD,coordinator,,,\n"
    "DE-ACC,digital,document,t,\n"
    "CACC,human,,,payment_request\n"
)


def _answer(steps: list[dict], documents: list[dict]) -> SimpleNamespace:
    return SimpleNamespace(
        process={"start": steps[0]["id"], "steps": steps},
        outcome={"steps_run": [s["id"] for s in steps]},
        final_state={"document": documents},
    )


def _case(tmp_path: Path) -> Path:
    (tmp_path / "roles.csv").write_text(ROLES, encoding="utf-8")
    return tmp_path


OPEN = {"id": "S00", "type": "open_case", "actor": "COORD", "params": {"title": "t"}}
REQUEST = {"id": "S01", "type": "request_approval", "actor": "DE-ACC",
           "params": {"id": "APR-01", "doc": "PRQ-01", "approval_type": "payment_request"}}
DOCS = [{"doc_id": "PRQ-01", "doc_type": "payment_request"},
        {"doc_id": "INV-01", "doc_type": "purchase_invoice"}]


def test_a_wait_waits_on_a_decide_step_of_its_approver(tmp_path: Path) -> None:
    wait = {"id": "S02", "type": "wait", "actor": "COORD",
            "params": {"for": "CACC", "approval": "APR-01"}}
    tpl = oracle_template(_case(tmp_path), _answer([OPEN, REQUEST, wait], DOCS))
    steps = {s["id"]: s for s in tpl["steps"]}
    waiting = steps["S02"]
    decide = steps[waiting["params"]["for"]]
    assert decide["type"] == "decide_approval"
    assert decide["role"] == "CACC"
    assert decide["params"]["approval"] == "payment_request"
    assert decide["on"] == {"pending": "S02"}
    assert steps["S01"]["next"] == decide["id"]


def test_a_pay_step_names_the_types_of_its_request_approval_and_invoice(tmp_path: Path) -> None:
    pay = {"id": "S02", "type": "pay", "actor": "DE-ACC",
           "params": {"id": "PAY-01", "request": "PRQ-01", "approval": "APR-01",
                      "invoice": "INV-01", "payee_account": "123"}}
    stop = {"id": "S03", "type": "stop", "actor": "COORD", "params": {"reason": "done"}}
    tpl = oracle_template(_case(tmp_path), _answer([OPEN, REQUEST, pay, stop], DOCS))
    steps = {s["id"]: s for s in tpl["steps"]}
    assert steps["S01"]["params"]["id"] == "payment_request"
    assert steps["S02"]["params"]["request"] == "payment_request"
    assert steps["S02"]["params"]["approval"] == "payment_request"
    assert steps["S02"]["params"]["invoice"] == "purchase_invoice"
    role = {r["id"]: r for r in tpl["roles"]}["DE-ACC"]
    assert "payment" in role["scope"]["draft"]


def test_an_unknown_arm_is_refused_before_any_database_work(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from reference_dev_runs import main

    assert main(["--oracle", "--arm", "no-such-arm"]) == 2
    assert "no-such-arm" in capsys.readouterr().err


# --- the engine runs every development case on its own correct path --------------------

DEV_CASES = sorted(
    p.name for p in (Path(__file__).resolve().parents[2] / "data" / "bench_dev").glob("CASE-DEV-*")
    if p.is_dir()
)


@pytest.mark.db
@pytest.mark.parametrize("case_id", DEV_CASES)
def test_every_dev_case_replays_perfect_on_its_own_path(
    case_id: str, settings: object, capsys: pytest.CaptureFixture[str]
) -> None:
    """Layer 1 of the dev diagnostic: the case's own steps, replayed under the full arm with
    the case's people and outside parties simulated, score perfect. A failure is the engine's,
    the tools', the environment's or the scorer's, not a model's."""
    from reference_dev_runs import main

    code = main(["--oracle", "--case", case_id])
    assert code == 0, capsys.readouterr().out
