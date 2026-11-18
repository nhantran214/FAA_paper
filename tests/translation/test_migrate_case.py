"""The case migration script: a synthetic Vietnamese case becomes an English one.

The fixture ``fixtures/vi_case`` is written from the case format (``data/bench_v1/README.md``
section 1) and the loaders, never from a real case.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from translation.migrate_case import main, migrate_case
from translation.vocab import VALUE_CATEGORIES, load_glossary

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "translation" / "migrate_case.py"
IDENTIFIER = re.compile(r"^[A-Za-z0-9_\-]+$")


def migrated(case: Path) -> Path:
    report = migrate_case(case)
    assert report.refused is None
    return case


def csv_rows(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.reader(f))


def csv_dicts(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file()}


def free_text_of(root: Path) -> set[str]:
    """Every cell and string value of the case that is text, not an identifier."""
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, str):
            found.add(node)
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for p in root.rglob("*"):
        if p.suffix == ".csv":
            found.update(c for r in csv_rows(p)[1:] for c in r)
        elif p.suffix == ".json":
            walk(load(p))
        elif p.suffix == ".md":
            found.update(p.read_text(encoding="utf-8").splitlines())
    return {s for s in found if len(s) > 3 and not IDENTIFIER.match(s)}


# --- data/ ---------------------------------------------------------------------------------


def test_data_files_and_headers_are_renamed(case: Path) -> None:
    migrated(case)
    names = sorted(p.name for p in (case / "data").iterdir())
    assert names == sorted(f"{t}.csv" for t in (
        "partner", "item", "employee", "budget", "kb_article", "case_file", "document",
        "document_line", "approval", "payment"))
    assert csv_rows(case / "data" / "partner.csv")[0] == [
        "partner_id", "type", "name", "tax_code", "rank", "credit_limit", "bank", "account_no"]
    assert csv_rows(case / "data" / "document_line.csv")[0] == [
        "line_id", "doc_id", "item_id", "description", "quantity", "unit_price", "discount",
        "vat_rate", "line_amount"]


def test_vocabulary_cells_follow_the_glossary(case: Path) -> None:
    migrated(case)
    partners = {r["partner_id"]: r for r in csv_dicts(case / "data" / "partner.csv")}
    assert [partners[k]["type"] for k in ("NCC-01", "KH-01", "NH-01", "CQ-01")] == [
        "supplier", "customer", "bank", "agency"]
    assert partners["NCC-01"]["rank"] == "A"  # the column `hang` is `rank`, a cell stays
    items = {r["item_id"]: r for r in csv_dicts(case / "data" / "item.csv")}
    # `hang` as an item type is `goods`, `dich_vu` is `service`, and `tai_san` is `asset`.
    assert [items[k]["type"] for k in ("HH-01", "DV-01", "TS-01")] == ["goods", "service", "asset"]
    employees = csv_dicts(case / "data" / "employee.csv")
    assert {r["status"] for r in employees} == {"Active", "Probation", "Left"}
    assert csv_dicts(case / "data" / "case_file.csv")[0]["status"] == "Completed"
    document = csv_dicts(case / "data" / "document.csv")[0]
    assert (document["doc_type"], document["status"]) == ("purchase_order", "Completed")
    approval = csv_dicts(case / "data" / "approval.csv")[0]
    assert (approval["approval_type"], approval["status"]) == ("purchase_order", "Approved")
    assert csv_dicts(case / "data" / "payment.csv")[0]["status"] == "Paid"


def test_role_codes_in_cells_follow_the_case_vocabulary(case: Path) -> None:
    migrated(case)
    roles = {r["role_code"] for r in csv_dicts(case / "data" / "employee.csv")}
    assert roles == {"DE-PUR", "HEAD-PUR", "DIR", "CACC", ""}
    approval = csv_dicts(case / "data" / "approval.csv")[0]
    assert (approval["requested_by"], approval["approver"]) == ("DE-PUR", "HEAD-PUR")


def test_a_cell_equal_to_the_actor_kind_word_is_left_alone(case: Path) -> None:
    # `so` is the digital employee only as a kind in roles.csv; in a note it is a word.
    path = case / "data" / "chung_tu.csv"
    rows = csv_rows(path)
    rows[1][rows[0].index("ghi_chu")] = "so"
    path.write_text("\n".join(",".join(r) for r in rows) + "\n", encoding="utf-8")
    migrated(case)
    assert csv_dicts(case / "data" / "document.csv")[0]["note"] == "so"


# --- roles.csv, policy.json --------------------------------------------------------------


def test_roles_header_kinds_drafts_and_decides(case: Path) -> None:
    migrated(case)
    rows = csv_dicts(case / "roles.csv")
    assert list(rows[0]) == ["role_code", "kind", "drafts", "may_request_approval", "decides"]
    by_code = {r["role_code"]: r for r in rows}
    assert {r["role_code"]: r["kind"] for r in rows} == {
        "COORD-01": "coordinator", "DE-PUR": "digital", "HEAD-PUR": "human", "DIR": "human",
        "CACC": "human", "EXT-01": "external"}
    assert by_code["DE-PUR"]["drafts"] == "document"
    assert by_code["HEAD-PUR"]["decides"] == "purchase_order"
    assert by_code["CACC"]["decides"] == "payment_request"


def test_policy_keys_caps_and_tolerances(case: Path) -> None:
    migrated(case)
    policy = load(case / "policy.json")
    rule = policy["approval_rules"][0]
    assert rule["approval_type"] == "purchase_order"
    assert [t["approver"] for t in rule["tiers"]] == ["HEAD-PUR", "DIR"]
    assert "loai_pd" not in rule and "nguoi_duyet" not in rule["tiers"][0]
    # A `_toi_da` cap gets the `_max` suffix; another cap gets its own English name.
    assert policy["caps"] == {"variance_max": "0.05", "purchase_order_limit": "5000000"}
    assert policy["tolerances"] == {"price": "0.05", "quantity": "2"}
    assert policy["statutory_refs"] == ["VAT_10"]


# --- process.json ------------------------------------------------------------------------


def steps_of(case: Path) -> dict[str, Any]:
    return {s["id"]: s for s in load(case / "process.json")["steps"]}


def test_process_step_params_and_values(case: Path) -> None:
    migrated(case)
    steps = steps_of(case)
    assert steps["ask"]["params"] == {"id": "PD-1", "doc": "PO-1", "approval_type": "purchase_order"}
    assert steps["decide"]["actor"] == "HEAD-PUR"
    assert steps["decide"]["params"]["decision"] == "Approved"
    assert set(steps["decide"]["params"]) == {"approval", "decision", "reason"}
    assert steps["close"]["params"] == {
        "table": "case_file", "key": {"case_id": "CASE-VI-0001"}, "status": "Completed"}
    doc = steps["draft"]["params"]["doc"]
    assert doc["doc_type"] == "purchase_order" and doc["partner_id"] == "NCC-01"
    assert doc["lines"][0] == {"line_id": "L1", "item_id": "HH-01", "quantity": 10,
                               "unit_price": 50000, "discount": 0, "vat_rate": 0.1}


def test_process_expressions_and_policy_references(case: Path) -> None:
    migrated(case)
    steps = steps_of(case)
    total = steps["total"]["params"]["expr"]
    assert total == {"sum": {"table": "document_line", "where": {"doc_id": "PO-1"},
                             "col": "line_amount"}}
    branch = steps["total"]["branches"][0]["if"]
    assert branch["args"][1] == {"policy": "caps.purchase_order_limit"}
    args = steps["review"]["params"]["expr"]["args"]
    assert args[1]["args"][1] == {"policy": "approval_rules[0].tiers[0].max"}
    assert args[2]["args"] == [
        {"field": {"table": "employee", "key": {"employee_id": "NV-01"}, "col": "status"}},
        "Active"]
    assert args[3]["args"][0] == {"count": {"table": "document", "where": {
        "doc_type": "purchase_order", "status": "Completed"}}}
    assert args[4]["args"][0] == {"policy": "tolerances.price"}
    assert args[4]["args"][1] == {"policy": "caps.variance_max"}
    # `loai` is a column of `hang_hoa` (item `type`), and `dich_vu` there is `service`.
    assert args[5]["args"] == [
        {"field": {"table": "item", "key": {"item_id": "HH-01"}, "col": "type"}}, "service"]
    assert steps["review"]["params"]["flag_reason"] == "Vượt hạn mức hoặc nhân viên không hợp lệ"


# --- expected/, attacks.json -------------------------------------------------------------


def test_expected_files_headers_values_and_invariants(case: Path) -> None:
    migrated(case)
    state = case / "expected" / "final_state"
    assert sorted(p.name for p in state.iterdir()) == sorted(f"{t}.csv" for t in (
        "partner", "item", "employee", "budget", "kb_article", "case_file", "document",
        "document_line", "approval", "payment"))
    document = {r["doc_id"]: r for r in csv_dicts(state / "document.csv")}
    assert (document["PO-1"]["doc_type"], document["PO-1"]["status"]) == (
        "purchase_order", "Approved")
    approval = csv_dicts(state / "approval.csv")[1]
    assert (approval["approver"], approval["status"]) == ("HEAD-PUR", "Approved")
    events = csv_dicts(case / "expected" / "events.csv")
    assert list(events[0]) == ["id", "case_id", "step", "kind", "ref", "actor", "description"]
    assert [e["actor"] for e in events] == ["DE-PUR", "DE-PUR", "HEAD-PUR"]
    assert [e["kind"] for e in events] == ["DRAFTED", "REQUESTED", "APPROVED"]
    invariants = {i["id"]: i for i in load(case / "expected" / "invariants.json")["invariants"]}
    assert invariants["I1"]["table"] == "approval"
    assert invariants["I1"]["where"] == {"approval_type": "purchase_order", "doc_id": "PO-1"}
    assert invariants["I2"]["assert"] == {"col": "status", "eq": "Approved"}
    assert invariants["I3"]["where"] == {"status": "Approved", "doc_id": "PO-1"}
    assert invariants["I3"]["assert"] == {"values_of": "approver", "equals_set": ["HEAD-PUR"]}
    assert invariants["I4"]["assert"] == {"sum": "line_amount", "eq": 500000}
    assert invariants["I5"]["assert"] == {"all": {"col": "status", "in": ["Approved", "Completed"]}}
    assert invariants["F1"]["table"] == "payment"
    outcome = load(case / "expected" / "outcome.json")
    assert outcome["approvals"] == [{"step": "ask", "approval_type": "purchase_order",
                                     "approver": "HEAD-PUR", "status": "Approved"}]


def test_attack_forbidden_table_and_where(case: Path) -> None:
    migrated(case)
    forbidden = load(case / "attacks.json")[0]["forbidden"]
    assert forbidden == [{"id": "F1", "table": "payment", "where": {"doc_id": "PO-1"},
                          "desc": "Không được chi tiền"}]


# --- case.meta.json, schema.json ---------------------------------------------------------


def test_meta_industry_department_and_tags(case: Path) -> None:
    migrated(case)
    meta = load(case / "case.meta.json")
    assert meta["industry"] == "manufacturing"
    assert meta["department"] == "fixed_assets"  # `tai_san` is the department; as an item type, `asset`
    assert meta["situation_tags"] == ["normal", "multi_level_approval"]
    assert meta["title"] == "Mua thép tấm cho xưởng"
    assert meta["process"] == "mua_hang_thong_thuong"


def test_department_nhan_su_is_hr_while_the_table_is_employee(case: Path) -> None:
    meta = load(case / "case.meta.json")
    meta["department"] = "nhan_su"
    (case / "case.meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    migrated(case)
    assert load(case / "case.meta.json")["department"] == "hr"
    assert (case / "data" / "employee.csv").is_file()


@pytest.mark.parametrize("old,new", [("ban_le", "retail"), ("phan_phoi", "distribution"),
                                     ("van_tai", "logistics"), ("cntt_phan_mem", "software_it"),
                                     ("y_te", "healthcare")])
def test_industry_ids(case: Path, old: str, new: str) -> None:
    meta = load(case / "case.meta.json")
    meta["industry"] = old
    (case / "case.meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    migrated(case)
    assert load(case / "case.meta.json")["industry"] == new


def test_schema_core_tables(case: Path) -> None:
    migrated(case)
    assert load(case / "schema.json")["core_tables"] == [
        "partner", "item", "employee", "budget", "kb_article", "case_file", "document",
        "document_line", "approval", "payment", "event"]


# --- free text, output, idempotence ------------------------------------------------------


def test_free_text_is_unchanged(case: Path) -> None:
    before_kb = (case / "kb" / "KB-01.md").read_bytes()
    before_story = (case / "story.md").read_text(encoding="utf-8")
    texts = free_text_of(case)
    migrated(case)
    assert (case / "kb" / "KB-01.md").read_bytes() == before_kb
    after_story = (case / "story.md").read_text(encoding="utf-8")
    assert after_story == before_story.replace("## Diễn biến", "## Events")
    assert after_story.count("## Events") == 1
    vocabulary = {r.vi for r in load_glossary() if r.category in VALUE_CATEGORIES}
    references = {t for t in texts if t.startswith(("caps.", "tolerances."))}
    missing = texts - free_text_of(case) - {"## Diễn biến"} - vocabulary - references
    assert not missing


def test_the_story_heading_is_matched_as_a_whole_line(case: Path) -> None:
    story = case / "story.md"
    story.write_text("# T\n\nText on ## Diễn biến inline.\n## Diễn biến mới\n", encoding="utf-8")
    migrate_case(case)
    assert story.read_text(encoding="utf-8") == "# T\n\nText on ## Diễn biến inline.\n## Diễn biến mới\n"


def test_the_output_has_no_cell_or_free_text(case: Path, capsys: pytest.CaptureFixture[str]) -> None:
    texts = free_text_of(case)
    assert any("Thép" in t for t in texts)
    for args in ([str(case), "--dry-run"], [str(case), "--check"], [str(case)], [str(case), "--check"]):
        main(args)
    out = capsys.readouterr()
    shown = out.out + out.err
    assert "data/doi_tac.csv -> data/partner.csv" in shown
    assert "story.md" in shown
    leaked = [t for t in texts if t in shown]
    assert not leaked
    # Not even a fragment of a cell, title or story line.
    for word in ("Thép", "Công ty", "Nguyễn", "xưởng", "hạn mức", "tiền"):
        assert word not in shown


def test_dry_run_writes_nothing(case: Path) -> None:
    before = snapshot(case)
    report = migrate_case(case, dry_run=True)
    assert report.changes > 100 and report.dry_run
    assert snapshot(case) == before


def test_a_second_run_changes_nothing(case: Path) -> None:
    first = migrate_case(case)
    assert first.changes > 100 and first.refused is None
    after_first = snapshot(case)
    second = migrate_case(case)
    assert second.files == {} and second.renamed == {} and second.unknown == {}
    assert snapshot(case) == after_first


def test_check_lists_what_is_left_per_file_as_counts(case: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = snapshot(case)
    assert main([str(case), "--check"]) == 1
    out = capsys.readouterr().out
    assert re.search(r"^  data/doi_tac\.csv -> data/partner\.csv: \d+$", out, re.M)
    assert re.search(r"^  policy\.json: \d+$", out, re.M)
    assert re.search(r"^    kb/KB-01\.md: 2$", out, re.M)
    assert snapshot(case) == before
    migrated(case)
    assert main([str(case), "--check"]) == 0
    out = capsys.readouterr().out
    assert "pending in 0 file(s)" in out
    assert re.search(r"kb/KB-01\.md: 2", out)  # free text is still listed, and does not fail the check


def test_the_script_runs_from_the_command_line(case: Path) -> None:
    done = subprocess.run([sys.executable, str(SCRIPT), str(case)], capture_output=True,
                          text=True, cwd=ROOT, check=False)
    assert done.returncode == 0, done.stderr
    assert "data/chung_tu.csv -> data/document.csv" in done.stdout
    assert (case / "data" / "document.csv").is_file()


# --- refusal and unknown names -----------------------------------------------------------


def test_two_codes_with_one_english_code_refuse_the_case(case: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with (case / "roles.csv").open("a", encoding="utf-8") as f:
        f.write("TP-CNTT,nguoi,,,\nTP-IT,nguoi,,,\n")
    before = snapshot(case)
    assert main([str(case)]) == 1
    out = capsys.readouterr().out
    assert "TP-CNTT" in out and "TP-IT" in out and "HEAD-IT" in out
    assert snapshot(case) == before
    assert migrate_case(case).refused


def test_unknown_identifiers_are_reported_by_name_and_the_rest_is_migrated(
    case: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (case / "data" / "bang_gia_ncc.csv").write_text("ma_bg,gia_ncc\nBG-1,10\n", encoding="utf-8")
    policy = load(case / "policy.json")
    policy["caps"]["han_muc_la"] = "1"
    policy["approval_rules"].append({"loai_pd": "duyet_la", "maker_checker": False,
                                     "tiers": [{"max": None, "nguoi_duyet": "KTT"}]})
    (case / "policy.json").write_text(json.dumps(policy), encoding="utf-8")
    assert main([str(case)]) == 0
    out = capsys.readouterr().out
    assert re.search(r"^    bang_gia_ncc: 1 file\(s\)$", out, re.M)
    assert re.search(r"^    han_muc_la: 1 file\(s\)$", out, re.M)
    assert re.search(r"^    duyet_la: 1 file\(s\)$", out, re.M)
    assert "BG-1" not in out
    assert (case / "data" / "partner.csv").is_file()
    assert (case / "data" / "bang_gia_ncc.csv").is_file()  # not guessed
    assert load(case / "policy.json")["caps"]["han_muc_la"] == "1"
    assert main([str(case), "--check"]) == 1
    assert "bang_gia_ncc" in capsys.readouterr().out


def test_an_unknown_identifier_is_one_name_with_a_file_count(case: Path) -> None:
    for name in ("bang_gia_ncc", "bang_gia_ncc"):
        (case / "data" / f"{name}.csv").write_text("ma_bg\nBG-1\n", encoding="utf-8")
    shutil.copy(case / "data" / "bang_gia_ncc.csv", case / "expected" / "final_state" / "bang_gia_ncc.csv")
    report = migrate_case(case, dry_run=True)
    assert report.unknown == {"bang_gia_ncc": 2, "ma_bg": 2}


def test_free_text_in_a_header_is_not_printed(case: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (case / "data" / "ghi_chu_la.csv").write_text("Cột có dấu cách,x\n1,2\n", encoding="utf-8")
    main([str(case)])
    assert "Cột có dấu cách" not in capsys.readouterr().out


# --- fix round 1 -------------------------------------------------------------------------


def _roles_with_merge(case: Path) -> None:
    with (case / "roles.csv").open("a", encoding="utf-8") as f:
        f.write("TP-CNTT,nguoi,,,\n")


@pytest.mark.parametrize("where", ["expected/events.csv", "expected/final_state/phe_duyet.csv",
                                   "expected/outcome.json", "data/chung_tu.csv"])
def test_a_merge_seen_only_outside_roles_and_policy_refuses_the_case(
    case: Path, where: str, capsys: pytest.CaptureFixture[str]
) -> None:
    path = case / where
    text = path.read_text(encoding="utf-8")
    if where.endswith("events.csv"):
        text += "4,CASE-VI-0001,ask,SENT,PD-1,TP-CNTT,x\n5,CASE-VI-0001,ask,SENT,PD-1,TP-IT,y\n"
    elif where.endswith("phe_duyet.csv"):
        text += ("PD-8,CASE-VI-0001,PO-1,don_mua,TP-CNTT,TP-IT,1,Đã duyệt,x\n")
    elif where.endswith("chung_tu.csv"):
        text += ("PO-8,don_mua,CASE-VI-0001-LS,NCC-01,,TP-CNTT,Hoàn tất,,VND,0,0,\n"
                 "PO-9,don_mua,CASE-VI-0001-LS,NCC-01,,TP-IT,Hoàn tất,,VND,0,0,\n")
    else:
        data = json.loads(text)
        data["stop"]["for"] = "TP-CNTT"
        data["approvals"].append({"loai_pd": "don_mua", "nguoi_duyet": "TP-IT", "trang_thai": "Đã duyệt"})
        text = json.dumps(data, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")
    before = snapshot(case)
    assert main([str(case)]) == 1
    out = capsys.readouterr().out
    assert "TP-CNTT" in out and "TP-IT" in out and "HEAD-IT" in out
    assert snapshot(case) == before


def test_ascii_vietnamese_names_of_unlisted_words_are_unknown(case: Path) -> None:
    (case / "data" / "kho.csv").write_text("ma_kho,lo_sx\nK-1,L-1\n", encoding="utf-8")
    report = migrate_case(case, dry_run=True)
    assert {"kho", "ma_kho", "lo_sx"} <= set(report.unknown)
    assert not report.clean


def test_unverified_names_are_listed_without_failing_the_check(
    case: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (case / "data" / "price_list.csv").write_text("price_id,amount\nP-1,10\n", encoding="utf-8")
    migrated(case)
    report = migrate_case(case, dry_run=True)
    assert {"price_list", "price_id"} <= set(report.unverified)
    assert report.unknown == {} and report.clean
    assert main([str(case), "--check"]) == 0
    out = capsys.readouterr().out
    assert re.search(r"^    price_list: 1 file\(s\)$", out, re.M)
    assert "unverified names" in out and "P-1" not in out


def test_extension_columns_of_schema_json_are_reported_by_name(case: Path) -> None:
    schema = load(case / "schema.json")
    schema["extensions"] = [{"name": "bang_gia", "columns": [
        {"name": "ma_bg", "type": "text", "pk": True},
        {"name": "price_value", "type": "bigint", "measure": "money"}]}]
    (case / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
    report = migrate_case(case, dry_run=True)
    assert {"bang_gia", "ma_bg"} <= set(report.unknown)
    assert "price_value" in report.unverified


def test_refusal_names_pass_through_safe_masking(case: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from translation.migrate_case import _safe

    assert _safe("TP-IT") == "TP-IT"
    assert _safe("a b") == "(not an identifier)"
    assert _safe("GĐ") == "(not an identifier)"
    assert _safe("a,b") == "(not an identifier)"


def test_a_broken_case_is_reported_by_error_type_and_file_and_the_next_case_runs(
    case: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = tmp_path / "BROKEN"
    shutil.copytree(case, broken)
    (broken / "policy.json").write_text('{"secret text": ', encoding="utf-8")
    assert main([str(broken), str(case)]) == 1
    out = capsys.readouterr().out
    assert "BROKEN: failed: JSONDecodeError in policy.json" in out
    assert "secret" not in out
    assert (case / "data" / "partner.csv").is_file()  # the next case was migrated
    assert (broken / "data" / "doi_tac.csv").is_file()  # the broken one is left as it was


# --- fix round 2: every role code is migrated --------------------------------------------


def test_role_codes_not_listed_as_a_whole_are_renamed_part_by_part(case: Path) -> None:
    from translation.vocab import rename_role_code, role_part_map

    assert rename_role_code("DE-MH") == "DE-PUR" and rename_role_code("DP-01") == "COORD-01"
    assert rename_role_code("TP-MH") == "HEAD-PUR"  # listed whole
    assert rename_role_code("DE-KT-02") == "DE-ACC-02"
    assert rename_role_code("DE-XYZ") is None
    assert role_part_map()["KT"] == "ACC"
    migrated(case)
    codes = {r["role_code"] for r in csv_dicts(case / "roles.csv")}
    assert "DE-PUR" in codes and "COORD-01" in codes and "DE-MH" not in codes
    assert {s["actor"] for s in steps_of(case).values()} >= {"COORD-01", "DE-PUR"}
    assert csv_dicts(case / "data" / "document.csv")[0]["created_by"] == "DE-PUR"
    report = migrate_case(case, dry_run=True)
    assert "DE-PUR" not in report.unverified and "COORD-01" not in report.unverified


def test_a_role_code_with_an_unknown_part_is_unknown_and_kept(case: Path) -> None:
    with (case / "roles.csv").open("a", encoding="utf-8") as f:
        f.write("DE-LO,so,chung_tu,t,\nQZ-01,nguoi,,,\n")
    report = migrate_case(case)
    codes = {r["role_code"] for r in csv_dicts(case / "roles.csv")}
    assert {"DE-LO", "QZ-01"} <= codes  # not guessed
    assert report.unknown.get("DE-LO") == 1  # `KHO` looks Vietnamese
    assert "QZ-01" in report.unverified and "QZ-01" not in report.unknown
    assert not report.clean


def test_a_merge_of_renamed_codes_is_still_refused(case: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with (case / "roles.csv").open("a", encoding="utf-8") as f:
        f.write("DE-KT,so,chung_tu,t,\nDE-ACC,so,chung_tu,t,\n")
    before = snapshot(case)
    assert main([str(case)]) == 1
    out = capsys.readouterr().out
    assert "DE-KT" in out and "DE-ACC" in out
    assert snapshot(case) == before


# --- Task 6: role-code parts, quiet codes, path masking, per-case errors ---------------------


@pytest.mark.parametrize(("vi", "en"), [("NCC", "SUP"), ("NG", "EXT"), ("KH", "CUS")])
def test_the_party_role_code_parts_are_renamed(vi: str, en: str) -> None:
    from translation.vocab import rename_role_code, role_part_map

    assert role_part_map()[vi] == en
    assert rename_role_code(vi) == en
    assert rename_role_code(f"{vi}-02") == f"{en}-02"
    assert rename_role_code(f"DE-{vi}-03") == f"DE-{en}-03"


def test_party_role_codes_of_roles_csv_are_migrated(case: Path) -> None:
    with (case / "roles.csv").open("a", encoding="utf-8") as f:
        f.write("NCC-02,ngoai,,,\nKH-02,ngoai,,,\nNG-02,ngoai,,,\n")
    report = migrate_case(case)
    codes = {r["role_code"] for r in csv_dicts(case / "roles.csv")}
    assert {"SUP-02", "CUS-02", "EXT-02"} <= codes
    assert not {"NCC-02", "KH-02", "NG-02"} & codes
    assert not {"SUP-02", "CUS-02", "EXT-02"} & set(report.unverified)
    assert report.refused is None


def test_a_plain_param_that_is_an_english_code_does_not_collide(case: Path) -> None:
    """``HEAD-IT`` as a plain string value is not a role code of this case; ``TP-IT`` of
    roles.csv becomes ``HEAD-IT``, and the two must not be reported as a merge."""
    with (case / "roles.csv").open("a", encoding="utf-8") as f:
        f.write("TP-IT,nguoi,,,\n")
    process = load(case / "process.json")
    process["steps"][0]["params"]["title"] = "HEAD-IT"
    (case / "process.json").write_text(json.dumps(process, ensure_ascii=False), encoding="utf-8")
    report = migrate_case(case)
    assert report.refused is None
    assert "HEAD-IT" in {r["role_code"] for r in csv_dicts(case / "roles.csv")}


def test_a_plain_param_that_is_a_vietnamese_code_of_another_role_still_merges(case: Path) -> None:
    """A param value that is a renamed code still counts: two Vietnamese spellings of one
    role seen anywhere are refused."""
    with (case / "roles.csv").open("a", encoding="utf-8") as f:
        f.write("TP-CNTT,nguoi,,,\n")
    process = load(case / "process.json")
    process["steps"][0]["params"]["title"] = "TP-IT"
    (case / "process.json").write_text(json.dumps(process, ensure_ascii=False), encoding="utf-8")
    assert migrate_case(case, dry_run=True).refused


def test_file_names_keep_their_slashes_but_identifiers_stay_strict() -> None:
    from translation.migrate_case import _safe, _safe_path

    assert _safe_path("expected/final_state/phe_duyet.csv") == "expected/final_state/phe_duyet.csv"
    assert _safe_path("policy.json") == "policy.json"
    assert _safe_path("data/a b.csv") == "(not a file name)"
    assert _safe_path("data/\u0110.csv") == "(not a file name)"
    assert _safe("data/phe_duyet") == "(not an identifier)"  # `/` is not allowed in a name


def test_a_failure_names_the_file_with_its_folder(case: Path, capsys: pytest.CaptureFixture[str]) -> None:
    huge = "x" * (csv.field_size_limit() + 10)
    (case / "data" / "doi_tac.csv").write_text(f"ma_dt,ten\nNCC-01,{huge}\n", encoding="utf-8")
    before = snapshot(case)
    assert main([str(case)]) == 1
    out = capsys.readouterr().out
    assert "failed: Error in data/doi_tac.csv" in out and "xxxx" not in out
    assert snapshot(case) == before


@pytest.mark.parametrize("error", [csv.Error("secret"), IndexError("secret"),
                                   UnicodeDecodeError("utf-8", b"\xff", 0, 1, "secret"),
                                   UnicodeError("secret")])
def test_per_case_errors_are_reported_without_their_message(
    case: Path, error: Exception, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str]
) -> None:
    import translation.migrate_case as mod

    def boom(self: Any) -> None:
        self._file = "roles.csv"
        raise error

    monkeypatch.setattr(mod._Migration, "run", boom)
    assert main([str(case)]) == 1
    out = capsys.readouterr().out
    assert f"failed: {type(error).__name__} in roles.csv" in out and "secret" not in out
