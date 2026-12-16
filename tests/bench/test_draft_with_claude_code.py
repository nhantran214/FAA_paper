"""The Claude Code drafter: ``claude -p`` stands in for a hosted model in the drafting
pipeline (validation, repair rounds and manifest unchanged), seeing only the prompt."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from draft_with_claude_code import ClaudeCodeJson, object_of  # noqa: E402

from tonomyx.models.errors import ModelError  # noqa: E402


@pytest.mark.parametrize(
    "text",
    ['{"id": "p"}', '```json\n{"id": "p"}\n```', 'Here it is:\n```\n{"id": "p"}\n```\n'],
)
def test_the_reply_object_is_read_with_or_without_a_fence(text: str) -> None:
    assert object_of(text) == {"id": "p"}


@pytest.mark.parametrize("text", ["", "no json here", "[1, 2]"])
def test_a_reply_without_one_object_is_a_model_error(text: str) -> None:
    with pytest.raises(ModelError):
        object_of(text)


def test_the_call_gives_no_tools_no_settings_and_runs_outside_the_repository(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen["cmd"], seen["kwargs"] = cmd, kwargs
        out = {"result": '{"id": "p"}', "is_error": False, "total_cost_usd": 0.5,
               "usage": {"input_tokens": 10, "cache_creation_input_tokens": 90,
                         "cache_read_input_tokens": 0, "output_tokens": 40}}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    model = ClaudeCodeJson("claude-opus-5-5")
    reply = model.complete_json("SYSTEM", "USER", seed=1)
    cmd = seen["cmd"]
    assert reply.data == {"id": "p"}
    assert reply.prompt_tokens == 100 and reply.completion_tokens == 40
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--setting-sources") + 1] == ""
    assert "--strict-mcp-config" in cmd and "--no-session-persistence" in cmd
    assert cmd[cmd.index("--model") + 1] == "claude-opus-5-5"
    assert seen["kwargs"]["input"] == "USER"
    repo = Path(__file__).resolve().parents[2]
    assert repo not in Path(seen["kwargs"]["cwd"]).resolve().parents
    assert model.name == "claude-code:claude-opus-5-5"
    assert model.cost_usd == 0.5 and model.calls == 1
