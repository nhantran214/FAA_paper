"""The data folder holds the four e-commerce industries and nothing else: the 96 test cases
of ``bench_v1`` and the development cases of ``bench_dev`` (new CASE-DEV cases)."""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BENCH_ROOT = REPO_ROOT / "data" / "bench_v1"
DEV_ROOT = REPO_ROOT / "data" / "bench_dev"
PAPER = {"retail", "distribution", "logistics", "software_it"}


def test_data_holds_only_paper_industry_cases() -> None:
    rows = json.loads((BENCH_ROOT / "coverage.json").read_text())["rows"]
    folders = {p.name for p in BENCH_ROOT.glob("CASE-*") if p.is_dir()}
    assert {r["industry"] for r in rows} == PAPER
    assert folders == {r["case_id"] for r in rows} and len(folders) == 96


def test_no_generator_files_remain() -> None:
    assert not (BENCH_ROOT / "tools").exists() and not (BENCH_ROOT / "fixtures").exists()
    assert not list(BENCH_ROOT.glob("CASE-*/assumptions.json"))
    assert not list(BENCH_ROOT.glob("CASE-*/critic.json"))
    assert sorted(p.name for p in (REPO_ROOT / "data").iterdir()) == [
        "bench_dev", "bench_v1", "evaluation"]


def test_the_dev_bench_holds_only_new_paper_industry_cases() -> None:
    rows = json.loads((DEV_ROOT / "coverage.json").read_text(encoding="utf-8"))["rows"]
    folders = {p.name for p in DEV_ROOT.iterdir() if p.is_dir() and p.name != "reference"}
    assert {r["industry"] for r in rows} <= PAPER
    assert folders == {r["case_id"] for r in rows}
    assert all(f.startswith("CASE-DEV-") for f in folders)
    assert not list(DEV_ROOT.glob("CASE-*/critic.json"))
    assert not list(DEV_ROOT.glob("CASE-*/review.json"))
    assert not list(DEV_ROOT.glob("CASE-*/assumptions.json"))
    # The informed drafter reads the axes beside the coverage list.
    assert (DEV_ROOT / "axes.json").read_bytes() == (BENCH_ROOT / "axes.json").read_bytes()
