"""Inventory of the Vietnamese left in the repository, and the scope of the English-only lock.

Run from the repository root:

    .venv/bin/python translation/scan_vietnamese.py

It writes four files under ``translation/inventory/``:

- ``code_strings.csv``: every line with Vietnamese diacritics in the scope (code, prompts,
  SQL, configs, tests, shared bench files, README and docs), with file and line. After the
  localization it lists nothing: ``tests/quality/test_english_only.py`` enforces that.
- ``identifiers.csv``: every Vietnamese identifier of ``glossary.csv`` that is still spelled
  in the scope, with its number of occurrences in the code and in the tests, and the files.
  Names that are also English words are listed apart from the blind-safe ones.
- ``case_vocabulary.csv``: the case-specific vocabulary the case files use (approval
  types, cap and tolerance names, role kinds, the column headers of ``data/*.csv``), with
  how many cases use each and the agreed English (column ``en``). Rows already in the file
  keep their ``en`` and stay even when no case uses the name any more (the mapping is the
  source of ``migrate_case.py``).
- ``allow_listed.csv``: the paths the scan does not read, with the reason.

Paper isolation: of a case folder it reads only ``roles.csv``, ``policy.json``,
``schema.json`` and the header line of ``data/*.csv``. It never opens ``process.json``,
``expected/``, ``attacks.json`` or ``story.md``, never reads a ``case.meta.json``, and
the scope walker does not enter ``data/bench_v1/CASE-V1-*`` at all, nor any folder of
``data/bench_dev`` other than a CASE-DEV case or ``reference``.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import subprocess
import sys
import tokenize
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # run as a script: ``translation.vocab`` must import
    sys.path.insert(0, str(ROOT))
OUT = ROOT / "translation" / "inventory"
BENCH = ROOT / "data" / "bench_v1"

VIETNAMESE = re.compile(
    "[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ"
    "ÀÁẠẢÃÂẦẤẬẨẪĂẰẮẶẲẴÈÉẸẺẼÊỀẾỆỂỄÌÍỊỈĨÒÓỌỎÕÔỒỐỘỔỖƠỜỚỢỞỠÙÚỤỦŨƯỪỨỰỬỮỲÝỴỶỸĐ]"
)
# --- scope of the English-only lock --------------------------------------------------------
# Scanned: the platform's own text. Directories are listed as repository-relative posix paths.
# The development cases (data/bench_dev) are new, English throughout, and read in full.
SCAN_ROOTS = ("tonomyx", "aebench", "scripts", "baselines/nemo_config", "tests", "experiments",
              "data/bench_v1", "data/bench_dev", "data/evaluation")
SCAN_FILES = ("README.md", "baselines/README.md", "conftest.py")
CODE_SUFFIXES = {".py", ".sql", ".json", ".co", ".yml", ".yaml", ".sh", ".csv", ".md", ".rego"}
DOC_SUFFIXES = {".md"}
# Not read, each with its reason (see ``_is_allowed_dir`` for how a key matches).
ALLOW_LIST: dict[str, str] = {
    "translation": "the mapping and its fixtures hold Vietnamese on purpose",
    "tests/translation": "all of tests/translation (tests and fixtures) holds Vietnamese"
                         " samples on purpose",
    "data/bench_v1/CASE-V1-": "real cases, never opened by tooling (paper isolation)",
    "paper": "paper workspace, gitignored",
    "baselines/agentdojo": "vendored upstream code",
    "baselines/camel": "vendored upstream code",
    "baselines/nemo_guardrails": "vendored upstream code",
    "baselines/purple_llama": "vendored upstream code",
    "baselines/progent": "vendored upstream code",
    "baselines/llama_guard_format": "vendored upstream code",
    ".venv": "virtual environment",
    ".git": "version control",
    ".superpowers": "agent working files",
    "__pycache__": "bytecode caches",
}
# Files of an otherwise scanned root that hold Vietnamese on purpose (scanners and their
# Vietnamese examples), each with its reason.
FILE_ALLOW_LIST: dict[str, str] = {
    "tests/quality/test_comments_are_english.py":
        "the comment scanner holds Vietnamese sample sentences and the diacritic set",
    "tests/quality/test_english_only.py":
        "the lock itself spells the patterns it forbids (the old suffix, the old kind ``so``)",
}


BARE_DIRS = frozenset({".venv", ".git", ".superpowers", "__pycache__"})
# In the development bench only CASE-DEV case folders and the shared reference folder are
# read: a test case copied there (CASE-V1-*) or any other folder is never entered.
DEV_BENCH_DIR = "data/bench_dev"
DEV_BENCH_FOLDER = re.compile(r"CASE-DEV-[0-9]{4}|reference")


def _is_allowed_dir(rel: str, name: str) -> bool:
    """``rel`` is the directory's repository-relative path. A key ending in ``-`` is a path
    prefix (``data/bench_v1/CASE-V1-``), any other key is an exact path; the names in
    ``BARE_DIRS`` are skipped at every depth, and so is a folder directly in
    ``data/bench_dev`` that is not a CASE-DEV case or ``reference``."""
    if name in BARE_DIRS:
        return True
    if rel == f"{DEV_BENCH_DIR}/{name}" and not DEV_BENCH_FOLDER.fullmatch(name):
        return True
    return any(rel.startswith(key) if key.endswith("-") else rel == key for key in ALLOW_LIST)


def _docs_tracked() -> list[Path]:
    """The tracked files under ``docs/`` (the folder is mostly untracked working notes)."""
    try:
        out = subprocess.run(["git", "ls-files", "docs"], cwd=ROOT, capture_output=True,
                             text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    return [ROOT / line for line in out.splitlines() if line]


def scope_files() -> list[Path]:
    """Every file the lock checks, sorted. Never enters an allow-listed directory, so it
    never lists or opens a file under ``data/bench_v1/CASE-V1-*``."""
    files: list[Path] = []
    for root in SCAN_ROOTS:
        base = ROOT / root
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            here = Path(dirpath).relative_to(ROOT).as_posix()
            dirnames[:] = sorted(d for d in dirnames
                                 if not _is_allowed_dir(f"{here}/{d}", d))
            files += [Path(dirpath) / f for f in sorted(filenames)
                      if Path(f).suffix in CODE_SUFFIXES]
    files += [ROOT / f for f in SCAN_FILES if (ROOT / f).is_file()]
    files += [p for p in _docs_tracked() if p.suffix in CODE_SUFFIXES and p.is_file()]
    return sorted({p for p in files
                   if p.relative_to(ROOT).as_posix() not in FILE_ALLOW_LIST})


def allow_listed() -> list[tuple[str, str, int]]:
    """(path, reason, files) for the allow-listed paths. A case folder is only counted by
    name; no file under ``data/bench_v1/CASE-V1-*`` is listed or opened."""
    rows: list[tuple[str, str, int]] = []
    for key, reason in ALLOW_LIST.items():
        if key.endswith("-"):
            n = sum(1 for d in os.scandir(BENCH) if d.is_dir() and d.name.startswith("CASE-V1-"))
            rows.append((f"{key}* (folders)", reason, n))
        elif key in BARE_DIRS:
            rows.append((key, reason, 0))
        elif (ROOT / key).is_dir():
            rows.append((key, reason, sum(len(f) for _, _, f in os.walk(ROOT / key))))
    rows += [(k, v, 1) for k, v in FILE_ALLOW_LIST.items()]
    return rows


def _area(path: Path) -> str:
    rel = path.relative_to(ROOT).as_posix()
    if rel.startswith("tests/"):
        return "tests"
    if rel.startswith("data/"):
        return "schema"
    if "prompt" in rel or rel.endswith("schemas.py") or rel.endswith("inputs/draft.py"):
        return "prompt"
    return "code"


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


# Glossary names that are context-dependent or double as English words or department ids:
# a blind word-boundary match on them would flag legitimate text, so the prose scan skips them.
SHARED_WITH_DEPARTMENTS = {"nhan_su", "tai_san"}
# The actor kind ``so`` is two letters and an English-looking token inside other words.
NEVER_SCANNED = SHARED_WITH_DEPARTMENTS | {"so"}
# Glossary names that are also English words: ``ten`` (column ``name``) is the number in prose.
ENGLISH_WORDS = {"ten"}


def vietnamese_names() -> set[str]:
    """Every ASCII Vietnamese identifier of the glossary that the English name replaces.

    Includes names that are context-dependent (``loai``, ``hang``) or look like English words
    (``ten``): the lock applies these to code, where each hit is a leftover. Rule rows and
    names a department id shares are left out."""
    from translation.vocab import RULE_CATEGORIES, load_glossary

    return {r.vi for r in load_glossary()
            if r.category not in RULE_CATEGORIES and r.vi != r.en
            and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", r.vi) and r.vi not in NEVER_SCANNED}


def blind_safe_names() -> set[str]:
    """The names ``identifier_map()`` (no filter) allows to replace blindly: one English
    meaning and one role across all rows. Safe to match as a bare word in prose."""
    from translation.vocab import identifier_map

    return {vi for vi in identifier_map() if vi in vietnamese_names() - ENGLISH_WORDS}


# Vietnamese parts of role, partner and employee codes (``KTT``, ``NCC-01``, ``NV-MUA``): whole
# uppercase tokens, so ``CACC``, ``SUP-01`` and ``EMP-01`` are not matched. The lock uses it.
# A token may follow a ``\\n``, ``\\t`` or ``\\r`` escape written in source (``"\\nKTT-01"``).
_AFTER = r"(?:(?<![A-Za-z0-9_])|(?<=\\[ntr]))"
CODE_PART_PATTERN = re.compile(
    _AFTER + r"(KTT|NCC|THU|KHO|MUA|NV|KH|TP|GD|DP|KT|MH)(?![A-Za-z0-9_])")

# Vietnamese abbreviations used as id prefixes in synthetic data (``HS-01``): whole tokens
# right before ``-`` and a digit or letter. English: CASE, ITEM, APR, PMT, SO, REQ, QUOTE,
# BUD, WB, OFFER, GRN, PO, ORD, BILL.
ID_PREFIX_PATTERN = re.compile(
    _AFTER + r"(HS|HH|PD|TT|CT|DB|DN|QT|NGS|VD|TM|PN|DM|DH|HD)(?=-[0-9A-Za-z])")


def name_pattern(names: set[str]) -> re.Pattern[str]:
    ordered = sorted(names, key=len, reverse=True)
    return re.compile(r"(?<![\w])(" + "|".join(map(re.escape, ordered)) + r")(?![\w])")


def code_strings() -> int:
    rows = []
    for path in scope_files():
        hits = _python_hits(path) if path.suffix == ".py" else _line_hits(path)
        rel = path.relative_to(ROOT).as_posix()
        rows += [(_area(path), rel, n, kind, text[:400]) for n, kind, text in hits]
    with (OUT / "code_strings.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["area", "file", "line", "kind", "text"])
        w.writerows(rows)
    return len(rows)


def identifiers() -> int:
    """Glossary names still spelled in the scope (code and tests; prose uses blind-safe names)."""
    from translation.vocab import RULE_CATEGORIES, load_glossary

    names = vietnamese_names()
    blind = blind_safe_names()
    texts = {p: p.read_text(encoding="utf-8") for p in scope_files()}
    rows = []
    seen: set[tuple[str, str]] = set()
    for r in load_glossary():
        if r.category in RULE_CATEGORIES or r.vi not in names or (r.category, r.vi) in seen:
            continue
        seen.add((r.category, r.vi))
        pattern = re.compile(rf"(?<![\w]){re.escape(r.vi)}(?![\w])")
        per_file = {p.relative_to(ROOT).as_posix(): len(pattern.findall(t))
                    for p, t in texts.items() if p.suffix != ".md" or r.vi in blind}
        used = {f: n for f, n in per_file.items() if n}
        code = sum(n for f, n in used.items() if not f.startswith("tests/"))
        tests = sum(n for f, n in used.items() if f.startswith("tests/"))
        files = ";".join(sorted(used))
        rows.append((r.category, r.vi, r.context, "yes" if r.vi in blind else "no",
                     code, tests, files))
    with (OUT / "identifiers.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["category", "identifier", "context", "blind_safe", "occurrences_code",
                    "occurrences_tests", "files"])
        w.writerows(rows)
    return len(rows)


def case_vocabulary() -> int:
    """The case-specific names, merged with the agreed English already in the file."""
    previous: dict[tuple[str, str], str] = {}
    old = OUT / "case_vocabulary.csv"
    if old.is_file():
        with old.open(newline="", encoding="utf-8") as f:
            previous = {(r["category"], r["name"]): r["en"] for r in csv.DictReader(f)}
    rows_cov = json.loads((BENCH / "coverage.json").read_text(encoding="utf-8"))["rows"]
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows_cov:
        case = BENCH / row["case_id"]
        if (case / "policy.json").is_file():
            policy = json.loads((case / "policy.json").read_text(encoding="utf-8"))
            for rule in policy.get("approval_rules", []):
                counts["approval_type"][str(rule.get("loai_pd", rule.get("approval_type")))] += 1
                for tier in rule.get("tiers", []):
                    counts["approver_role_code"][
                        str(tier.get("nguoi_duyet", tier.get("approver")))] += 1
            counts["cap"].update((policy.get("caps") or {}).keys())
            counts["tolerance"].update((policy.get("tolerances") or {}).keys())
        if (case / "roles.csv").is_file():
            with (case / "roles.csv").open(newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    counts["role_kind"][r.get("loai", r.get("kind", ""))] += 1
                    for value in (r.get("soan_bang", r.get("drafts")) or "").split("|"):
                        if value:
                            counts["drafts_table"][value] += 1
        for data in sorted((case / "data").glob("*.csv")):
            with data.open(newline="", encoding="utf-8") as f:
                header = next(csv.reader(f), [])
            counts["data_file"][data.stem] += 1
            counts["data_column"].update(f"{data.stem}.{c}" for c in header)
    found = {(cat, name): n for cat, c in counts.items() for name, n in c.items()}
    keys = sorted(set(found) | set(previous))
    with old.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["category", "name", "cases_using_it", "en"])
        w.writerows((cat, name, found.get((cat, name), 0), previous.get((cat, name), ""))
                    for cat, name in keys)
    return len(keys)


def allow_list_report() -> int:
    rows = allow_listed()
    with (OUT / "allow_listed.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["path", "reason", "files"])
        w.writerows(rows)
    return len(rows)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"code_strings={code_strings()} identifiers={identifiers()}"
          f" case_vocabulary={case_vocabulary()} allow_listed={allow_list_report()}")


if __name__ == "__main__":
    main()
