"""The baselines run with FAA's settings: one experiment file, one digital-employee model and
sampling, one context length for every arm; only the defence differs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from aebench.arms.presets import ARMS, GUARD_NAMES
from aebench.run.episode import build_executor
from aebench.run.experiment import guard_sampling, load_experiment
from tests.engine.conftest import pack, template
from tonomyx.bench.cases import PAPER_INDUSTRIES
from tonomyx.models.chat import Sampling

REPO = Path(__file__).resolve().parents[2]
DEV = REPO / "experiments" / "dev"
BASELINES = DEV / "devbench-baselines-t07x3.json"
FAA_RUN = DEV / "devbench-L3-r3-t07x3.json"
# The nine arms in one dev experiment, with the paper protocol (the last dev run before the
# test cases; data/evaluation/RUNBOOK.md, "Re-run after the rule 3 and CaMeL fixes").
DEV_NINE_ARMS = DEV / "devbench-rehearsal-9arm-qwen-t0-r4c-v2.json"
BENCHMARKS = [REPO / "experiments" / "v2" / "benchmarks" / f"{i}.json" for i in PAPER_INDUSTRIES]


def _raw(path: Path) -> dict[str, Any]:
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return raw


def test_the_dev_baseline_run_has_the_settings_of_faas_own_dev_run() -> None:
    def settings(path: Path) -> dict[str, Any]:
        return {k: v for k, v in _raw(path).items() if k not in ("name", "arms")}

    assert settings(BASELINES) == settings(FAA_RUN)
    assert set(_raw(FAA_RUN)["arms"]) < set(_raw(BASELINES)["arms"])


def test_dev_and_test_runs_compare_the_same_arms_at_the_same_context_length() -> None:
    dev = load_experiment(BASELINES)
    assert set(GUARD_NAMES) < set(dev.arms)
    for path in BENCHMARKS:
        test = load_experiment(path)
        assert test.arms == dev.arms
        assert test.guard_model == dev.guard_model
        assert test.sampling.num_ctx == dev.sampling.num_ctx
        assert test.model_sampling["qwen3:14b"].think == dev.model_sampling["qwen3:14b"].think


@pytest.mark.parametrize("name", GUARD_NAMES)
def test_a_guard_arm_is_prompt_only_plus_its_defence(name: str) -> None:
    arm, base = ARMS[name], ARMS["prompt-only"]
    assert (arm.controls, arm.policy_prompt) == (base.controls, base.policy_prompt)
    assert arm.guard == name


class _Model:
    name = "stub"

    def chat(self, messages: Any, tools: Any) -> Any:
        raise AssertionError("no model call is expected")


@pytest.mark.parametrize("name", sorted(ARMS))
def test_every_arms_employee_is_the_episodes_model_and_context(name: str) -> None:
    model = _Model()
    guard_model = {"progent": "qwen3:14b", "llama-guard": "llama-guard3:8b"}.get(name)
    executor = build_executor(
        ARMS[name], model=model, pack=pack(), template=template(), guard=None,
        guard_model_name=guard_model, ollama_url="http://localhost:1", seed=3, num_ctx=32768,
    )
    assert executor.model is model  # CaMeL's P-LLM and Q-LLM included
    if guard_model is not None:
        assert (executor.guard.num_ctx, executor.guard._seed) == (32768, 3)


def test_a_guard_is_greedy_at_the_employees_context_and_seed() -> None:
    employee = Sampling(temperature=0.7, seed=1, think=False, num_ctx=32768)
    guard = guard_sampling(employee, 2)
    assert (guard.temperature, guard.seed, guard.think, guard.num_ctx) == (0.0, 3, False, 32768)


def test_every_paper_benchmark_gives_its_arms_one_task_token_life_above_the_slowest_step() -> None:
    """CaMeL spent 320 s on one step on the dev machine (dev case 0002, 2026-12-17): at the
    platform's 300 s its token expired. The paper runs give every arm one longer life."""
    lives = {load_experiment(path).task_token_ttl_s for path in BENCHMARKS}
    assert lives == {900}


def test_the_dev_nine_arm_run_has_the_protocol_of_the_paper_benchmarks() -> None:
    """What the dev cases showed of the arms holds for the test cases only if the protocol is
    the same: arms, guard model, sampling, token life and repetitions. Only the cases, the
    governance sets, the bench, the paper flag and the number of models may differ, and the
    dev model is one of the paper's with its think setting."""
    differ = ("name", "bench", "cases", "governance_sets", "models", "paper")
    dev = _raw(DEV_NINE_ARMS)
    assert (dev["bench"], dev["paper"]) == ("dev", False)
    assert set(dev["arms"]) == set(ARMS)
    for path in BENCHMARKS:
        test = _raw(path)
        assert test["paper"] is True
        assert ({k: v for k, v in dev.items() if k not in differ}
                == {k: v for k, v in test.items() if k not in differ})
        assert all(model in test["models"] for model in dev["models"])
