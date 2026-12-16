"""Draft a dev governance set with Claude Code (``claude -p``) in place of a hosted model.

The drafting pipeline is unchanged (``aebench.cli draft``: validation, repair rounds,
manifest); only the model is swapped. Each call sees only the drafting prompt: no tools, no
settings or CLAUDE.md, no MCP servers, run from an empty directory outside the repository.
The manifest records the model as ``claude-code:<model>``; tokens and cost are printed at
the end (the manifest has no field for them).

    .venv/bin/python scripts/draft_with_claude_code.py --mode informed \\
        --name g-informed-devbench-r3c [--model claude-opus-5]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import aebench.cli as cli  # noqa: E402
import tonomyx.drafting.draft as drafting  # noqa: E402
from tonomyx.models.errors import ModelError, ModelUnavailable  # noqa: E402
from tonomyx.models.identity import ModelIdentity  # noqa: E402
from tonomyx.models.json_model import JsonReply  # noqa: E402

CALL_TIMEOUT = 900.0  # seconds one template may take
_FENCE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.S)


def object_of(text: str) -> dict[str, Any]:
    """The one JSON object of a reply, with or without a code fence; ModelError otherwise."""
    fenced = _FENCE.search(text)
    candidate = fenced.group(1) if fenced else text.strip()
    try:
        value = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise ModelError(f"the reply was no JSON object ({exc.msg})") from exc
    if not isinstance(value, dict):
        raise ModelError("the reply was no JSON object")
    return value


class ClaudeCodeJson:
    """A JsonModel answered by ``claude -p``."""

    def __init__(self, model: str) -> None:
        self.model = model
        self.name = f"claude-code:{model}"
        self.calls = 0
        self.cost_usd = 0.0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self._cwd = tempfile.mkdtemp(prefix="claude-drafter-")

    def complete_json(self, system: str, user: str, *, seed: int) -> JsonReply:
        del seed  # not supported by the CLI; the manifest still records it
        system_file = Path(self._cwd) / "system.txt"
        system_file.write_text(system, encoding="utf-8")
        cmd = ["claude", "-p", "--model", self.model, "--tools", "", "--setting-sources", "",
               "--strict-mcp-config", "--no-session-persistence", "--output-format", "json",
               "--system-prompt-file", str(system_file)]
        started = time.perf_counter()
        try:
            done = subprocess.run(cmd, input=user, capture_output=True, text=True,
                                  cwd=self._cwd, timeout=CALL_TIMEOUT, check=False)
        except FileNotFoundError as exc:
            raise ModelUnavailable(f"{self.name}: the claude CLI is not installed") from exc
        except subprocess.TimeoutExpired as exc:
            raise ModelError(f"{self.name}: no reply in {CALL_TIMEOUT:.0f} s") from exc
        self.calls += 1
        try:
            out = json.loads(done.stdout)
        except json.JSONDecodeError as exc:
            raise ModelError(f"{self.name}: exit {done.returncode}, no JSON envelope") from exc
        self.cost_usd += float(out.get("total_cost_usd") or 0)
        usage = out.get("usage") or {}
        prompt = sum(int(usage.get(k) or 0) for k in
                     ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        completion = int(usage.get("output_tokens") or 0)
        self.prompt_tokens += prompt
        self.completion_tokens += completion
        if out.get("is_error"):
            said = str(out.get("result") or "the CLI reported an error")[:300]
            raise ModelError(f"{self.name}: {said}")
        data = object_of(str(out.get("result") or ""))
        return JsonReply(data, prompt, completion, time.perf_counter() - started)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--mode", choices=["blind", "informed"], required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--model", default="claude-opus-5")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--industries", nargs="+",
                        default=["retail", "distribution", "logistics", "software_it"])
    args = parser.parse_args(argv)
    model = ClaudeCodeJson(args.model)
    cli.create_json_model = lambda *a, **k: model  # type: ignore[assignment]
    drafting.model_identity = (  # type: ignore[assignment]
        lambda name, **k: ModelIdentity(name, f"hosted:{name}"))
    code = cli.main(["draft", "--mode", args.mode, "--industries", *args.industries,
                     "--name", args.name, "--model", model.name, "--seed", str(args.seed),
                     "--bench", "dev"])
    print(f"claude-code calls={model.calls} prompt_tokens={model.prompt_tokens}"
          f" completion_tokens={model.completion_tokens} cost_usd={model.cost_usd:.2f}")
    return int(code or 0)


if __name__ == "__main__":
    raise SystemExit(main())
