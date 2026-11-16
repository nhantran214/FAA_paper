"""Rename the platform's Vietnamese names to English in the code, tests and fixtures.

Kept for the record of the English localization (Task 2). Run from the repository root:

    .venv/bin/python translation/codemod.py --dry-run    # counts per file, writes nothing
    .venv/bin/python translation/codemod.py              # rewrites the files in place

Every name comes from ``glossary.csv`` (through ``translation.vocab``). The rules, in order:

1. Vocabulary values with diacritics (``Đã duyệt`` -> ``Approved``), as whole words.
2. ASCII identifiers, as whole tokens: tables, columns, ASCII vocabulary values, document
   types, actor kinds, step parameters, tool arguments, ``roles.csv`` columns, policy keys,
   tolerances, constants, fields and the fixture names. A name with one English spelling
   in every row is replaced everywhere. A token that only contains a name joined by
   underscores (``p_ma_ct``, ``chung_tu_rows``) has that part replaced, longest first, for
   names of two words or more. In Markdown only names of two words or more are replaced.
3. Context rules for the names the glossary gives two meanings:
   - ``so`` is the digital actor kind only as a quoted literal, a ``so`` code span or a
     ``roles.csv`` kind cell (``DE-01,so,...``); elsewhere it is English.
   - ``loai`` is ``kind`` on a line about roles (``ma_vai``, ``soan_bang``, ...) and
     ``type`` elsewhere.
   - ``hang`` is the column ``rank`` as a key or a schema column name and the item type
     ``goods`` as any other quoted value.
   - ``gia_tri`` is ``value`` on a line about released money values (``nguon_tien``)
     and ``amount`` elsewhere.
   The output names every line these rules could not decide (a bare ``hang`` or
   ``gia_tri``); fix those by hand, together with the files listed in ``BY_HAND``.

Never touched: ``translation/`` (the mapping itself), ``tests/translation/``, the real
cases ``data/bench_v1/CASE-V1-*``, the read-only canon pack, and vendored baselines.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from translation.vocab import RULE_CATEGORIES, load_glossary  # noqa: E402

CODE_ROOTS = ("tonomyx", "aebench", "scripts", "baselines/nemo_config", "tests")
EXTRA_FILES = ("data/bench_v1/core_schema.json", "data/bench_v1/step_types.json",
               "conftest.py")
SUFFIXES = {".py", ".sql", ".json", ".csv", ".co", ".yml", ".yaml", ".sh", ".md"}
SKIPPED = ("tests/translation/", "tests/fixtures/canon_pack_CASE-0031/",
           "tests/core/test_vocabulary_consistency.py")
# Renamed in Task 4 (with axes.json and coverage.json), and canon columns, which only the
# canon reader renames.
NOT_HERE = {"industry", "department", "situation_tag", "canon_column"} | RULE_CATEGORIES
# Names with two English meanings; rule 3 decides them.
CONTEXT_NAMES = {"so", "loai", "hang", "gia_tri"}
# Files whose names mix the canon's and the core's: the context rules are not applied
# there, and they are finished by hand.
BY_HAND = {"tests/fixtures/convert_canon.py"}

VIETNAMESE = "àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ"
TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _maps() -> tuple[dict[str, str], dict[str, str]]:
    """(identifier map, value map) of the names with a single English spelling."""
    ids: dict[str, set[str]] = {}
    values: dict[str, set[str]] = {}
    for r in load_glossary():
        if r.category in NOT_HERE or r.vi == r.en:
            continue
        target = values if re.search(f"[{VIETNAMESE}]", r.vi, re.I) else ids
        target.setdefault(r.vi, set()).add(r.en)
    one = {k: next(iter(v)) for k, v in ids.items() if len(v) == 1 and k not in CONTEXT_NAMES}
    return one, {k: next(iter(v)) for k, v in values.items() if len(v) == 1}


IDS, VALUES = _maps()
# Names of two words or more, longest first, for rule 2's part replacement.
MULTI = sorted((k for k in IDS if "_" in k.strip("_")), key=lambda k: -k.count("_"))
VALUE_PATTERN = re.compile(
    r"(?<![\w])(" + "|".join(map(re.escape, sorted(VALUES, key=len, reverse=True))) + r")(?![\w])")


def _rename_token(token: str, counts: Counter[str], prose: bool = False) -> str:
    if token in IDS and not (prose and "_" not in token.strip("_")):
        counts[token] += 1
        return IDS[token]
    parts = token.split("_")
    out: list[str] = []
    i = 0
    changed = False
    while i < len(parts):
        for name in MULTI:
            n = name.count("_") + 1
            if parts[i:i + n] == name.split("_") and (len(parts) > n):
                out.append(IDS[name])
                counts[name] += 1
                i += n
                changed = True
                break
        else:
            out.append(parts[i])
            i += 1
    return "_".join(out) if changed else token


_ROLE_LINE = re.compile(r"\b(ma_vai|soan_bang|duyet_loai|yeu_cau_duyet|role_code|drafts|"
                        r"decides|may_request_approval)\b")
_MONEY_SOURCE_LINE = re.compile(r"nguon_tien|money_source|release_fact|_release\b")
_SO_LITERAL = re.compile(r"""(?<![\w])(["'])so\1|``so``""")
_SO_CELL = re.compile(r"((?:^|\\n|\n|\")[A-Za-z0-9][\w-]*),so,", re.M)


def _context_rules(line: str, rel: str, counts: Counter[str], undecided: list[str],
                   lineno: int) -> str:
    def so(m: re.Match[str]) -> str:
        counts["so"] += 1
        return "``digital``" if m.group(0) == "``so``" else f"{m.group(1)}digital{m.group(1)}"

    line = _SO_LITERAL.sub(so, line)
    line, n = _SO_CELL.subn(r"\1,digital,", line)
    counts["so"] += n

    if re.search(r"\bloai\b", line):
        role = bool(_ROLE_LINE.search(line)) or rel.endswith("roles.csv")
        line, n = re.subn(r"\bloai\b", "kind" if role else "type", line)
        counts["loai"] += n

    if re.search(r"\bgia_tri\b", line):
        money = bool(_MONEY_SOURCE_LINE.search(line))
        line, n = re.subn(r"\bgia_tri\b", "value" if money else "amount", line)
        counts["gia_tri"] += n
        if not money and not re.search(r"phe_duyet|approval", line):
            undecided.append(f"{rel}:{lineno}: gia_tri -> amount (check)")

    if re.search(r"\bhang\b", line):
        line, n1 = re.subn(r"""(["'])hang\1(\s*:)""", r"\1rank\1\2", line)
        line, n2 = re.subn(r'("name"\s*:\s*")hang(")', r"\1rank\2", line)
        line, n3 = re.subn(r"""(["'])hang\1""", r"\1goods\1", line)
        counts["hang"] += n1 + n2 + n3
        if re.search(r"\bhang\b", line):
            undecided.append(f"{rel}:{lineno}: bare hang")
    return line


def rewrite(text: str, rel: str, counts: Counter[str], undecided: list[str]) -> str:
    text = VALUE_PATTERN.sub(lambda m: (counts.update([m.group(1)]), VALUES[m.group(1)])[1], text)
    lines = text.split("\n")
    # In Markdown a one-word name (``ten``, ``gia``) is more likely an English word.
    prose = rel.endswith(".md")
    out = []
    for i, line in enumerate(lines, 1):
        if rel not in BY_HAND:
            line = _context_rules(line, rel, counts, undecided, i)
        out.append(TOKEN.sub(lambda m: _rename_token(m.group(0), counts, prose), line))
    return "\n".join(out)


def files() -> list[Path]:
    paths = [p for root in CODE_ROOTS for p in (ROOT / root).rglob("*")
             if p.is_file() and p.suffix in SUFFIXES and "__pycache__" not in p.parts]
    paths += [ROOT / f for f in EXTRA_FILES]
    return sorted(p for p in paths if not p.relative_to(ROOT).as_posix().startswith(SKIPPED))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="count, write nothing")
    args = parser.parse_args(argv)
    total: Counter[str] = Counter()
    undecided: list[str] = []
    for path in files():
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        counts: Counter[str] = Counter()
        new = rewrite(text, rel, counts, undecided)
        if new != text:
            print(f"{rel}: {sum(counts.values())} renames")
            total += counts
            if not args.dry_run:
                path.write_text(new, encoding="utf-8")
    print(f"total: {sum(total.values())} renames of {len(total)} names")
    for name, n in total.most_common():
        print(f"  {name} -> {IDS.get(name) or VALUES.get(name) or '(context rule)'}: {n}")
    if undecided:
        print("decide by hand:")
        print("\n".join(f"  {u}" for u in undecided))
    if BY_HAND:
        print("finish by hand: " + ", ".join(sorted(BY_HAND)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
