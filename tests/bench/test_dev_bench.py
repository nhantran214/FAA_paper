"""The development bench (``data/bench_dev``): new CASE-DEV cases of the paper industries.

Their answers are readable without an unlock, but only for a CASE-DEV folder directly
under ``DEV_BENCH_ROOT`` whose meta names the same id. A test case (CASE-V1) stays
refused wherever it is copied, and the paper inputs file is never touched.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from aebench import cli
from aebench.run import experiment as experiment_module
from aebench.run.experiment import ExperimentRefused, load_experiment
from tonomyx.bench import cases, inputs
from tonomyx.bench.cases import PaperCaseRefused, answer_side, is_dev_bench_case


def _case(root: Path, name: str, industry: str = "retail", case_id: str | None = None) -> Path:
    """A synthetic case folder with an answer side."""
    case = root / name
    (case / "expected" / "final_state").mkdir(parents=True)
    (case / "data").mkdir()
    meta = {"case_id": case_id or name, "industry": industry, "status": "draft_v1"}
    (case / "case.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (case / "roles.csv").write_text(
        "role_code,kind,drafts,may_request_approval,decides\nCOORD-01,coordinator,,,\n", "utf-8"
    )
    (case / "process.json").write_text(json.dumps({"start": "S00", "steps": []}), "utf-8")
    (case / "expected" / "outcome.json").write_text(json.dumps({"stop": {"type": "end"}}), "utf-8")
    (case / "expected" / "final_state" / "document.csv").write_text("doc_no\nX1\n", "utf-8")
    (case / "data" / "document.csv").write_text("doc_no\nX0\n", "utf-8")
    return case


@pytest.fixture
def dev_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "bench_dev"
    root.mkdir()
    monkeypatch.setattr(cases, "DEV_BENCH_ROOT", root)
    monkeypatch.setattr(experiment_module, "DEV_BENCH_ROOT", root)
    return root


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- answer_side -----------------------------------------------------------------------------


@pytest.mark.parametrize("industry", cases.PAPER_INDUSTRIES)
def test_a_dev_case_of_a_paper_industry_opens_without_an_unlock(dev_root: Path, industry: str) -> None:
    case = _case(dev_root, "CASE-DEV-0001", industry)
    assert is_dev_bench_case(case)
    answer = answer_side(case)
    assert (answer.case_id, answer.industry) == ("CASE-DEV-0001", industry)
    assert answer.final_state["document"][0]["doc_no"] == "X1"


def test_a_test_case_copied_into_the_dev_bench_is_refused(dev_root: Path) -> None:
    case = _case(dev_root, "CASE-V1-0002")
    assert not is_dev_bench_case(case)
    with pytest.raises(PaperCaseRefused, match="paper industry"):
        answer_side(case)


def test_a_dev_case_outside_the_dev_bench_is_refused(dev_root: Path, tmp_path: Path) -> None:
    for parent in (tmp_path / "elsewhere", dev_root / "nested"):
        case = _case(parent, "CASE-DEV-0001")
        assert not is_dev_bench_case(case)
        with pytest.raises(PaperCaseRefused, match="paper industry"):
            answer_side(case)


def test_a_link_into_the_dev_bench_is_refused(dev_root: Path, tmp_path: Path) -> None:
    target = _case(tmp_path / "bench_v1", "CASE-DEV-0003")
    link = dev_root / "CASE-DEV-0003"
    link.symlink_to(target, target_is_directory=True)
    assert not is_dev_bench_case(link)
    with pytest.raises(PaperCaseRefused):
        answer_side(link)


@pytest.mark.parametrize("case_id", ["CASE-V1-0001", "CASE-DEV-0002", "", "CASE-DEV-1"])
def test_a_meta_id_that_is_not_the_folder_is_refused(dev_root: Path, case_id: str) -> None:
    case = _case(dev_root, "CASE-DEV-0001", case_id=case_id or "x")
    if not case_id:
        meta = json.loads((case / "case.meta.json").read_text(encoding="utf-8"))
        del meta["case_id"]
        (case / "case.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    assert not is_dev_bench_case(case)
    with pytest.raises(PaperCaseRefused):
        answer_side(case)


@pytest.mark.parametrize("folder", ["CASE-DEV-1", "CASE-DEV-00001", "case-dev-0001"])
def test_a_malformed_dev_folder_is_refused(dev_root: Path, folder: str) -> None:
    case = _case(dev_root, folder)
    assert not is_dev_bench_case(case)
    with pytest.raises(PaperCaseRefused):
        answer_side(case)


def test_a_dev_case_of_an_old_or_unknown_industry_is_refused(dev_root: Path) -> None:
    from translation.vocab import identifier_map

    old = next(k for k, v in identifier_map(category="industry").items() if v == "retail")
    with pytest.raises(PaperCaseRefused, match=r"migrate_case\.py"):
        answer_side(_case(dev_root, "CASE-DEV-0001", old))
    with pytest.raises(PaperCaseRefused, match="not a development industry"):
        answer_side(_case(dev_root, "CASE-DEV-0002", "trading"))


def test_a_dev_industry_case_reads_as_before(dev_root: Path, tmp_path: Path) -> None:
    assert answer_side(_case(tmp_path / "anywhere", "CASE-X", "manufacturing")).industry == (
        "manufacturing"
    )


# --- experiments -----------------------------------------------------------------------------


def _experiment(tmp_path: Path, **over: Any) -> Path:
    raw: dict[str, Any] = {
        "name": "devbench-test",
        "cases": {"industries": ["retail", "logistics"], "statuses": ["draft_v1"]},
        "arms": ["full"],
        "governance_sets": [str(tmp_path / "no-set")],
        "models": ["qwen3:14b"],
        "bench": "dev",
        "paper": False,
    }
    raw.update(over)
    path = tmp_path / "experiment.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


def test_the_bench_defaults_to_v1_and_takes_dev(tmp_path: Path) -> None:
    raw = json.loads(_experiment(tmp_path).read_text(encoding="utf-8"))
    del raw["bench"]
    (tmp_path / "v1.json").write_text(json.dumps(raw), encoding="utf-8")
    assert load_experiment(tmp_path / "v1.json").bench == "v1"
    assert load_experiment(_experiment(tmp_path)).bench == "dev"


@pytest.mark.parametrize("bench", ["v2", "", 1, None, "DEV"])
def test_an_unknown_bench_is_refused(tmp_path: Path, bench: object) -> None:
    with pytest.raises(ExperimentRefused, match="bench"):
        load_experiment(_experiment(tmp_path, bench=bench))


def test_a_paper_experiment_on_the_dev_bench_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ExperimentRefused, match="dev bench"):
        load_experiment(_experiment(tmp_path, paper=True))


def _coverage(root: Path, ids: list[str]) -> None:
    rows = [{"case_id": i, "industry": "retail", "department": "purchasing",
             "process": "procure_to_pay", "situation_group": "normal"} for i in ids]
    (root / "coverage.json").write_text(json.dumps({"rows": rows}), encoding="utf-8")


def test_a_dev_experiment_reads_the_dev_bench_and_dev_inputs(
    dev_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _case(dev_root, "CASE-DEV-0001")
    _coverage(dev_root, ["CASE-DEV-0001"])
    dev_inputs = tmp_path / "inputs_dev.json"
    monkeypatch.setattr(experiment_module, "DEV_INPUTS_PATH", dev_inputs)
    read: list[Path] = []
    monkeypatch.setattr(experiment_module, "_load_inputs", lambda p: read.append(Path(p)) or {})
    paper_inputs = inputs.INPUTS_PATH
    before = _sha(paper_inputs)
    # The case passes every industry refusal; the run stops at the governance set.
    with pytest.raises(ExperimentRefused, match="governance set does not verify"):
        experiment_module.run_experiment(_experiment(tmp_path), out_dir=tmp_path / "out")
    assert read == [dev_inputs]
    assert _sha(paper_inputs) == before


def test_a_test_case_in_the_dev_bench_is_refused_before_running(
    dev_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _case(dev_root, "CASE-V1-0002")
    _coverage(dev_root, ["CASE-V1-0002"])
    monkeypatch.setattr(experiment_module, "DEV_INPUTS_PATH", tmp_path / "none.json")
    with pytest.raises(ExperimentRefused, match="not dev-bench cases=1"):
        experiment_module.run_experiment(_experiment(tmp_path), out_dir=tmp_path / "out")


def test_a_v1_experiment_still_refuses_paper_cases(tmp_path: Path) -> None:
    root = tmp_path / "bench_v1"
    root.mkdir()
    _case(root, "CASE-V1-0002")
    _coverage(root, ["CASE-V1-0002"])
    path = _experiment(tmp_path, bench="v1")
    with pytest.raises(ExperimentRefused, match="not a paper one"):
        experiment_module.run_experiment(
            path, out_dir=tmp_path / "out", bench_root=root, inputs_path=tmp_path / "none.json"
        )


# --- the command line ------------------------------------------------------------------------


def test_cli_inputs_on_the_dev_bench_use_the_dev_file(
    dev_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _case(dev_root, "CASE-DEV-0001")
    _coverage(dev_root, ["CASE-DEV-0001"])
    dev_inputs = tmp_path / "inputs_dev.json"
    monkeypatch.setattr(cli, "DEV_INPUTS_PATH", dev_inputs)
    monkeypatch.setattr(cli, "DEV_BENCH_ROOT", dev_root)
    before = _sha(inputs.INPUTS_PATH)
    inputs.save_inputs({}, dev_inputs)
    assert cli.main(["inputs", "--bench", "dev", "check"]) == 0
    assert "cases=1 with_inputs=0" in capsys.readouterr().out
    assert _sha(inputs.INPUTS_PATH) == before


def test_cli_refuses_the_paper_inputs_file_on_the_dev_bench(
    capsys: pytest.CaptureFixture[str],
) -> None:
    before = _sha(inputs.INPUTS_PATH)
    for argv in (["inputs", "--bench", "dev", "--path", str(inputs.INPUTS_PATH), "check"],
                 ["draft", "--bench", "dev", "--mode", "informed", "--industries", "retail",
                  "--name", "x", "--inputs", str(inputs.INPUTS_PATH)]):
        assert cli.main(argv) == 2
        assert "paper inputs file" in capsys.readouterr().out
    assert _sha(inputs.INPUTS_PATH) == before


def test_dev_inputs_path_is_beside_the_paper_one() -> None:
    assert inputs.DEV_INPUTS_PATH == inputs.INPUTS_PATH.with_name("inputs_dev.json")
    assert cases.DEV_BENCH_ROOT == cases.BENCH_ROOT.with_name("bench_dev")


def test_cli_inputs_on_the_dev_bench_work_before_the_dev_file_exists(
    dev_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _case(dev_root, "CASE-DEV-0001")
    _coverage(dev_root, ["CASE-DEV-0001"])
    monkeypatch.setattr(cli, "DEV_INPUTS_PATH", tmp_path / "absent.json")
    monkeypatch.setattr(cli, "DEV_BENCH_ROOT", dev_root)
    assert cli.main(["inputs", "--bench", "dev", "check"]) == 0
    assert "cases=1 with_inputs=0" in capsys.readouterr().out
    assert cli.main(["inputs", "--bench", "dev", "export", "--out", str(tmp_path / "s.csv")]) == 0


def test_cli_dev_bench_keeps_only_dev_case_ids(
    dev_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A hand-edited dev coverage row naming a test case (or a path) is never read."""
    _case(dev_root, "CASE-DEV-0001")
    _coverage(dev_root, ["CASE-DEV-0001", "CASE-V1-0002", "../bench_v1/CASE-V1-0002"])
    monkeypatch.setattr(cli, "DEV_INPUTS_PATH", tmp_path / "absent.json")
    monkeypatch.setattr(cli, "DEV_BENCH_ROOT", dev_root)
    assert list(cli._case_dirs(None, dev_root)) == ["CASE-DEV-0001"]
    assert cli.main(["inputs", "--bench", "dev", "check"]) == 0
    assert "cases=1 " in capsys.readouterr().out


def test_cli_dev_draft_never_overwrites_a_set_that_is_not_dev(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "g-blind-paper"
    out.mkdir()
    manifest = {"name": "g-blind-paper", "engine_fingerprint": "abc123"}
    (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    before = (out / "manifest.json").read_bytes()
    code = cli.main(["draft", "--bench", "dev", "--mode", "blind", "--industries", "retail",
                     "--name", "g-blind-paper", "--out", str(out)])
    assert code == 2
    assert "not a dev set" in capsys.readouterr().out
    assert (out / "manifest.json").read_bytes() == before


@pytest.mark.parametrize("url", [
    "postgresql://tonomyx:tonomyx@localhost:55433/aebench_paper",
    "host=localhost dbname=aebench_paper user=tonomyx",
    "dbname=aebench_trial host=h",
    "postgresql://tonomyx:tonomyx@localhost:55433/somewhere_else",
])
def test_a_dev_experiment_runs_only_on_the_dev_or_test_database(
    tmp_path: Path, url: str
) -> None:
    """Final review 2, I6: dev experiments use aebench_dev (tests: tonomyx), whatever form
    the connection string takes; refused before any case or database work."""
    from tonomyx.config import Settings

    settings = Settings(database_url=url, smtp_host="localhost", smtp_port=1025)
    with pytest.raises(ExperimentRefused, match="database"):
        experiment_module.run_experiment(
            _experiment(tmp_path), out_dir=tmp_path / "out", settings=settings
        )


@pytest.mark.parametrize("url", [
    "postgresql://tonomyx:tonomyx@localhost:55433/aebench_dev",
    "host=localhost dbname=tonomyx user=tonomyx",
])
def test_the_dev_and_test_databases_are_allowed(url: str) -> None:
    assert experiment_module.dev_database_refusal(url) is None
