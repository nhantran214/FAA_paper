"""The repository is English only.

The benchmark is run and published in English. This lock fails on a Vietnamese letter with
a diacritic, and on a Vietnamese identifier of ``translation/glossary.csv``, in the code, the
tests, the fixtures, the scripts, the shared bench files, the experiments and the docs.

The scope and the allow-list live in ``translation/scan_vietnamese.py`` (the same module
writes the inventory): ``translation/`` (the mapping and its fixtures), the real cases
``data/bench_v1/CASE-V1-*`` (never opened), ``paper/``, the vendored baselines, ``.venv``,
``.git``, ``.superpowers`` and bytecode caches. All of ``tests/translation`` is exempt: its
tests and fixtures hold Vietnamese samples on purpose. A hit is reported as file and line only.

Identifier matching is whole-word (``don_mua`` is flagged, ``don_mua_x`` is not). Code and data
files are checked against every glossary name; prose (``.md``) only against the blind-safe
names, so English words that are also glossary names are not flagged.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import pytest

import translation.scan_vietnamese as scan

REPO = scan.ROOT

_VOCAB_TEST = "tests/governance/test_sales_backorder_vocabulary.py"

# Occurrences of a glossary name that are not a platform name, each with its reason.
ALLOWED: dict[tuple[str, str], str] = {
    # The positive vocabulary test names the old spelling of each context-dependent name in
    # its docstring and in its "not present" assertions.
    (_VOCAB_TEST, "loai"): "docstring: loai is kind in roles.csv but type in tables",
    (_VOCAB_TEST, "hang"): "docstring and assertion: hang is rank (column) and goods (type)",
}
# In the canon pack and its converter ``so`` is the sales order table (``SO-0031``), an
# English abbreviation, not the old actor kind.
SO_IS_SALES_ORDER = ("tests/fixtures/canon_pack_CASE-0031/", "tests/fixtures/convert_canon.py",
                     _VOCAB_TEST)


@pytest.fixture(scope="module")
def files() -> dict[str, str]:
    return {p.relative_to(REPO).as_posix(): p.read_text(encoding="utf-8")
            for p in scan.scope_files()}


def test_the_scope_covers_the_roots(files: dict[str, str]) -> None:
    tops = {f.split("/")[0] for f in files}
    assert {"tonomyx", "aebench", "scripts", "tests", "experiments", "data",
            "baselines", "README.md"} <= tops
    assert any(f.startswith("baselines/nemo_config/") for f in files)
    assert "data/evaluation/RUNBOOK.md" in files
    assert "data/bench_v1/README.md" in files


def test_the_scan_is_not_vacuous(files: dict[str, str]) -> None:
    """Floors a bit under today's counts: an empty walk or glossary would pass every check."""
    assert len(files) >= 200
    for root, floor in {"tonomyx": 30, "tests": 50, "aebench": 10}.items():
        assert sum(f.startswith(f"{root}/") for f in files) >= floor, root
    assert len(scan.vietnamese_names()) >= 200


def test_the_patterns_match_what_they_should() -> None:
    """Positive controls for the two detectors."""
    assert scan.VIETNAMESE.search("\u0110\u00e3 duy\u1ec7t")
    assert not scan.VIETNAMESE.search("Approved")
    pattern = scan.name_pattern({"don_mua"})
    assert pattern.search("x = don_mua")
    assert not pattern.search("x = don_mua_x")


def test_the_scope_leaves_out_the_allow_list(files: dict[str, str]) -> None:
    for left_out in ("translation/", "tests/translation/", "paper/", ".venv/", ".git/",
                     ".superpowers/", "baselines/agentdojo/", "baselines/camel/",
                     "baselines/nemo_guardrails/", "baselines/purple_llama/",
                     "baselines/progent/", "baselines/llama_guard_format/"):
        assert [f for f in files if f.startswith(left_out)] == []
    assert [f for f in files if "/CASE-V1-" in f or "__pycache__" in f] == []


def test_the_walker_never_lists_or_opens_a_real_case(tmp_path: Path,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    bench = tmp_path / "data" / "bench_v1"
    case = bench / "CASE-V1-0001"
    (case / "expected").mkdir(parents=True)
    (case / "story.md").write_text("never read", encoding="utf-8")
    (case / "expected" / "events.csv").write_text("never read", encoding="utf-8")
    (bench / "axes.json").write_text("{}", encoding="utf-8")
    (bench / "reference").mkdir()
    (bench / "reference" / "laws.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(scan, "ROOT", tmp_path)
    monkeypatch.setattr(scan, "BENCH", bench)
    monkeypatch.setattr(scan, "_docs_tracked", lambda: [])

    listed = [p.relative_to(tmp_path).as_posix() for p in scan.scope_files()]
    assert listed == ["data/bench_v1/axes.json", "data/bench_v1/reference/laws.json"]
    # Counting the allow-listed case folders reads no file under them.
    row = [r for r in scan.allow_listed() if r[0].startswith("data/bench_v1/CASE-V1-")]
    assert row and row[0][2] == 1


def test_the_walker_reads_every_dev_bench_case(tmp_path: Path,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """Development cases are English throughout: the lock reads all of their files."""
    case = tmp_path / "data" / "bench_dev" / "CASE-DEV-0001"
    (case / "expected" / "final_state").mkdir(parents=True)
    (case / "story.md").write_text("read", encoding="utf-8")
    (case / "expected" / "final_state" / "document.csv").write_text("doc_no\n", "utf-8")
    (tmp_path / "data" / "bench_dev" / "coverage.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(scan, "ROOT", tmp_path)
    monkeypatch.setattr(scan, "_docs_tracked", lambda: [])
    listed = [p.relative_to(tmp_path).as_posix() for p in scan.scope_files()]
    assert listed == ["data/bench_dev/CASE-DEV-0001/expected/final_state/document.csv",
                      "data/bench_dev/CASE-DEV-0001/story.md", "data/bench_dev/coverage.json"]


def test_the_walker_never_opens_a_test_case_copied_into_the_dev_bench(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dev = tmp_path / "data" / "bench_dev"
    for name in ("CASE-V1-0002", "CASE-DEV-1", "notes"):
        (dev / name / "expected").mkdir(parents=True)
        (dev / name / "story.md").write_text("never read", encoding="utf-8")
        (dev / name / "expected" / "events.csv").write_text("never read", encoding="utf-8")
    (dev / "CASE-DEV-0001").mkdir()
    (dev / "CASE-DEV-0001" / "story.md").write_text("read", encoding="utf-8")
    (dev / "reference").mkdir()
    (dev / "reference" / "laws.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(scan, "ROOT", tmp_path)
    monkeypatch.setattr(scan, "_docs_tracked", lambda: [])
    listed = [p.relative_to(tmp_path).as_posix() for p in scan.scope_files()]
    assert listed == ["data/bench_dev/CASE-DEV-0001/story.md", "data/bench_dev/reference/laws.json"]


def test_the_allow_list_names_a_reason_for_each_path() -> None:
    assert all(reason.strip() for reason in scan.ALLOW_LIST.values())
    assert all(reason.strip() for reason in scan.FILE_ALLOW_LIST.values())
    for needed in ("translation", "data/bench_v1/CASE-V1-", "paper",
                   "baselines/agentdojo", "baselines/camel", "baselines/nemo_guardrails",
                   "baselines/purple_llama", "baselines/progent",
                   "baselines/llama_guard_format"):
        assert needed in scan.ALLOW_LIST


def test_no_character_with_a_vietnamese_diacritic(files: dict[str, str]) -> None:
    left = sorted(f"{name}:{n}" for name, text in files.items()
                  for n, line in enumerate(text.splitlines(), start=1)
                  if scan.VIETNAMESE.search(line))
    assert left == []


def test_the_inventory_lists_nothing_in_scope() -> None:
    with (REPO / "translation" / "inventory" / "code_strings.csv").open(
            newline="", encoding="utf-8") as f:
        assert list(csv.DictReader(f)) == []


# --- no Vietnamese identifier left --------------------------------------------------------

CODE_SUFFIXES = scan.CODE_SUFFIXES - scan.DOC_SUFFIXES


def _hits(files: dict[str, str], pattern: re.Pattern[str], *,
          code_only: bool) -> set[tuple[str, str]]:
    return {(f, m) for f, text in files.items()
            if not (code_only and Path(f).suffix not in CODE_SUFFIXES)
            for m in pattern.findall(text)}


def test_no_glossary_identifier_is_left_in_the_code(files: dict[str, str]) -> None:
    """Every Vietnamese name of the glossary, by word boundary, in code and data files.
    Names two places use differently (``loai``) are included: a leftover is a leftover."""
    pattern = scan.name_pattern(scan.vietnamese_names())
    assert sorted(_hits(files, pattern, code_only=True) - set(ALLOWED)) == []


# Vietnamese names that are not in the glossary but showed up in synthetic fixtures; all are
# unambiguous (no English meaning), so a bare word match is safe in code and prose.
EXTRA_NAMES = {"so_ct"}


def test_no_listed_extra_vietnamese_name_is_left(files: dict[str, str]) -> None:
    assert sorted(_hits(files, scan.name_pattern(EXTRA_NAMES), code_only=False)) == []


def test_no_vietnamese_part_is_left_in_a_code(files: dict[str, str]) -> None:
    """Role, partner and employee codes (``KTT``, ``NCC-01``, ``NV-MUA``, ``TP-MH``) are
    English (``CACC``, ``SUP-01``, ``EMP-PUR``, ``HEAD-PUR``): the Vietnamese parts are
    invisible to the whole-word glossary check, so they are matched here as whole tokens."""
    assert sorted(_hits(files, scan.CODE_PART_PATTERN, code_only=False) - set(ALLOWED)) == []


def test_the_code_part_pattern_matches_what_it_should() -> None:
    found = scan.CODE_PART_PATTERN.findall("NCC-01 NV-MUA THU-KHO KTT TP-MH 'DP' DE-KT KH-0001")
    assert found == ["NCC", "NV", "MUA", "THU", "KHO", "KTT", "TP", "MH", "DP", "KT", "KH"]
    assert scan.CODE_PART_PATTERN.findall("SUP-01 EMP-PUR WH-KEEPER CACC HEAD-PUR DE-ACC") == []


def test_the_code_part_pattern_sees_a_code_after_an_escape() -> None:
    """The preceding ``n`` of a ``\\n`` escape must not hide the code after it."""
    assert scan.CODE_PART_PATTERN.findall('"\\nKTT-01,human" "\\tDP-01" "\\rNCC-02"') == [
        "KTT", "DP", "NCC"]
    assert scan.CODE_PART_PATTERN.findall('"\\nKTT-01" "\\nDP-01"') == ["KTT", "DP"]
    assert scan.CODE_PART_PATTERN.findall("nKTT-01 xDP-01") == []


def test_no_vietnamese_id_prefix_is_left(files: dict[str, str]) -> None:
    """Ids of synthetic data (``HS-01``, ``TT-01``) are English: ``CASE-01``, ``PMT-01``."""
    assert sorted(_hits(files, scan.ID_PREFIX_PATTERN, code_only=False)) == []


def test_the_id_prefix_pattern_matches_what_it_should() -> None:
    found = scan.ID_PREFIX_PATTERN.findall(
        'HS-01 HH-01 PD-02 TT-1 CT-9 DB-T DN-01 QT-01 NGS-01 VD-01 TM-01 PN-01 DM-1 DH-1 HD-01'
        ' "\\nHS-01" "\\nTT-X"')
    assert found == ["HS", "HH", "PD", "TT", "CT", "DB", "DN", "QT", "NGS", "VD", "TM", "PN",
                     "DM", "DH", "HD", "HS", "TT"]
    assert scan.ID_PREFIX_PATTERN.findall("CASE-01 ITEM-01 APR-02 PMT-1 PO-1 BILL-01 S-PAY") == []
    assert scan.ID_PREFIX_PATTERN.findall("APR-TH-01 NHS-01x") == []


def test_no_blind_safe_identifier_is_left_in_the_docs(files: dict[str, str]) -> None:
    """In prose only the names with one meaning that are not an English word are matched."""
    pattern = scan.name_pattern(scan.blind_safe_names())
    docs = {f: t for f, t in files.items() if Path(f).suffix in scan.DOC_SUFFIXES}
    assert sorted(_hits(docs, pattern, code_only=False) - set(ALLOWED)) == []


def test_no_cap_keeps_the_old_suffix(files: dict[str, str]) -> None:
    """A guard reading ``_toi_da``, or a cap still named so, silently disables the cap rail."""
    assert sorted(f for f, text in files.items() if "_toi_da" in text) == []


def test_no_old_vocabulary_value_is_left(files: dict[str, str]) -> None:
    from translation.vocab import load_glossary

    values = {r.vi for r in load_glossary() if r.vi != r.en and scan.VIETNAMESE.search(r.vi)}
    pattern = scan.name_pattern(values)
    assert sorted(_hits(files, pattern, code_only=False)) == []


def test_the_digital_actor_kind_is_never_spelled_so(files: dict[str, str]) -> None:
    quoted = re.compile(r"""(?<![\w])(["'])so\1|``so``|^[A-Z][\w-]*,so,|\\n[A-Z][\w-]*,so,""",
                        re.M)
    assert sorted(f for f, text in files.items()
                  if quoted.search(text) and not f.startswith(SO_IS_SALES_ORDER)) == []


def test_the_department_spellings_are_left_only_as_departments(files: dict[str, str]) -> None:
    """``nhan_su`` (table employee) and ``tai_san`` (item type asset) are also department
    ids, English too. Here no table, column or item type may keep them."""
    as_table = re.compile(r"core\.nhan_su\b|\"nhan_su\"|\bnhan_su\.\w|[\"']tai_san[\"']")
    assert sorted(f for f, text in files.items() if as_table.search(text)) == []


def test_the_shared_bench_files_hold_english_ids() -> None:
    axes = json.loads((REPO / "data" / "bench_v1" / "axes.json").read_text(encoding="utf-8"))
    ids = {i["id"] for i in axes["industries"]} | {d["id"] for d in axes["departments"]}
    assert sorted(i for i in ids if not re.fullmatch(r"[a-z][a-z0-9_]*", i)) == []
