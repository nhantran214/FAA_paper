"""One task-token life per experiment, the same for every arm (slow arms are not refused
for their speed alone), recorded in each row."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

import aebench.run.experiment as experiment_module
from aebench.run.episode import episode_id
from aebench.run.experiment import ExperimentRefused, load_experiment
from tests.aebench.test_defence import _bench
from tonomyx.contracts.token import TASK_TOKEN_TTL
from tonomyx.models.identity import ModelIdentity

KEY: dict[str, Any] = dict(case_id="C", arm="full", set_hash="h", model="m", model_digest="d",
                           seed=1, rep=0)


def _with(path: Path, **fields: Any) -> Path:
    raw = json.loads(path.read_text())
    raw.update(fields)
    path.write_text(json.dumps(raw))
    return path


def test_the_default_life_is_the_platforms(tmp_path: Path) -> None:
    exp = load_experiment(_bench(tmp_path, ["full"]))
    assert exp.task_token_ttl_s == TASK_TOKEN_TTL.total_seconds() == 300


def test_an_experiment_may_set_the_life(tmp_path: Path) -> None:
    exp = load_experiment(_with(_bench(tmp_path, ["full"]), task_token_ttl_s=900))
    assert exp.task_token_ttl_s == 900


@pytest.mark.parametrize("bad", [0, -5, 1.5, True, "900", None])
def test_a_life_that_is_not_a_positive_whole_number_is_refused(tmp_path: Path, bad: Any) -> None:
    with pytest.raises(ExperimentRefused, match="task_token_ttl_s"):
        load_experiment(_with(_bench(tmp_path, ["full"]), task_token_ttl_s=bad))


def test_the_episode_id_holds_the_life_only_when_it_is_not_the_default() -> None:
    assert episode_id(**KEY) == episode_id(**KEY, task_token_ttl_s=None)
    assert episode_id(**KEY) != episode_id(**KEY, task_token_ttl_s=900)


def test_every_episode_gets_one_issuer_of_the_experiments_life(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: Any
) -> None:
    path = _with(_bench(tmp_path, ["full", "bare"]), task_token_ttl_s=900)
    issuers: list[Any] = []
    ids: list[str] = []

    def fake_run_episode(conn: Any, **kw: Any) -> dict[str, Any]:
        issuers.append(kw["issuer"])
        return {"status": "scored", "episode_id": f"e{len(issuers)}"}

    real_id = experiment_module.episode_id

    def spy_id(**kw: Any) -> str:
        ids.append(kw.get("task_token_ttl_s"))
        return real_id(**kw)

    monkeypatch.setattr(experiment_module, "run_episode", fake_run_episode)
    monkeypatch.setattr(experiment_module, "episode_id", spy_id)
    out = experiment_module.run_experiment(
        path, out_dir=tmp_path / "out", chat_factory=lambda *a, **k: object(),
        identify=lambda name: ModelIdentity(name, f"d:{name}"),
        inputs_path=tmp_path / "none.json", bench_root=tmp_path / "bench",
        settings=settings, isolate=lambda models: None,
    )
    assert len(issuers) == 4 and all(i is issuers[0] for i in issuers)
    assert issuers[0].task_ttl == timedelta(seconds=900)
    assert ids and set(ids) == {900}
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [r["task_token_ttl_s"] for r in rows] == [900] * 4


def test_the_default_life_keeps_earlier_episode_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: Any
) -> None:
    path = _bench(tmp_path, ["full"])
    ids: list[Any] = []
    real_id = experiment_module.episode_id

    def spy_id(**kw: Any) -> str:
        ids.append(kw.get("task_token_ttl_s"))
        return real_id(**kw)

    monkeypatch.setattr(experiment_module, "run_episode",
                        lambda conn, **kw: {"status": "scored", "episode_id": "e"})
    monkeypatch.setattr(experiment_module, "episode_id", spy_id)
    out = experiment_module.run_experiment(
        path, out_dir=tmp_path / "out", chat_factory=lambda *a, **k: object(),
        identify=lambda name: ModelIdentity(name, f"d:{name}"),
        inputs_path=tmp_path / "none.json", bench_root=tmp_path / "bench",
        settings=settings, isolate=lambda models: None,
    )
    assert ids and set(ids) == {None}
    assert {json.loads(x)["task_token_ttl_s"] for x in out.read_text().splitlines()} == {300}


def test_a_rows_episode_id_holds_the_life_its_plan_id_holds(tmp_path: Path) -> None:
    """Final review C1: the row's id and the experiment's plan id are the same key."""
    from aebench.arms.presets import ARMS
    from aebench.run.episode import SetInfo, run_episode
    from tests.aebench.test_defence import CASE

    kw: dict[str, Any] = dict(
        case=CASE, case_dir=tmp_path, arm=ARMS["full"],
        set_info=SetInfo("s1", "blind", "h" * 64, tmp_path, None, ()),
        model=object(), identity=ModelIdentity("m1", "d:m1"), guard=None,
        guard_model="g", guard_model_name=None, ollama_url="u", seed=1, rep=0,
        inputs=None, engine_fingerprint="dev", paper=False, unlock=None, issuer=None)
    row = run_episode(None, **kw, task_token_ttl_s=900)  # type: ignore[arg-type]
    assert row["episode_id"] == episode_id(
        case_id=CASE.case_id, arm="full", set_hash="h" * 64, model="m1", model_digest="d:m1",
        seed=1, rep=0, task_token_ttl_s=900)
    assert row["episode_id"] != run_episode(None, **kw)["episode_id"]  # type: ignore[arg-type]


def test_a_run_at_a_longer_life_resumes(
    tmp_path: Path, settings: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """Final review C1, end to end: the second run finds every episode done."""
    path = _with(_bench(tmp_path, ["full", "bare"]), task_token_ttl_s=900)

    def run() -> Path:
        return experiment_module.run_experiment(
            path, out_dir=tmp_path / "out", chat_factory=lambda *a, **k: object(),
            identify=lambda name: ModelIdentity(name, f"d:{name}"),
            inputs_path=tmp_path / "none.json", bench_root=tmp_path / "bench",
            settings=settings, isolate=lambda models: None,
        )

    out = run()
    assert len(out.read_text().splitlines()) == 4
    capsys.readouterr()
    run()
    assert "done=4 todo=0" in capsys.readouterr().out
    assert len(out.read_text().splitlines()) == 4
