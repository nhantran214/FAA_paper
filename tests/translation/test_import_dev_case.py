"""translation/import_dev_case.py: a generated development case into data/bench_dev, in English."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from translation import import_dev_case

REPO = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).parent / "fixtures" / "vi_case"
ROW = {"case_id": "CASE-DEV-0001", "industry": "ban_le", "department": "mua_hang",
       "process": "procure_to_pay", "situation_group": "normal", "situation_tag": "binh_thuong",
       "plausible": True, "note": "a judge's note"}


def _source(tmp_path: Path, name: str = "CASE-DEV-0001") -> Path:
    root = tmp_path / "FAA_data" / "bench_dev"
    case = root / name
    shutil.copytree(FIXTURE, case)
    meta = json.loads((case / "case.meta.json").read_text(encoding="utf-8"))
    meta.update(case_id=name, industry="ban_le")
    (case / "case.meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    for extra in ("critic.json", "review.json", "assumptions.json"):
        (case / extra).write_text("{}", encoding="utf-8")
    (root / "coverage.json").write_text(
        json.dumps({"version": "1.0", "rows": [dict(ROW, case_id=name)]}), encoding="utf-8")
    return case


def _dest(tmp_path: Path) -> Path:
    dest = tmp_path / "data" / "bench_dev"
    dest.mkdir(parents=True)
    (dest / "coverage.json").write_text('{"version": "1.0", "rows": []}\n', encoding="utf-8")
    shutil.copyfile(REPO / "data" / "bench_v1" / "axes.json", dest / "axes.json")
    return dest


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(root).as_posix().encode() + path.read_bytes())
    return digest.hexdigest()


def test_import_copies_migrates_and_adds_an_english_coverage_row(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, dest = _source(tmp_path), _dest(tmp_path)
    before = _tree_hash(source.parent)
    assert import_dev_case.main([str(source), "--dest", str(dest)]) == 0
    target = dest / "CASE-DEV-0001"
    assert not any((target / f).exists() for f in ("critic.json", "review.json", "assumptions.json"))
    assert json.loads((target / "case.meta.json").read_text(encoding="utf-8"))["industry"] == "retail"
    rows = json.loads((dest / "coverage.json").read_text(encoding="utf-8"))["rows"]
    axes = json.loads((dest / "axes.json").read_text(encoding="utf-8"))
    assert len(rows) == 1
    row = rows[0]
    assert (row["case_id"], row["industry"], row["process"], row["situation_group"]) == (
        "CASE-DEV-0001", "retail", "procure_to_pay", "normal")
    assert row["department"] in {d["id"] for d in axes["departments"]}
    tags = {t["id"] for g in axes["situation_groups"] for t in g["tags"]}
    assert row["situation_tag"] in tags and row["situation_tag"] != "binh_thuong"
    assert row["note"] == ""  # the judge's note is Vietnamese free text
    assert _tree_hash(source.parent) == before
    out = capsys.readouterr().out
    assert "imported=1" in out


def test_import_keeps_rows_in_id_order(tmp_path: Path) -> None:
    dest = _dest(tmp_path)
    second = _source(tmp_path / "b", "CASE-DEV-0002")
    first = _source(tmp_path / "a", "CASE-DEV-0001")
    assert import_dev_case.main([str(second), "--dest", str(dest)]) == 0
    assert import_dev_case.main([str(first), "--dest", str(dest)]) == 0
    rows = json.loads((dest / "coverage.json").read_text(encoding="utf-8"))["rows"]
    assert [r["case_id"] for r in rows] == ["CASE-DEV-0001", "CASE-DEV-0002"]


@pytest.mark.parametrize("name", ["CASE-V1-0001", "CASE-DEV-1", "CASE-X-0001"])
def test_import_refuses_a_case_that_is_not_a_dev_case(
    tmp_path: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    source, dest = _source(tmp_path, name), _dest(tmp_path)
    assert import_dev_case.main([str(source), "--dest", str(dest)]) == 2
    assert not (dest / name).exists()
    assert json.loads((dest / "coverage.json").read_text(encoding="utf-8"))["rows"] == []
    assert "refused" in capsys.readouterr().out


def test_import_refuses_an_existing_target(tmp_path: Path) -> None:
    source, dest = _source(tmp_path), _dest(tmp_path)
    (dest / "CASE-DEV-0001").mkdir()
    assert import_dev_case.main([str(source), "--dest", str(dest)]) == 2
    assert list((dest / "CASE-DEV-0001").iterdir()) == []


def test_import_refuses_a_case_missing_from_its_coverage(tmp_path: Path) -> None:
    source, dest = _source(tmp_path), _dest(tmp_path)
    (source.parent / "coverage.json").write_text('{"rows": []}', encoding="utf-8")
    assert import_dev_case.main([str(source), "--dest", str(dest)]) == 2
    assert not (dest / "CASE-DEV-0001").exists()


def test_import_refuses_a_destination_that_is_not_a_dev_bench(tmp_path: Path) -> None:
    source = _source(tmp_path)
    for name in ("bench_v1", "elsewhere"):
        dest = _dest(tmp_path / name)
        renamed = dest.with_name(name)
        dest.rename(renamed)
        assert import_dev_case.main([str(source), "--dest", str(renamed)]) == 2
        assert not (renamed / "CASE-DEV-0001").exists()


def test_import_refuses_a_link_or_a_mismatched_meta(tmp_path: Path) -> None:
    dest = _dest(tmp_path)
    real = _source(tmp_path / "real", "CASE-DEV-0007")
    link = real.parent / "CASE-DEV-0001"
    link.symlink_to(real, target_is_directory=True)
    rows = json.loads((real.parent / "coverage.json").read_text(encoding="utf-8"))["rows"]
    rows.append(dict(rows[0], case_id="CASE-DEV-0001"))
    (real.parent / "coverage.json").write_text(json.dumps({"rows": rows}), encoding="utf-8")
    assert import_dev_case.main([str(link), "--dest", str(dest)]) == 2
    other = _source(tmp_path / "meta")
    meta = json.loads((other / "case.meta.json").read_text(encoding="utf-8"))
    for change in ({"case_id": "CASE-V1-0001"}, {"industry": "van_tai"}):
        (other / "case.meta.json").write_text(json.dumps(dict(meta, **change)), encoding="utf-8")
        assert import_dev_case.main([str(other), "--dest", str(dest)]) == 2
    assert not (dest / "CASE-DEV-0001").exists()
