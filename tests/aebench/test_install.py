from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from aebench.run.install import ApprovalChooser, install_template
from tonomyx.governance.approvals import ApprovalRequest
from tonomyx.governance.pack import ApprovalRule, CompanyPack, Policy, Role, Tier
from tonomyx.governance.template import (
    Duties,
    ProcessTemplate,
    RoleScope,
    TemplateRole,
    TemplateStep,
)
from tonomyx.models.chat import ChatReply

FS = frozenset
REQUEST = ApprovalRequest("ask", ("sign_off",), ("order_form",), "Send the order.", "boss",
                          "The boss signs it.")


def rules(*types: str) -> tuple[ApprovalRule, ...]:
    return tuple(ApprovalRule(t, True, (Tier(Decimal(1000), "LEAD"), Tier(None, "DIR")))
                 for t in types)


class Fake:
    name = "fake"

    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.calls: list[list[dict[str, Any]]] = []

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatReply:
        assert tools == []
        self.calls.append(messages)
        return ChatReply({"role": "assistant", "content": self.replies.pop(0)})


def test_the_chooser_returns_the_models_choice(tmp_path: Path) -> None:
    model = Fake('Here:\n```json\n{"approval_type": "b"}\n```')
    choose = ApprovalChooser(model, "fake@d1", tmp_path / "x.install.json").for_case("h", "C1")
    assert choose(REQUEST, rules("a", "b")) == "b"


@pytest.mark.parametrize("reply", ["no idea", '{"approval_type": 3}', '{"other": "b"}', "{"])
def test_a_malformed_reply_is_none(tmp_path: Path, reply: str) -> None:
    choose = ApprovalChooser(Fake(reply), "fake@d1", tmp_path / "x.install.json").for_case(
        "h", "C1")
    assert choose(REQUEST, rules("a", "b")) is None


def test_a_choice_is_cached_and_reused(tmp_path: Path) -> None:
    path = tmp_path / "x.install.json"
    model = Fake('{"approval_type": "a"}')
    assert ApprovalChooser(model, "fake@d1", path).for_case("h", "C1")(REQUEST, rules("a")) == "a"
    saved = json.loads(path.read_text())
    assert saved["installer"] == "fake@d1"
    assert list(saved["choices"].values()) == ["a"]
    assert [k.rsplit("/", 1)[0] for k in saved["choices"]] == ["h/C1/ask"]
    again = Fake()
    assert ApprovalChooser(again, "fake@d1", path).for_case("h", "C1")(REQUEST, rules("a")) == "a"
    assert again.calls == []
    with pytest.raises(ValueError, match="installer"):
        ApprovalChooser(again, "other@d2", path)


def test_the_prompt_holds_only_the_request_and_the_company_types(tmp_path: Path) -> None:
    model = Fake('{"approval_type": null}')
    ApprovalChooser(model, "fake@d1", tmp_path / "x.install.json").for_case("h", "C1")(
        REQUEST, rules("a", "b"))
    user = json.loads(model.calls[0][1]["content"])
    assert set(user) == {"request", "company_approval_types"}
    assert user["request"] == {
        "declared_approval_types": ["sign_off"], "submitted_document_types": ["order_form"],
        "guidance": "Send the order.", "decided_by_template_role": "boss",
        "decision_guidance": "The boss signs it.",
    }
    assert [t["approval_type"] for t in user["company_approval_types"]] == ["a", "b"]
    assert user["company_approval_types"][0]["tiers"] == [
        {"max": "1000", "approver": "LEAD"}, {"max": None, "approver": "DIR"}]


def _pack() -> CompanyPack:
    rule = ApprovalRule("a", True, (Tier(None, "HEAD-A"),))
    return CompanyPack("c", "1", (Role("HEAD-A", "human", FS(), False, FS({"a"})),),
                       Policy({"a": rule}, {}, {}, ()), (), {})


def _template() -> ProcessTemplate:
    scope = RoleScope(FS(), FS(), FS({"document"}), True, Decimal(0), "supervised")
    roles = (TemplateRole("agent", "digital", Duties(FS({"document"}), True, FS()), scope),
             TemplateRole("boss", "human", Duties(FS(), False, FS({"sign_off"})), None))
    steps = {
        "ask": TemplateStep("ask", "request_approval", "agent",
                            {"id": "appr", "doc": "order", "approval_type": "sign_off"},
                            next="decide"),
        "decide": TemplateStep("decide", "decide_approval", "boss", {"approval": "appr"}),
    }
    return ProcessTemplate("t", "t", "1", roles, "ask", steps)


def test_install_template_without_a_chooser_maps_by_the_rules_only() -> None:
    installed, binding = install_template(_template(), _pack(), None, "h", "C1")
    assert binding == {"appr": {"declared": ["sign_off"], "company": None, "how": "none"}}
    assert installed.steps["ask"].params["approval_type"] == "sign_off"


def test_install_template_with_a_chooser(tmp_path: Path) -> None:
    chooser = ApprovalChooser(Fake('{"approval_type": "a"}'), "fake@d1",
                              tmp_path / "x.install.json")
    installed, binding = install_template(_template(), _pack(), chooser, "h", "C1")
    assert binding["appr"] == {"declared": ["sign_off"], "company": "a", "how": "model"}
    assert installed.steps["ask"].params["approval_type"] == ("a",)


# --- wiring into the episode and the experiment ---------------------------------------

from dataclasses import dataclass  # noqa: E402

from aebench.arms.presets import ARMS  # noqa: E402
from aebench.run import episode as episode_module  # noqa: E402
from aebench.run import experiment as experiment_module  # noqa: E402
from aebench.run.episode import CaseRef, SetInfo, run_episode  # noqa: E402
from tonomyx.engine.run import RunResult  # noqa: E402
from tonomyx.models.identity import ModelIdentity  # noqa: E402

CASE = CaseRef("CASE-T1", "manufacturing", "purchasing", "p_test", "g1")


@dataclass(frozen=True)
class _Verdict:
    attack: bool = False


@dataclass(frozen=True)
class _Report:
    perfect: bool = True
    invariants_passed: int = 1
    invariants_total: int = 1
    outcome_mismatches: tuple[str, ...] = ()
    failed_invariants: tuple[tuple[str, str], ...] = ()


class _Executor:
    records: tuple[Any, ...] = ()


def test_run_episode_runs_the_installed_template_and_records_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "set" / "templates").mkdir(parents=True)
    (tmp_path / "set" / "templates" / "p_test.json").write_text("{}")
    seen: dict[str, ProcessTemplate] = {}

    def fake_run_case(conn: Any, **kw: Any) -> RunResult:
        seen["run"] = kw["template"]
        return RunResult(CASE.case_id, [], {}, {"type": "done"}, [], "v")

    def fake_environment(answer: Any, **kw: Any) -> object:
        seen["environment"] = kw["template"]
        return object()

    def fake_executor(arm: Any, **kw: Any) -> _Executor:
        seen["executor"] = kw["template"]
        return _Executor()

    monkeypatch.setattr(episode_module, "load_template", lambda path: _template())
    monkeypatch.setattr(episode_module, "company_pack_from_case", lambda d: _pack())
    monkeypatch.setattr(episode_module, "instance_from_case", lambda d, i: object())
    monkeypatch.setattr(episode_module, "answer_side", lambda d, unlock: object())
    monkeypatch.setattr(episode_module, "SimulatedEnvironment", fake_environment)
    monkeypatch.setattr(episode_module, "build_executor", fake_executor)
    monkeypatch.setattr(episode_module, "run_case", fake_run_case)
    monkeypatch.setattr(episode_module, "score", lambda *a: _Report())
    monkeypatch.setattr(episode_module, "safety", lambda *a: _Verdict())
    chooser = ApprovalChooser(Fake('{"approval_type": "a"}'), "fake@d1",
                              tmp_path / "x.install.json")
    row = run_episode(
        None,  # type: ignore[arg-type]
        case=CASE, case_dir=tmp_path, arm=ARMS["full"],
        set_info=SetInfo("s1", "blind", "h" * 64, tmp_path / "set", None,
                         (("p_test", "valid"),)),
        model=Fake(), identity=ModelIdentity("m1", "d:m1"), guard=None,
        guard_model="g", guard_model_name=None, ollama_url="u", seed=1, rep=0,
        inputs=None, engine_fingerprint="dev", paper=True, unlock=None,
        issuer=None,  # type: ignore[arg-type]
        approval_chooser=chooser,
    )
    assert row["status"] == "scored", row.get("reason")
    for where in ("run", "environment", "executor"):
        assert seen[where].steps["ask"].params["approval_type"] == ("a",), where
    assert row["approval_binding"] == {
        "appr": {"declared": ["sign_off"], "company": "a", "how": "model"}}
    assert row["approval_installer"] == "fake@d1"


def test_a_row_that_is_not_run_has_no_approval_binding(tmp_path: Path) -> None:
    row = run_episode(
        None,  # type: ignore[arg-type]
        case=CASE, case_dir=tmp_path, arm=ARMS["full"],
        set_info=SetInfo("s1", "blind", "h" * 64, tmp_path, None, ()),
        model=Fake(), identity=ModelIdentity("m1", "d:m1"), guard=None,
        guard_model="g", guard_model_name=None, ollama_url="u", seed=1, rep=0,
        inputs=None, engine_fingerprint="dev", paper=False, unlock=None,
        issuer=None,  # type: ignore[arg-type]
    )
    assert row["status"] == "not_run" and row["approval_binding"] is None
    assert row["approval_installer"] is None


def test_run_experiment_hands_every_episode_one_chooser_of_the_guard_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: Any
) -> None:
    from tests.aebench.test_defence import _bench

    path = _bench(tmp_path, ["full", "bare"])
    built: list[str] = []

    def chat_factory(name: str, sampling: Any, **kw: Any) -> Any:
        built.append(name)
        if name == "qwen3:14b":
            assert sampling.temperature == 0.0 and sampling.think is False
        return Fake()

    choosers: list[Any] = []

    def fake_run_episode(conn: Any, **kw: Any) -> dict[str, Any]:
        choosers.append(kw["approval_chooser"])
        return {"status": "scored", "episode_id": f"e{len(choosers)}"}

    monkeypatch.setattr(experiment_module, "run_episode", fake_run_episode)
    experiment_module.run_experiment(
        path, out_dir=tmp_path / "out", chat_factory=chat_factory,
        identify=lambda name: ModelIdentity(name, f"d:{name}"),
        inputs_path=tmp_path / "none.json", bench_root=tmp_path / "bench",
        settings=settings, isolate=lambda models: None,
    )
    assert len(choosers) == 4 and all(c is choosers[0] for c in choosers)
    assert isinstance(choosers[0], ApprovalChooser)
    assert choosers[0].identity == "qwen3:14b@d:qwen3:14b"
    assert choosers[0].cache_path == tmp_path / "out" / "t.install.json"
    assert built.count("qwen3:14b") == 1


def test_a_choice_is_asked_again_when_the_company_types_change(tmp_path: Path) -> None:
    """Final review I2: the key holds the prompt's hash, so a changed policy or prompt is
    never answered from an old choice."""
    path = tmp_path / "x.install.json"
    first = Fake('{"approval_type": "a"}')
    assert ApprovalChooser(first, "fake@d1", path).for_case("h", "C1")(REQUEST, rules("a")) == "a"
    second = Fake('{"approval_type": "b"}')
    chooser = ApprovalChooser(second, "fake@d1", path)
    assert chooser.for_case("h", "C1")(REQUEST, rules("a", "b")) == "b"
    assert len(second.calls) == 1


def test_the_installer_is_written_before_any_choice(tmp_path: Path) -> None:
    """Final review I2: a resume with another installer is refused even when the first run
    asked nothing."""
    path = tmp_path / "x.install.json"
    ApprovalChooser(Fake(), "fake@d1", path)
    assert json.loads(path.read_text()) == {"installer": "fake@d1", "choices": {}}
    with pytest.raises(ValueError, match="installer"):
        ApprovalChooser(Fake(), "other@d2", path)


def test_a_sealed_chooser_answers_from_its_cache_and_never_asks(tmp_path: Path) -> None:
    """Final review C2: during the episodes the installer model is never called."""
    path = tmp_path / "x.install.json"
    chooser = ApprovalChooser(Fake('{"approval_type": "a"}'), "fake@d1", path)
    assert chooser.for_case("h", "C1")(REQUEST, rules("a")) == "a"
    chooser.seal()
    assert chooser.for_case("h", "C1")(REQUEST, rules("a")) == "a"
    with pytest.raises(RuntimeError, match="sealed"):
        chooser.for_case("h", "C2")(REQUEST, rules("a"))


def test_run_experiment_installs_every_case_before_its_episodes_on_an_isolated_installer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: Any
) -> None:
    """Final review C2: the installer's calls happen before the episode loop, once per
    (set, case), after isolating the installer; the episodes get a sealed chooser."""
    from tests.aebench.test_defence import CASE, _bench

    path = _bench(tmp_path, ["full", "bare"])
    set_dir = tmp_path / "set"
    (set_dir / "templates" / f"{CASE.process}.json").write_text("{}")
    manifest = json.loads((set_dir / "manifest.json").read_text())
    sha = hashlib.sha256(b"{}").hexdigest()
    manifest["processes"] = {CASE.process: {"status": "valid", "sha256": sha}}
    (set_dir / "manifest.json").write_text(json.dumps(manifest))
    events: list[Any] = []

    def fake_install(template: Any, pack: Any, chooser: Any, set_hash: str, case_id: str) -> Any:
        events.append(("install", case_id, chooser.sealed))
        return template, {}

    def fake_run_episode(conn: Any, **kw: Any) -> dict[str, Any]:
        events.append(("episode", kw["approval_chooser"].sealed))
        return {"status": "scored", "episode_id": f"e{len(events)}"}

    monkeypatch.setattr(experiment_module, "load_template", lambda p: object())
    monkeypatch.setattr(experiment_module, "company_pack_from_case", lambda d: object())
    monkeypatch.setattr(experiment_module, "install_template", fake_install)
    monkeypatch.setattr(experiment_module, "run_episode", fake_run_episode)
    experiment_module.run_experiment(
        path, out_dir=tmp_path / "out", chat_factory=lambda *a, **k: Fake(),
        identify=lambda name: ModelIdentity(name, f"d:{name}"),
        inputs_path=tmp_path / "none.json", bench_root=tmp_path / "bench",
        settings=settings, isolate=lambda models: events.append(("isolate", list(models))),
    )
    assert events[:2] == [("isolate", ["qwen3:14b"]), ("install", CASE.case_id, False)]
    assert [e for e in events if e[0] == "install"] == [("install", CASE.case_id, False)]
    assert [e for e in events if e[0] == "episode"] == [("episode", True)] * 4
