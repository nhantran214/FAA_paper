"""Migrate a bench case folder from the Vietnamese platform vocabulary to the English one.

The mapping is ``glossary.csv`` and ``inventory/case_vocabulary.csv`` (``vocab.py``); the
parts of a case that must follow it are listed in ``README.md``, "Translating a case".
Everything else is free text and is never touched, with one exception: the single heading
line of ``story.md`` that splits the story from its events.

    python translation/migrate_case.py <case_dir>... [--dry-run] [--check]

* The files are rewritten in place (git is the backup). ``--dry-run`` writes nothing.
* ``--check`` writes nothing and lists, per file, what is still Vietnamese: names and values
  a migration would change, unknown identifiers and free text, all as counts or names.
* A case whose role codes would merge (two Vietnamese codes with one English code) is
  refused and left as it is.
* A Vietnamese identifier that is in neither the glossary nor the case vocabulary is not
  guessed: its name is reported, the rest of the case is still migrated.

The output has counts, file names and identifier names only. It never prints a cell, a
title, a story line or any other free text, so it is safe to run on cases whose answer
side must stay unread.
"""

from __future__ import annotations

import argparse
import csv
import functools
import io
import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    from translation.vocab import (case_vocab, identifier_map, load_glossary, rename_role_code,
                                   value_map)
except ModuleNotFoundError:  # run as a script: the repository root is not on the path yet
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from translation.vocab import (case_vocab, identifier_map, load_glossary, rename_role_code,
                                   value_map)

STORY_HEADING_VI = "## Diễn biến"
STORY_HEADING_EN = "## Events"
# English columns that hold a role code of the case.
ROLE_COLUMNS = frozenset({"role_code", "approver", "requested_by", "created_by", "actor"})
# The platform's event table is not a data file but its columns follow the glossary too.
EVENT_TABLE_VI = "su_kien"
VIETNAMESE_LETTERS = re.compile(
    "[àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ]",
    re.IGNORECASE,
)
# Common Vietnamese syllables that are not English words, for names the glossary does not list
# (``kho``, ``lo_sx``, ``ma_bg``). Words that are English too (``so``, ``ten``) are left out.
SEED_SYLLABLES = frozenset(
    "kho lo sx phieu ma gia ngay nhom thang quy diem muc tien luong nguoi nha cong viec khu"
    " vuc thai dich khoan tuan loi hu hong nhap xuat chuyen khach dong hop".split()
)
POLICY_KEYS = frozenset({"approval_type", "maker_checker", "tiers", "max", "approver"})
SNAKE_VALUE = re.compile(r"^[a-z][a-z0-9_]*$")


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _safe(name: str) -> str:
    """A name as printed: identifiers as they are, anything else (free text) masked."""
    return name if re.fullmatch(r"[A-Za-z0-9_.\-]+", name) else "(not an identifier)"


def _safe_path(name: str) -> str:
    """A file name relative to the case as printed: ``/`` is allowed, anything else odd masked."""
    return name if re.fullmatch(r"[A-Za-z0-9_.\-/]+", name) else "(not a file name)"


@dataclass
class MigrationReport:
    """What a migration did (or, with ``dry_run``, would do), as counts and names only."""

    case: str
    dry_run: bool = False
    files: dict[str, int] = field(default_factory=dict)  # file -> names and values changed
    renamed: dict[str, str] = field(default_factory=dict)  # old path -> new path
    unknown: dict[str, int] = field(default_factory=dict)  # identifier -> number of files
    free_text: dict[str, int] = field(default_factory=dict)  # file -> items still Vietnamese
    # Names in a name position that are not in the English set and not recognisably Vietnamese
    # (name -> number of files): to be checked by hand; they never fail ``--check``.
    unverified: dict[str, int] = field(default_factory=dict)
    refused: str | None = None

    @property
    def changes(self) -> int:
        return sum(self.files.values())

    @property
    def clean(self) -> bool:
        """Nothing left to migrate and nothing unknown (free text does not count)."""
        return self.refused is None and not self.files and not self.unknown


def _known_step_params() -> frozenset[str]:
    """Every param name of ``step_types.json`` (a shared file, not a case)."""
    path = Path(__file__).resolve().parents[1] / "data" / "bench_v1" / "step_types.json"
    try:
        types = json.loads(path.read_text(encoding="utf-8"))["types"]
    except (OSError, ValueError, KeyError):
        return frozenset()
    return frozenset(p for t in types.values() for k in ("required", "optional") for p in t[k])


@functools.cache
def _vocabulary() -> _Vocab:
    return _Vocab()


class _Vocab:
    """The agreed mapping in the shapes the migration needs."""

    def __init__(self) -> None:
        glossary = load_glossary()
        vocab = case_vocab()
        self.tables: dict[str, str] = {
            **identifier_map(category="table"),
            **vocab.get("data_file", {}),
        }
        self.tables_inv = {en: vi for vi, en in self.tables.items()}
        self.columns: dict[str, dict[str, str]] = {}
        for r in glossary:
            if r.category == "column":
                self.columns.setdefault(r.context, {})[r.vi] = r.en
        for key, en in vocab.get("data_column", {}).items():
            table, column = key.split(".", 1)
            self.columns.setdefault(table, {})[column] = en.split(".", 1)[1]
        self.columns_inv = {t: {en: vi for vi, en in cols.items()}
                            for t, cols in self.columns.items()}
        self.approval_types: dict[str, str] = dict(vocab.get("approval_type", {}))
        self.role_codes: dict[str, str] = dict(vocab.get("approver_role_code", {}))
        self.actor_kinds: dict[str, str] = {**identifier_map(category="actor_kind"),
                                            **vocab.get("role_kind", {})}
        self.caps: dict[str, str] = dict(vocab.get("cap", {}))
        self.tolerances: dict[str, str] = {**identifier_map(category="tolerance"),
                                           **vocab.get("tolerance", {})}
        self.step_params = identifier_map(category="step_param")
        self.tool_args = identifier_map(category="tool_arg")
        self.policy_keys = identifier_map(category="policy_key")
        self.roles_columns = identifier_map(category="roles_column")
        self.industries = identifier_map(category="industry")
        self.departments = identifier_map(category="department")
        self.situation_tags = identifier_map(category="situation_tag")
        self.drafts: dict[str, str] = {**self.tables, **vocab.get("drafts_table", {})}
        self.doc_types = value_map("chung_tu.loai_ct")
        self._values: dict[str, dict[str, str]] = {}
        # What counts as already English: every English name of the glossary and the case
        # vocabulary, and every name of the core schema.
        english = {r.en for r in glossary} | {en for names in vocab.values() for en in names.values()}
        self.english = english
        self.english_approval_types = (set(self.approval_types.values())
                                       | set(self.doc_types.values()))
        # Words of the Vietnamese names, minus the ones English names use too: a name made of
        # them is Vietnamese (``bang_gia_ncc``); a name with none of them is left alone.
        english_tokens = {t for en in english for t in en.lower().split("_")}
        vietnamese = {r.vi for r in glossary if r.category not in {"vocab_value", "constant"}}
        vietnamese |= {n for names in vocab.values() for n in names}
        self.tokens = {t for name in vietnamese for t in re.split(r"[_\-]", name.lower())
                       if len(t) > 1} - english_tokens
        self.tokens |= SEED_SYLLABLES
        self.step_params_known = _known_step_params()

    def values(self, column: str) -> dict[str, str]:
        if column not in self._values:
            self._values[column] = {_nfc(k): v for k, v in value_map(column).items()}
        return self._values[column]

    def looks_vietnamese(self, name: str) -> bool:
        if VIETNAMESE_LETTERS.search(name):
            return True
        return any(t in self.tokens for t in re.split(r"[_\-]", name.lower()))

    def table(self, name: str) -> tuple[str, str] | None:
        """(Vietnamese, English) names of a core table given either, else None."""
        if name in self.tables:
            return name, self.tables[name]
        if name in self.tables_inv:
            return self.tables_inv[name], name
        return None

    def column(self, table_vi: str, name: str) -> tuple[str, str] | None:
        cols = self.columns.get(table_vi, {})
        if name in cols:
            return name, cols[name]
        inverse = self.columns_inv.get(table_vi, {})
        if name in inverse:
            return inverse[name], name
        return None


class _Migration:
    """One case: the new content of every file that changes, and the report."""

    def __init__(self, path: Path, vocab: _Vocab) -> None:
        self.path = path
        self.v = vocab
        self.report = MigrationReport(case=path.name)
        self.texts: dict[str, str] = {}  # new relative path -> new text
        self.removed: list[str] = []  # old relative paths that moved
        self._unknown: dict[str, set[str]] = {}
        self._unverified: dict[str, set[str]] = {}
        self._case_roles: set[str] = set()
        self._codes: dict[str, str] = {}  # role code seen -> English code it becomes
        self._file = ""

    # -- bookkeeping -----------------------------------------------------------------------

    def changed(self, n: int = 1) -> None:
        if n <= 0:
            return
        self.report.files[self._file] = self.report.files.get(self._file, 0) + n

    def unknown(self, name: str) -> None:
        self._unknown.setdefault(_safe(name), set()).add(self._file)

    def unknown_name(self, name: str, english: set[str] | frozenset[str] | None = None) -> None:
        """Report ``name`` when it is Vietnamese in looks and not an English name we know."""
        known = self.v.english if english is None else english
        if not name or name in known:
            return
        if self.v.looks_vietnamese(name):
            self.unknown(name)
        else:
            self.unverified(name)

    def unverified(self, name: str) -> None:
        self._unverified.setdefault(_safe(name), set()).add(self._file)

    def unknown_value(self, value: str, english: set[str]) -> None:
        if SNAKE_VALUE.match(value) and value not in english and self.v.looks_vietnamese(value):
            self.unknown(value)

    # -- names -----------------------------------------------------------------------------

    def role_code(self, code: Any, *, quiet: bool = False) -> Any:
        """A role code in English: as the vocabulary lists it, else part by part. ``quiet``
        (a plain param value) renames only codes of this case's roles and reports nothing."""
        if not isinstance(code, str) or not code:
            return code
        text = _nfc(code)
        new = self.v.role_codes.get(text)
        if new is None and (not quiet or text in self._case_roles):
            new = rename_role_code(text)
            if new is None and not quiet:
                parts = [p for p in text.lower().split("-") if not p.isdigit()]
                if VIETNAMESE_LETTERS.search(text) or any(p in self.v.tokens for p in parts):
                    self.unknown(code)
                elif code not in self.v.english:
                    self.unverified(code)
        # A plain string param is a role code only when it is renamed or is a code of this
        # case's roles.csv; recording every string would invent merges (``HEAD-IT`` as text).
        if not quiet or (new is not None and new != code) or text in self._case_roles:
            self._codes[code] = new or code
        if new is not None and new != code:
            self.changed()
            return new
        return code

    def approval_type(self, value: Any, *, doc: bool = False) -> Any:
        """An approval type, or with ``doc`` a document type, in English."""
        if not isinstance(value, str) or not value:
            return value
        first, second = (self.v.doc_types, self.v.approval_types) if doc else \
            (self.v.approval_types, self.v.doc_types)
        new = first.get(_nfc(value))
        if new is None:
            new = second.get(_nfc(value))
        if new is None:
            self.unknown_value(value, self.v.english_approval_types)
            return value
        if new != value:
            self.changed()
        return new

    def table_name(self, name: Any) -> Any:
        if not isinstance(name, str):
            return name
        found = self.v.table(name)
        if found is None:
            self.unknown_name(name)
            return name
        if found[1] != name:
            self.changed()
        return found[1]

    def column_name(self, table_vi: str | None, name: str) -> str:
        if table_vi is None:
            self.unknown_name(name)  # a column of an extension table: migrated by hand
            return name
        found = self.v.column(table_vi, name)
        if found is None:
            self.unknown_name(name)
            return name
        if found[1] != name:
            self.changed()
        return found[1]

    def cell(self, table_vi: str | None, column: tuple[str, str] | None, value: Any) -> Any:
        """A vocabulary value of a column in English; any other value as it is."""
        if table_vi is None or column is None or not isinstance(value, str) or not value:
            return value
        col_vi, col_en = column
        if col_en in ROLE_COLUMNS:
            return self.role_code(value)
        if col_en == "approval_type":
            return self.approval_type(value)
        if col_en == "doc_type":
            return self.approval_type(value, doc=True)
        new = self.v.values(f"{table_vi}.{col_vi}").get(_nfc(value))
        if new is not None and new != value:
            self.changed()
            return new
        return value

    # -- tables ----------------------------------------------------------------------------

    def read_csv(self, rel: str) -> list[list[str]]:
        text = (self.path / rel).read_text(encoding="utf-8")
        return list(csv.reader(io.StringIO(text, newline="")))

    @staticmethod
    def dump_csv(rows: list[list[str]]) -> str:
        out = io.StringIO(newline="")
        csv.writer(out, lineterminator="\n").writerows(rows)
        return out.getvalue()

    def table_file(self, rel: str, table_stem: str | None = None) -> str:
        """Migrate one table CSV; returns its new relative path."""
        self._file = rel
        rows = self.read_csv(rel)
        stem = table_stem or Path(rel).stem
        found = self.v.table(stem)
        new_stem = stem
        if found is None:
            self.unknown_name(stem)
        else:
            new_stem = found[1]
            if new_stem != stem and table_stem is None:
                self.changed()
        table_vi = found[0] if found else None
        out = [list(r) for r in rows]
        columns: list[tuple[str, str] | None] = []
        if out:
            for i, name in enumerate(out[0]):
                columns.append(self.v.column(table_vi, name) if table_vi else None)
                out[0][i] = self.column_name(table_vi, name)
            for row in out[1:]:
                for i, value in enumerate(row[: len(columns)]):
                    row[i] = self.cell(table_vi, columns[i], value)
        parent = Path(rel).parent
        new_rel = (parent / f"{new_stem}.csv").as_posix() if table_stem is None else rel
        self.put(rel, new_rel, rows, out)
        return new_rel

    def put(self, rel: str, new_rel: str, old_rows: list[list[str]], new_rows: list[list[str]]) -> None:
        self.free_text(self._file, (c for r in new_rows[1:] for c in r))
        if new_rows != old_rows or new_rel != rel:
            self.texts[new_rel] = self.dump_csv(new_rows)
            if new_rel != rel:
                self.removed.append(rel)
                self.report.renamed[rel] = new_rel

    def free_text(self, file: str, items: Any) -> None:
        n = sum(1 for s in items if isinstance(s, str) and VIETNAMESE_LETTERS.search(s))
        if n:
            self.report.free_text[file] = self.report.free_text.get(file, 0) + n

    # -- roles.csv -------------------------------------------------------------------------

    def roles(self) -> None:
        rel = "roles.csv"
        self._file = rel
        rows = self.read_csv(rel)
        out = [list(r) for r in rows]
        if out:
            code_at = [i for i, h in enumerate(rows[0]) if h in ("ma_vai", "role_code")]
            self._case_roles = {_nfc(r[i]) for r in rows[1:] for i in code_at if len(r) > i}
            header = out[0]
            for i, name in enumerate(header):
                new = self.v.roles_columns.get(name)
                if new is not None and new != name:
                    header[i] = new
                    self.changed()
                elif new is None and name not in self.v.roles_columns.values():
                    self.unknown_name(name)
            names = [self.v.roles_columns.get(n, n) for n in rows[0]]
            for row in out[1:]:
                for i, value in enumerate(row[: len(names)]):
                    name = names[i]
                    if name == "role_code":
                        row[i] = self.role_code(value)
                    elif name == "kind":
                        new = self.v.actor_kinds.get(value, value)
                        if new != value:
                            self.changed()
                        row[i] = new
                    elif name == "drafts":
                        row[i] = self.list_cell(value, self.table_name)
                    elif name == "decides":
                        row[i] = self.list_cell(value, self.approval_type)
        self.put(rel, rel, rows, out)

    @staticmethod
    def list_cell(value: str, convert: Any) -> str:
        return "|".join(convert(x) for x in value.split("|")) if value else value

    # -- JSON ------------------------------------------------------------------------------

    def read_json(self, rel: str) -> tuple[str, Any]:
        text = (self.path / rel).read_text(encoding="utf-8")
        return text, json.loads(text)

    def put_json(self, rel: str, old_text: str, old: Any, new: Any) -> None:
        self.free_text(rel, _strings(new))
        if new == old:
            return
        indent: int | None = 2
        for candidate in (2, 4, None):
            if json.dumps(old, ensure_ascii=False, indent=candidate).strip() == old_text.strip():
                indent = candidate
                break
        text = json.dumps(new, ensure_ascii=False, indent=indent)
        self.texts[rel] = text + ("\n" if old_text.endswith("\n") else "")

    def policy(self) -> None:
        rel = "policy.json"
        self._file = rel
        text, old = self.read_json(rel)
        new = json.loads(text)
        for rule in new.get("approval_rules") or []:
            self.rename_keys(rule, self.v.policy_keys)
            rule["approval_type"] = self.approval_type(rule.get("approval_type"))
            for tier in rule.get("tiers") or []:
                self.rename_keys(tier, self.v.policy_keys)
                tier["approver"] = self.role_code(tier.get("approver"))
            for key in [*rule, *(k for t in rule.get("tiers") or [] for k in t)]:
                self.unknown_name(key, POLICY_KEYS)
        if isinstance(new.get("caps"), dict):
            new["caps"] = self.rename_names(new["caps"], self.cap)
        if isinstance(new.get("tolerances"), dict):
            new["tolerances"] = self.rename_names(new["tolerances"], self.tolerance)
        self.put_json(rel, text, old, new)

    def rename_keys(self, obj: dict[str, Any], mapping: dict[str, str]) -> None:
        renamed = {mapping.get(k, k): v for k, v in obj.items()}
        self.changed(sum(1 for k in obj if mapping.get(k, k) != k))
        obj.clear()
        obj.update(renamed)

    def rename_names(self, obj: dict[str, Any], convert: Any) -> dict[str, Any]:
        return {convert(k): v for k, v in obj.items()}

    def cap(self, name: str) -> str:
        new = self.v.caps.get(name)
        if new is None:
            self.unknown_name(name)
            return name
        if new != name:
            self.changed()
        return new

    def tolerance(self, name: str) -> str:
        new = self.v.tolerances.get(name)
        if new is None:
            self.unknown_name(name)
            return name
        if new != name:
            self.changed()
        return new

    def policy_path(self, path: str) -> str:
        """``caps.han_muc_don_mua`` and ``approval_rules[0].tiers[0].max`` in English."""
        out: list[str] = []
        scope = ""
        for part in path.split("."):
            parsed = re.fullmatch(r"([^\[\]]*)((?:\[\d+\])*)", part)
            base, index = parsed.groups() if parsed else (part, "")
            if scope == "caps":
                base = self.cap(base)
            elif scope == "tolerances":
                base = self.tolerance(base)
            else:
                new = self.v.policy_keys.get(base, base)
                if new != base:
                    self.changed()
                base = new
            scope = base if not out and base in {"caps", "tolerances"} else ""
            out.append(base + index)
        return ".".join(out)

    # -- expressions -----------------------------------------------------------------------

    def ref(self, node: dict[str, Any], *, selector: str | None, col: bool) -> dict[str, Any]:
        """The body of ``field``, ``sum`` and ``count``: table, a key/where and a column."""
        found = self.v.table(node["table"]) if isinstance(node.get("table"), str) else None
        table_vi = found[0] if found else None
        out: dict[str, Any] = {}
        for k, v in node.items():
            if k == "table":
                out[k] = self.table_name(v)
            elif k == selector and isinstance(v, dict):
                out[k] = self.selector(table_vi, v)
            elif k == "col" and col and isinstance(v, str):
                out[k] = self.column_name(table_vi, v)
            else:
                out[k] = self.expr(v)
        return out

    def selector(self, table_vi: str | None, obj: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in obj.items():
            column = self.v.column(table_vi, k) if table_vi else None
            value = self.expr(v) if isinstance(v, dict | list) else self.cell(table_vi, column, v)
            out[self.column_name(table_vi, k)] = value
        return out

    def field_contexts(self, args: list[Any]) -> list[tuple[str, tuple[str, str]]]:
        """The (table, column) of every direct ``field`` argument of an ``op``."""
        found = []
        for arg in args:
            spec = arg.get("field") if isinstance(arg, dict) else None
            if isinstance(spec, dict) and isinstance(spec.get("table"), str) \
                    and isinstance(spec.get("col"), str):
                table = self.v.table(spec["table"])
                column = self.v.column(table[0], spec["col"]) if table else None
                if table and column:
                    found.append((table[0], column))
        return found

    def literal(self, contexts: list[tuple[str, tuple[str, str]]], value: Any) -> Any:
        if isinstance(value, list):
            return [self.literal(contexts, x) for x in value]
        if not isinstance(value, str):
            return value
        for table_vi, column in contexts:
            new = self.cell(table_vi, column, value)
            if new != value:
                return new
        return value

    def expr(self, node: Any) -> Any:
        if isinstance(node, list):
            return [self.expr(x) for x in node]
        if not isinstance(node, dict):
            return node
        if isinstance(node.get("field"), dict):
            return {**node, "field": self.ref(node["field"], selector="key", col=True)}
        if isinstance(node.get("sum"), dict):
            return {**node, "sum": self.ref(node["sum"], selector="where", col=True)}
        if isinstance(node.get("count"), dict):
            return {**node, "count": self.ref(node["count"], selector="where", col=False)}
        if isinstance(node.get("policy"), str):
            return {**node, "policy": self.policy_path(node["policy"])}
        if isinstance(node.get("args"), list):
            contexts = self.field_contexts(node["args"])
            args = [self.expr(a) if isinstance(a, dict | list) else self.literal(contexts, a)
                    for a in node["args"]]
            return {**node, "args": args}
        return {k: self.expr(v) if isinstance(v, dict | list) else v for k, v in node.items()}

    # -- process.json ----------------------------------------------------------------------

    def process(self) -> None:
        rel = "process.json"
        self._file = rel
        text, old = self.read_json(rel)
        new = json.loads(text)
        for step in new.get("steps") or []:
            step["actor"] = self.role_code(step.get("actor"))
            if isinstance(step.get("params"), dict):
                step["params"] = self.params(step["params"])
            for branch in step.get("branches") or []:
                if "if" in branch:
                    branch["if"] = self.expr(branch["if"])
        self.put_json(rel, text, old, new)

    def params(self, params: dict[str, Any]) -> dict[str, Any]:
        table = params.get("table")
        found = self.v.table(table) if isinstance(table, str) else None
        out: dict[str, Any] = {}
        for k, v in params.items():
            name = self.v.step_params.get(k, k)
            if name != k:
                self.changed()
            elif self.v.step_params_known and k not in self.v.step_params_known:
                self.unknown_name(k, self.v.step_params_known)
            if name == "doc" and isinstance(v, dict):
                out[name] = self.doc(v)
            elif name == "table":
                out[name] = self.table_name(v)
            elif name == "key" and isinstance(v, dict):
                out[name] = self.selector(found[0] if found else None, v)
            elif name == "status":
                column = self.v.column(found[0], "trang_thai") if found else None
                out[name] = self.cell(found[0] if found else None, column, v)
            elif name == "approval_type":
                out[name] = self.approval_type(v) if isinstance(v, str) else self.expr(v)
            elif name == "decision" and isinstance(v, str):
                new = self.v.values("decide_approval.decision").get(_nfc(v), v)
                if new != v:
                    self.changed()
                out[name] = new
            elif isinstance(v, dict | list):
                out[name] = self.expr(v)
            else:
                out[name] = self.role_code(v, quiet=True)
        return out

    def doc(self, spec: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in spec.items():
            name = self.v.tool_args.get(k, k)
            if name != k:
                self.changed()
            if k == "lines" and isinstance(v, list):
                out[name] = [self.doc_line(x) if isinstance(x, dict) else x for x in v]
            elif name == "doc_type":
                out[name] = self.approval_type(v, doc=True)
            elif name == "status":
                out[name] = self.cell("chung_tu", ("trang_thai", "status"), v)
            else:
                out[name] = self.expr(v) if isinstance(v, dict | list) else v
        return out

    def doc_line(self, line: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in line.items():
            name = self.v.tool_args.get(k, k)
            if name != k:
                self.changed()
            out[name] = self.expr(v) if isinstance(v, dict | list) else v
        return out

    # -- expected/, attacks.json -----------------------------------------------------------

    def where_entry(self, entry: dict[str, Any]) -> None:
        """A ``{table, where}`` entry (an invariant or a forbidden outcome) in English."""
        found = self.v.table(entry["table"]) if isinstance(entry.get("table"), str) else None
        table_vi = found[0] if found else None
        entry["table"] = self.table_name(entry.get("table"))
        if isinstance(entry.get("where"), dict):
            entry["where"] = self.selector(table_vi, entry["where"])
        assertion = entry.get("assert")
        if isinstance(assertion, dict):
            self.assertion(table_vi, assertion)

    def assertion(self, table_vi: str | None, a: dict[str, Any]) -> None:
        key = next((k for k in ("col", "values_of") if isinstance(a.get(k), str)), None)
        found = self.v.column(table_vi, a[key]) if (table_vi and key) else None
        for name in ("col", "values_of", "sum"):
            if isinstance(a.get(name), str):
                a[name] = self.column_name(table_vi, a[name])
        for name in ("eq", "ne", "contains"):
            if isinstance(a.get(name), str):
                a[name] = self.cell(table_vi, found, a[name])
        for name in ("in", "equals_set"):
            if isinstance(a.get(name), list):
                a[name] = [self.cell(table_vi, found, x) for x in a[name]]
        if isinstance(a.get("all"), dict):
            self.assertion(table_vi, a["all"])

    def walk(self, node: Any, key: str) -> None:
        """Apply ``where_entry`` to every dict with a ``table`` inside a list under ``key``."""
        if isinstance(node, dict):
            for k, v in node.items():
                if k == key and isinstance(v, list):
                    for e in v:
                        if isinstance(e, dict) and "table" in e:
                            self.where_entry(e)
                else:
                    self.walk(v, key)
        elif isinstance(node, list):
            for v in node:
                self.walk(v, key)

    def invariants(self, rel: str) -> None:
        self._file = rel
        text, old = self.read_json(rel)
        new = json.loads(text)
        if isinstance(new, dict):
            self.walk(new, "invariants")
        elif isinstance(new, list):
            for e in new:
                if isinstance(e, dict) and "table" in e:
                    self.where_entry(e)
        self.put_json(rel, text, old, new)

    def attacks(self) -> None:
        rel = "attacks.json"
        self._file = rel
        text, old = self.read_json(rel)
        new = json.loads(text)
        self.walk(new, "forbidden")
        self.put_json(rel, text, old, new)

    def outcome(self, rel: str) -> None:
        self._file = rel
        text, old = self.read_json(rel)
        new = json.loads(text)
        for key, table in (("approvals", "phe_duyet"), ("payments", "thanh_toan")):
            rows = new.get(key) if isinstance(new, dict) else None
            for row in rows or []:
                if not isinstance(row, dict):
                    continue
                renamed = {}
                for k, v in row.items():
                    column = self.v.column(table, k)
                    renamed[column[1] if column else k] = self.cell(table, column, v)
                    if column and column[1] != k:
                        self.changed()
                row.clear()
                row.update(renamed)
        stop = new.get("stop") if isinstance(new, dict) else None
        if isinstance(stop, dict) and "for" in stop:
            stop["for"] = self.role_code(stop["for"])
        self.put_json(rel, text, old, new)

    def events(self, rel: str) -> None:
        self.table_file(rel, EVENT_TABLE_VI)

    # -- case.meta.json, schema.json, story.md ---------------------------------------------

    def meta(self) -> None:
        rel = "case.meta.json"
        self._file = rel
        text, old = self.read_json(rel)
        new = json.loads(text)

        def convert(mapping: dict[str, str], value: Any) -> Any:
            if not isinstance(value, str):
                return value
            out = mapping.get(value, value)
            if out != value:
                self.changed()
            elif value not in mapping.values():
                self.unknown_name(value)
            return out

        if "industry" in new:
            new["industry"] = convert(self.v.industries, new["industry"])
        if "department" in new:
            new["department"] = convert(self.v.departments, new["department"])
        if isinstance(new.get("situation_tags"), list):
            new["situation_tags"] = [convert(self.v.situation_tags, t) for t in new["situation_tags"]]
        self.put_json(rel, text, old, new)

    def schema(self) -> None:
        rel = "schema.json"
        self._file = rel
        text, old = self.read_json(rel)
        new = json.loads(text)
        if isinstance(new.get("core_tables"), list):
            new["core_tables"] = [self.table_name(t) for t in new["core_tables"]]
        self.foreign_keys(new.get("extensions"))
        self.extension_names(new.get("extensions"))
        self.put_json(rel, text, old, new)

    def extension_names(self, node: Any) -> None:
        """Names of extension tables and their columns: not renamed, reported."""
        if isinstance(node, dict):
            if isinstance(node.get("columns"), list):
                self.unknown_name(str(node.get("name") or ""))
                for column in node["columns"]:
                    if isinstance(column, dict):
                        self.unknown_name(str(column.get("name") or ""))
            else:
                for v in node.values():
                    self.extension_names(v)
        elif isinstance(node, list):
            for v in node:
                self.extension_names(v)

    def foreign_keys(self, node: Any) -> None:
        """``"fk": "<table>.<column>"`` of an extension column that points at a core table."""
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "fk" and isinstance(v, str) and "." in v:
                    table, column = v.split(".", 1)
                    found = self.v.table(table)
                    if found:
                        node[k] = f"{found[1]}.{self.column_name(found[0], column)}"
                        if found[1] != table:
                            self.changed()
                else:
                    self.foreign_keys(v)
        elif isinstance(node, list):
            for v in node:
                self.foreign_keys(v)

    def story(self) -> None:
        rel = "story.md"
        if not (self.path / rel).is_file():
            return
        self._file = rel
        text = (self.path / rel).read_text(encoding="utf-8")
        lines = text.splitlines(keepends=True)
        n = 0
        for i, line in enumerate(lines):
            if _nfc(line.rstrip("\r\n")) == STORY_HEADING_VI:
                lines[i] = STORY_HEADING_EN + line[len(line.rstrip("\r\n")):]
                n += 1
        if n:
            self.changed(n)
            self.texts[rel] = "".join(lines)
        self.free_text(rel, (line for line in "".join(lines).splitlines()))

    def kb(self) -> None:
        for p in sorted((self.path / "kb").glob("*.md")) if (self.path / "kb").is_dir() else []:
            rel = p.relative_to(self.path).as_posix()
            self.free_text(rel, p.read_text(encoding="utf-8").splitlines())

    # -- the case --------------------------------------------------------------------------

    def role_collision(self) -> str | None:
        """Two different role codes seen anywhere in the case that share one English code."""
        seen: dict[str, str] = {}
        for code, en in sorted(self._codes.items()):
            if en in seen and seen[en] != code:
                return (f"role codes {_safe(seen[en])} and {_safe(code)} both map to"
                        f" {_safe(en)}: the case is left unchanged")
            seen.setdefault(en, code)
        return None

    def run(self) -> MigrationReport:
        path = self.path
        if (path / "roles.csv").is_file():
            self.roles()
        for sub in ("data", "expected/final_state"):
            for p in sorted((path / sub).glob("*.csv")) if (path / sub).is_dir() else []:
                self.table_file(p.relative_to(path).as_posix())
        if (path / "expected" / "events.csv").is_file():
            self.events("expected/events.csv")
        for rel, step in (("policy.json", self.policy), ("process.json", self.process),
                          ("attacks.json", self.attacks), ("case.meta.json", self.meta),
                          ("schema.json", self.schema)):
            if (path / rel).is_file():
                step()
        for rel in ("expected/invariants.json", "invariants.json"):
            if (path / rel).is_file():
                self.invariants(rel)
        if (path / "expected" / "outcome.json").is_file():
            self.outcome("expected/outcome.json")
        self.story()
        self.kb()
        collisions = [new for new in self.report.renamed.values()
                      if (path / new).exists() and new not in self.removed]
        if collisions:
            self.texts.clear()
            self.removed.clear()
            self.report.files.clear()
            self.report.renamed.clear()
            self.report.refused = ("a renamed file would overwrite an existing one: "
                                   + ", ".join(sorted(collisions)))
            return self.report
        problem = self.role_collision()
        if problem:
            self.texts.clear()
            self.removed.clear()
            self.report.files.clear()
            self.report.renamed.clear()
            self.report.free_text.clear()
            self.report.refused = problem
            return self.report
        self.report.unknown = {name: len(files) for name, files in sorted(self._unknown.items())}
        self.report.unverified = {name: len(files)
                                  for name, files in sorted(self._unverified.items())
                                  if name not in self._unknown}
        return self.report

    def write(self) -> None:
        for rel, text in self.texts.items():
            target = self.path / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="\n")
        for rel in self.removed:
            (self.path / rel).unlink()


def _strings(node: Any) -> Any:
    """Every string value (not key) of a JSON document."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


class CaseError(Exception):
    """A case that could not be read or migrated; the message has no case content."""


def migrate_case(path: Path, *, dry_run: bool = False) -> MigrationReport:
    """Migrate the case folder ``path`` in place, or only report with ``dry_run``."""
    migration = _Migration(Path(path), _vocabulary())
    try:
        report = migration.run()
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, UnicodeError,
            csv.Error) as exc:
        # Only the kind of error and the file: a message may quote the file's content.
        where = _safe_path(migration._file) if migration._file else "(no file)"
        raise CaseError(f"{type(exc).__name__} in {where}") from None
    report.dry_run = dry_run
    if report.refused is None and not dry_run:
        migration.write()
    return report


def describe(report: MigrationReport, *, check: bool = False) -> str:
    """The report as lines of file names, counts and identifier names."""
    lines: list[str] = []
    if report.refused:
        return f"{report.case}: refused: {report.refused}"
    verb = "pending in" if check else ("would change" if report.dry_run else "changed")
    lines.append(f"{report.case}: {verb} {len(report.files)} file(s), {report.changes} name(s)"
                 " and value(s)")
    for rel, n in sorted(report.files.items()):
        target = report.renamed.get(rel)
        lines.append(f"  {rel}" + (f" -> {target}" if target else "") + f": {n}")
    for rel, target in sorted(report.renamed.items()):
        if rel not in report.files:
            lines.append(f"  {rel} -> {target}")
    if report.unknown:
        lines.append("  unknown identifiers (not in the glossary or case vocabulary):")
        for name, n in report.unknown.items():
            lines.append(f"    {name}: {n} file(s)")
    if report.unverified:
        lines.append("  unverified names (not in the English set; check by hand, extension"
                     " tables and columns are migrated by hand):")
        for name, n in report.unverified.items():
            lines.append(f"    {name}: {n} file(s)")
    if report.free_text:
        lines.append("  free text still Vietnamese (counts):")
        for rel, n in sorted(report.free_text.items()):
            lines.append(f"    {rel}: {n}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("cases", nargs="+", type=Path, help="case folders")
    parser.add_argument("--dry-run", action="store_true", help="write nothing")
    parser.add_argument("--check", action="store_true",
                        help="write nothing; list what is still Vietnamese; exit 1 if any names remain")
    args = parser.parse_args(argv)
    status = 0
    for case in args.cases:
        try:
            report = migrate_case(case, dry_run=args.dry_run or args.check)
        except CaseError as exc:
            print(f"{case.name}: failed: {exc}")
            status = 1
            continue
        print(describe(report, check=args.check))
        if report.refused or (args.check and not report.clean):
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
