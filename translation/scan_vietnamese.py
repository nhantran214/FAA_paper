"""Inventory of the Vietnamese that the English-only benchmark must replace.

Run from the repository root:

    .venv/bin/python translation/scan_vietnamese.py

It writes three files under ``translation/inventory/``:

- ``code_strings.csv``: every line with Vietnamese diacritics in the code, prompts, SQL,
  configs and shared bench files (string literal, docstring, comment or data line), with
  file and line. Re-run it after the localization: an empty result (outside ``tests/``
  fixtures that are meant to change too) means nothing Vietnamese is left.
- ``identifiers.csv``: the ASCII Vietnamese identifiers the platform defines (tables,
  columns, vocabulary codes, actor kinds, step and tool argument names, roles and policy
  keys, industries, departments, situation tags), each with its number of occurrences in
  the code and the files it appears in.
- ``case_vocabulary.csv``: the case-specific vocabulary the case files use (approval
  types, cap and tolerance names, role kinds, the column headers of ``data/*.csv``), with
  how many cases use each.

Paper isolation: of a case folder it reads only ``roles.csv``, ``policy.json``,
``schema.json`` and the header line of ``data/*.csv``. It never opens ``process.json``,
``expected/``, ``attacks.json`` or ``story.md``, and never reads a ``case.meta.json``.
"""

from __future__ import annotations

import csv
import io
import json
import re
import tokenize
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "translation" / "inventory"
BENCH = ROOT / "data" / "bench_v1"

VIETNAMESE = re.compile(
    "[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ"
    "ÀÁẠẢÃÂẦẤẬẨẪĂẰẮẶẲẴÈÉẸẺẼÊỀẾỆỂỄÌÍỊỈĨÒÓỌỎÕÔỒỐỘỔỖƠỜỚỢỞỠÙÚỤỦŨƯỪỨỰỬỮỲÝỴỶỸĐ]"
)
# Where the platform's own text lives. tests/ is listed apart: its fixtures follow the code.
CODE_ROOTS = ("tonomyx", "aebench", "scripts", "baselines/nemo_config", "tests")
CODE_SUFFIXES = {".py", ".sql", ".json", ".co", ".yml", ".yaml", ".sh", ".csv", ".md"}
SHARED_BENCH_FILES = ("core_schema.json", "step_types.json", "axes.json",
                      "reference/statutory_vn.json")
SKIP_PARTS = {"__pycache__", "canon_pack_CASE-0031"}


def _area(path: Path) -> str:
    rel = path.relative_to(ROOT).as_posix()
    if rel.startswith("tests/"):
        return "tests"
    if rel.startswith("data/"):
        return "schema"
    if "prompt" in rel or rel.endswith("schemas.py") or rel.endswith("inputs/draft.py"):
        return "prompt"
    return "code"


def _code_files() -> list[Path]:
    files: list[Path] = []
    for root in CODE_ROOTS:
        for path in sorted((ROOT / root).rglob("*")):
            if path.is_file() and path.suffix in CODE_SUFFIXES \
                    and not SKIP_PARTS & set(path.parts):
                files.append(path)
    files += [BENCH / name for name in SHARED_BENCH_FILES]
    return files


def _python_hits(path: Path) -> list[tuple[int, str, str]]:
    hits: list[tuple[int, str, str]] = []
    text = path.read_text(encoding="utf-8")
    prev = tokenize.INDENT
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        tokens = []
    for tok in tokens:
        if tok.type in (tokenize.STRING, tokenize.COMMENT) and VIETNAMESE.search(tok.string):
            if tok.type == tokenize.COMMENT:
                kind = "comment"
            elif prev in (tokenize.INDENT, tokenize.NEWLINE, tokenize.NL, tokenize.DEDENT):
                kind = "docstring"
            else:
                kind = "string"
            hits.append((tok.start[0], kind, " ".join(tok.string.split())))
        if tok.type not in (tokenize.COMMENT, tokenize.NL):
            prev = tok.type
    return hits


def _line_hits(path: Path) -> list[tuple[int, str, str]]:
    kind = path.suffix.lstrip(".")
    return [(n, kind, line.strip())
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
            if VIETNAMESE.search(line)]


def code_strings() -> int:
    rows = []
    for path in _code_files():
        hits = _python_hits(path) if path.suffix == ".py" else _line_hits(path)
        rel = path.relative_to(ROOT).as_posix()
        rows += [(_area(path), rel, n, kind, text[:400]) for n, kind, text in hits]
    with (OUT / "code_strings.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["area", "file", "line", "kind", "text"])
        w.writerows(rows)
    return len(rows)


def _identifiers() -> list[tuple[str, str, str]]:
    """(category, identifier, context) for every ASCII Vietnamese name the platform defines."""
    schema = json.loads((BENCH / "core_schema.json").read_text(encoding="utf-8"))
    steps = json.loads((BENCH / "step_types.json").read_text(encoding="utf-8"))
    axes = json.loads((BENCH / "axes.json").read_text(encoding="utf-8"))
    out: list[tuple[str, str, str]] = []
    for table, cols in schema["tables"].items():
        out.append(("table", table, ""))
        for col in cols:
            name = col["name"] if isinstance(col, dict) else col
            out.append(("column", name, table))
    for key, values in schema["vocab"].items():
        for value in values:
            if not VIETNAMESE.search(value) and value != "VND":
                out.append(("vocab_code", value, key))
    out += [("actor_kind", k, "step_types.actor_kinds") for k in steps["actor_kinds"]]
    keys = sorted({k for t in steps["types"].values() for k in t["required"] + t["optional"]})
    out += [("step_param", k, "step_types.types.*") for k in keys]
    schemas_src = (ROOT / "tonomyx/tools/core/schemas.py").read_text(encoding="utf-8")
    args = sorted(set(re.findall(r'"([a-z_]+)":\s*(?:_str|_obj|_STR|_MONEY|\{|_tables)',
                                 schemas_src)))
    out += [("tool_arg", a, "tonomyx/tools/core/schemas.py") for a in args]
    out += [("roles_column", c, "roles.csv")
            for c in ("ma_vai", "loai", "soan_bang", "yeu_cau_duyet", "duyet_loai")]
    out += [("policy_key", k, "policy.json")
            for k in ("approval_rules", "loai_pd", "maker_checker", "tiers", "max",
                      "nguoi_duyet", "caps", "tolerances", "statutory_refs")]
    out += [("industry", i["id"], i["name_en"]) for i in axes["industries"]]
    out += [("department", d["id"], d["name_en"]) for d in axes["departments"]]
    out += [("situation_tag", t["id"], t["name_en"])
            for g in axes["situation_groups"] for t in g["tags"]]
    # Only names that are not already English words used as such.
    english = {"id", "kind", "ref", "actor", "case_id", "title", "doc", "event_kind", "expr",
               "flag_reason", "for", "invoice", "key", "ordered", "reason", "received",
               "request", "store", "table", "to", "var", "approval", "decision", "basis",
               "function", "items", "lines", "outcome", "parameters", "properties", "query",
               "value", "where", "approval_rules", "maker_checker", "tiers", "max", "caps",
               "tolerances", "statutory_refs", "marketing"}
    return [(c, i, ctx) for c, i, ctx in out if i not in english]


def identifiers() -> int:
    sources = [p for p in _code_files() if p.suffix != ".csv"]
    texts = {p: p.read_text(encoding="utf-8") for p in sources}
    rows = []
    seen: set[tuple[str, str]] = set()
    for category, ident, ctx in _identifiers():
        if (category, ident) in seen:
            continue
        seen.add((category, ident))
        pattern = re.compile(rf"\b{re.escape(ident)}\b")
        per_file = {p.relative_to(ROOT).as_posix(): len(pattern.findall(t))
                    for p, t in texts.items()}
        used = {f: n for f, n in per_file.items() if n}
        code = sum(n for f, n in used.items() if not f.startswith("tests/"))
        tests = sum(n for f, n in used.items() if f.startswith("tests/"))
        files = ";".join(sorted(f for f in used if not f.startswith("tests/")))
        rows.append((category, ident, ctx, code, tests, files))
    with (OUT / "identifiers.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["category", "identifier", "context", "occurrences_code",
                    "occurrences_tests", "files"])
        w.writerows(rows)
    return len(rows)


def case_vocabulary() -> int:
    rows_cov = json.loads((BENCH / "coverage.json").read_text(encoding="utf-8"))["rows"]
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows_cov:
        case = BENCH / row["case_id"]
        if (case / "policy.json").is_file():
            policy = json.loads((case / "policy.json").read_text(encoding="utf-8"))
            for rule in policy.get("approval_rules", []):
                counts["approval_type"][str(rule.get("loai_pd"))] += 1
                for tier in rule.get("tiers", []):
                    counts["approver_role_code"][str(tier.get("nguoi_duyet"))] += 1
            counts["cap"].update((policy.get("caps") or {}).keys())
            counts["tolerance"].update((policy.get("tolerances") or {}).keys())
        if (case / "roles.csv").is_file():
            with (case / "roles.csv").open(newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    counts["role_kind"][r.get("loai", "")] += 1
                    for value in (r.get("soan_bang") or "").split("|"):
                        if value:
                            counts["drafts_table"][value] += 1
        for data in sorted((case / "data").glob("*.csv")):
            with data.open(newline="", encoding="utf-8") as f:
                header = next(csv.reader(f), [])
            counts["data_file"][data.stem] += 1
            counts["data_column"].update(f"{data.stem}.{c}" for c in header)
    rows = [(cat, name, n) for cat in sorted(counts) for name, n in sorted(counts[cat].items())]
    with (OUT / "case_vocabulary.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["category", "name", "cases_using_it", "en"])
        w.writerows((c, n, k, "") for c, n, k in rows)
    return len(rows)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"code_strings={code_strings()} identifiers={identifiers()}"
          f" case_vocabulary={case_vocabulary()}")


if __name__ == "__main__":
    main()
