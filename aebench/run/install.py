"""Install a template for an episode: map its approval types to the company's.

``install_template`` applies ``tonomyx.governance.approvals.map_approval_types`` with an
``ApprovalChooser`` for the request steps the rules leave (by name, then by the submitted
document's type). The chooser asks one model, the experiment's ``guard_model`` (greedy, no
thinking), to pick one of the company's approval types or none. It is shown only the
request step (its declared names, document types and guidance, and the role and guidance of
the step that decides it) and the company's approval types (their tiers' approvers and
maxima, and maker-checker): never the case's process, inputs or answer side.

Every choice is kept in a cache file (``<results>.install.json``) under
``<set hash>/<case id>/<step id>/<prompt hash>``, with the installer model's name and digest:
every arm and repetition of an experiment, and a resumed run, gets the same mapping, and a
changed policy or prompt is asked again. The file names its installer from the start; a cache
of another installer is refused (``ValueError``). The experiment asks every choice before its
episodes, then seals the chooser (``seal``): an episode only reads the cache.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from tonomyx.governance.approvals import (
    ApprovalRequest,
    Chooser,
    approval_binding,
    map_approval_types,
)
from tonomyx.governance.pack import ApprovalRule, CompanyPack
from tonomyx.governance.template import ProcessTemplate
from tonomyx.models.chat import ChatModel

SYSTEM = (
    "You install a business process template in a company. The template was written without "
    "knowing the company, so its approval request names an approval type of its own. Pick the "
    "one company approval type that is the same approval: the same kind of decision on the "
    "same kind of document, by a comparable approver. If none of them is, answer null. Answer "
    'with JSON only: {"approval_type": <one of the listed company names, exactly> | null}.'
)


def _rule(rule: ApprovalRule) -> dict[str, Any]:
    return {
        "approval_type": rule.approval_type,
        "maker_checker": rule.maker_checker,
        "tiers": [{"max": None if t.max is None else str(t.max), "approver": t.approver}
                  for t in rule.tiers],
    }


def prompt(request: ApprovalRequest, company: tuple[ApprovalRule, ...]) -> list[dict[str, Any]]:
    user = {
        "request": {
            "declared_approval_types": list(request.declared),
            "submitted_document_types": list(request.doc_types),
            "guidance": request.guidance,
            "decided_by_template_role": request.decider,
            "decision_guidance": request.decider_guidance,
        },
        "company_approval_types": [_rule(r) for r in company],
    }
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False, indent=1)}]


def _choice(text: str) -> str | None:
    """The ``approval_type`` of the first JSON object in ``text``; anything else is None."""
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", text):
        try:
            value, _ = decoder.raw_decode(text, match.start())
        except ValueError:
            continue
        if isinstance(value, dict) and "approval_type" in value:
            chosen = value["approval_type"]
            return chosen if isinstance(chosen, str) else None
    return None


class ApprovalChooser:
    """A model that picks company approval types, with its choices cached (module docstring)."""

    def __init__(self, model: ChatModel, identity: str, cache_path: Path) -> None:
        self.model = model
        self.identity = identity
        self.cache_path = cache_path
        self.choices: dict[str, str | None] = {}
        self.sealed = False
        if cache_path.is_file():
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            if data.get("installer") != identity:
                raise ValueError(
                    f"{cache_path} holds the choices of installer {data.get('installer')!r},"
                    f" not {identity!r}"
                )
            self.choices = dict(data.get("choices", {}))
        else:
            self._save()

    def seal(self) -> None:
        """From now on answer from the cache only; a choice not in it is a ``RuntimeError``."""
        self.sealed = True

    def _save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"installer": self.identity, "choices": self.choices},
                                  ensure_ascii=False, indent=1, sort_keys=True),
                       encoding="utf-8")
        tmp.replace(self.cache_path)

    def for_case(self, set_hash: str, case_id: str) -> Chooser:
        def choose(request: ApprovalRequest, company: tuple[ApprovalRule, ...]) -> str | None:
            messages = prompt(request, company)
            digest = hashlib.sha256(
                json.dumps(messages, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()[:16]
            key = f"{set_hash}/{case_id}/{request.step_id}/{digest}"
            if key not in self.choices:
                if self.sealed:
                    raise RuntimeError(f"the installer is sealed and has no choice for {key}")
                reply = self.model.chat(messages, [])
                self.choices[key] = _choice(str(reply.message.get("content") or ""))
                self._save()
            return self.choices[key]

        return choose


def install_template(
    template: ProcessTemplate,
    pack: CompanyPack,
    chooser: ApprovalChooser | None,
    set_hash: str,
    case_id: str,
) -> tuple[ProcessTemplate, dict[str, dict[str, Any]]]:
    """The installed template and its ``approval_binding`` (rules only without a chooser)."""
    choose = chooser.for_case(set_hash, case_id) if chooser is not None else None
    installed, mappings = map_approval_types(template, pack, choose)
    return installed, approval_binding(mappings)
