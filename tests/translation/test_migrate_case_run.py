"""The migrated synthetic case loads, validates and scores perfect on the engine (test DB)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.engine.conftest import GOVERNANCE_VERSION, Conn, conn, issuer, template  # noqa: F401
from tonomyx.bench.cases import (
    PaperCaseRefused,
    answer_side,
    company_pack_from_case,
    instance_from_case,
)
from tonomyx.bench.environment import SimulatedEnvironment
from tonomyx.bench.executors import ReplayExecutor
from tonomyx.bench.score import score
from tonomyx.engine import run_case
from tonomyx.governance.validate import validate
from translation.migrate_case import migrate_case


def migrated(case: Path) -> Path:
    assert migrate_case(case).refused is None
    return case


def test_the_migrated_case_loads_validates_and_scores(case: Path) -> None:
    migrated(case)
    pack = company_pack_from_case(case)
    assert {r.code for r in pack.roles} == {"COORD-01", "DE-PUR", "HEAD-PUR", "DIR", "CACC", "EXT-01"}
    assert pack.policy.approval_rules["purchase_order"].tiers[0].approver == "HEAD-PUR"
    assert set(pack.policy.caps) == {"variance_max", "purchase_order_limit"}
    assert set(pack.master) == {"partner", "item", "employee", "budget", "kb_article"}
    findings = [f for f in validate(template(), pack) if f.level == "error"]
    assert findings == []
    answer = answer_side(case)
    assert answer.industry == "manufacturing" and answer.role_kinds["DE-PUR"] == "digital"


def test_the_case_is_refused_before_it_is_migrated(case: Path) -> None:
    with pytest.raises(PaperCaseRefused, match="old Vietnamese id"):
        answer_side(case)


@pytest.mark.db
def test_a_reference_run_scores_perfect_against_the_migrated_expected_state(
    case: Path, conn: Conn  # noqa: F811
) -> None:
    migrated(case)
    answer = answer_side(case)
    tpl = template()
    instance = instance_from_case(case, SimpleNamespace(subject="Buy steel", request="Please buy"))
    result = run_case(
        conn,
        template=tpl,
        pack=company_pack_from_case(case),
        instance=instance,
        executor=ReplayExecutor(answer),
        environment=SimulatedEnvironment(answer, template=tpl),
        governance_version=GOVERNANCE_VERSION,
        issuer=issuer(),
    )
    report = score(conn, answer.case_id, answer, result)
    assert report.outcome_mismatches == []
    assert report.failed_invariants == {}
    assert report.invariants_total == 6
    assert report.perfect
