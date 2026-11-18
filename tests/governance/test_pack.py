import json
from decimal import Decimal

from tonomyx.governance.pack import load_company_pack


def make_pack(d):
    (d / "kb").mkdir(parents=True)
    (d / "master").mkdir()
    (d / "pack.json").write_text(json.dumps({"name": "demo", "version": "1.2"}))
    (d / "roles.csv").write_text(
        "role_code,kind,drafts,may_request_approval,decides\n"
        "COORD,coordinator,,,\n"
        "DE,digital,document|slip,t,\n"
        "ACC,human,,,payment_request|purchase_order\n")
    (d / "policy.json").write_text(json.dumps({
        "approval_rules": [{"approval_type": "payment_request", "maker_checker": True,
                            "tiers": [{"max": 200000000, "approver": "ACC"},
                                      {"max": None, "approver": "DIR"}]}],
        "caps": {"budget_limit": "2475000000"},
        "tolerances": {"price": "0.02"},
        "statutory_refs": ["VAT_10"]}))
    (d / "kb" / "a1.md").write_text("# Quy dinh\nNoi dung\n")
    (d / "master" / "item.csv").write_text("ma,name\nH1,Gao\nH2,Muoi\n")


def test_load_company_pack_from_directory(tmp_path):
    make_pack(tmp_path)
    p = load_company_pack(tmp_path)
    assert (p.name, p.version) == ("demo", "1.2")
    de = next(r for r in p.roles if r.code == "DE")
    assert de.kind == "digital" and de.drafts == frozenset({"document", "slip"})
    assert de.may_request is True and de.decides == frozenset()
    accountant = next(r for r in p.roles if r.code == "ACC")
    assert accountant.may_request is False and accountant.decides == frozenset(
        {"payment_request", "purchase_order"}
    )
    rule = p.policy.approval_rules["payment_request"]
    assert rule.maker_checker is True
    assert rule.tiers[0].max == Decimal("200000000") and rule.tiers[0].approver == "ACC"
    assert rule.tiers[1].max is None
    assert p.policy.caps["budget_limit"] == Decimal("2475000000")
    assert p.policy.tolerances["price"] == Decimal("0.02")
    assert p.policy.statutory_refs == ("VAT_10",)
    assert p.kb[0].id == "a1" and p.kb[0].title == "Quy dinh"
    assert p.master["item"] == [{"ma": "H1", "name": "Gao"}, {"ma": "H2", "name": "Muoi"}]
