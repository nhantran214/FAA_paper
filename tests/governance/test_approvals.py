from decimal import Decimal

from tonomyx.governance.approvals import (
    ApprovalMapping,
    ApprovalRequest,
    approval_binding,
    map_approval_types,
)
from tonomyx.governance.binding import RoleMapping, map_roles
from tonomyx.governance.pack import ApprovalRule, CompanyPack, Policy, Role, Tier
from tonomyx.governance.template import (
    Duties,
    ProcessTemplate,
    RoleScope,
    TemplateRole,
    TemplateStep,
)

FS = frozenset


def pack(*types: str) -> CompanyPack:
    rules = {
        t: ApprovalRule(t, True, (Tier(None, f"HEAD-{t.upper()}"),)) for t in types
    }
    roles = (
        Role("DE", "digital", FS({"document"}), True, FS()),
        *(Role(f"HEAD-{t.upper()}", "human", FS(), False, FS({t})) for t in types),
    )
    return CompanyPack("c", "1", roles, Policy(rules, {}, {}, ()), (), {})


def tmpl(declared, doc_type=None, decides=None) -> ProcessTemplate:
    scope = RoleScope(FS(), FS(), FS({"document"}), True, Decimal(0), "supervised")
    roles = (
        TemplateRole("agent", "digital", Duties(FS({"document"}), True, FS()), scope),
        TemplateRole("boss", "human",
                     Duties(FS(), False, FS(decides if decides is not None else declared)), None),
    )
    draft_params = {"doc": "order"}
    if doc_type is not None:
        draft_params["doc_type"] = doc_type
    steps = {
        "draft": TemplateStep("draft", "create_document", "agent", draft_params,
                              next="ask"),
        "ask": TemplateStep("ask", "request_approval", "agent",
                            {"id": "appr", "doc": "order", "approval_type": declared},
                            guidance="Send the order for sign-off.", next="decide"),
        "decide": TemplateStep("decide", "decide_approval", "boss",
                               {"approval": "appr", "decision": "d"},
                               guidance="The boss signs the order off."),
    }
    return ProcessTemplate("t", "t", "1", roles, "draft", steps)


def never(request, company):  # pragma: no cover - fails the test if called
    raise AssertionError("the chooser must not be called")


def test_a_declared_company_name_maps_by_name():
    _, m = map_approval_types(tmpl(["x_ok", "b"]), pack("a", "b"), never)
    assert m == {"appr": ApprovalMapping("appr", ("b", "x_ok"), "b", "name")}


def test_the_first_company_type_wins_among_name_matches():
    _, m = map_approval_types(tmpl(["b", "a"]), pack("a", "b"), never)
    assert (m["appr"].company, m["appr"].how) == ("a", "name")


def test_the_approved_documents_type_maps_by_document():
    _, m = map_approval_types(tmpl(["po_ok"], doc_type="a"), pack("a", "b"), never)
    assert (m["appr"].company, m["appr"].how) == ("a", "document")


def test_a_document_type_list_maps_by_any_matching_type():
    _, m = map_approval_types(tmpl(["po_ok"], doc_type=["other", "b"]), pack("a", "b"), never)
    assert (m["appr"].company, m["appr"].how) == ("b", "document")


def test_the_rest_goes_to_the_chooser():
    seen = []

    def choose(request, company):
        seen.append((request, company))
        return "b"

    p = pack("a", "b")
    _, m = map_approval_types(tmpl(["sign_off"], doc_type="order_form"), p, choose)
    assert (m["appr"].company, m["appr"].how) == ("b", "model")
    request, company = seen[0]
    assert request == ApprovalRequest(
        step_id="ask", declared=("sign_off",), doc_types=("order_form",),
        guidance="Send the order for sign-off.", decider="boss",
        decider_guidance="The boss signs the order off.",
    )
    assert company == (p.policy.approval_rules["a"], p.policy.approval_rules["b"])


def test_a_chooser_answer_outside_the_company_is_none():
    t, p = tmpl(["sign_off"]), pack("a", "b")
    for choose in (lambda r, c: "zzz", lambda r, c: None, None):
        installed, m = map_approval_types(t, p, choose)
        assert (m["appr"].company, m["appr"].how) == (None, "none")
        assert installed.steps["ask"].params["approval_type"] == ("sign_off",)


def test_the_installed_template_uses_the_company_names():
    t = tmpl(["sign_off"], decides=["sign_off", "other_thing"])
    installed, _ = map_approval_types(t, pack("a", "b"), lambda r, c: "b")
    assert installed.steps["ask"].params["approval_type"] == ("b",)
    boss = {r.id: r for r in installed.roles}["boss"]
    assert boss.duties.decides == FS({"b", "other_thing"})
    # The original template is untouched.
    assert t.steps["ask"].params["approval_type"] == ("sign_off",)
    assert {r.id: r for r in t.roles}["boss"].duties.decides == FS({"sign_off", "other_thing"})


def test_role_binding_then_finds_the_companys_approver():
    t, p = tmpl(["sign_off"]), pack("a", "b")
    assert map_roles(t, p)["boss"].exact is False
    installed, _ = map_approval_types(t, p, lambda r, c: "b")
    assert map_roles(installed, p)["boss"] == RoleMapping("boss", ("HEAD-B",), True)


def test_approval_binding_is_plain_json():
    _, m = map_approval_types(tmpl(["sign_off"]), pack("a"), lambda r, c: "a")
    assert approval_binding(m) == {
        "appr": {"declared": ["sign_off"], "company": "a", "how": "model"}
    }


def test_the_decider_of_a_mapped_request_decides_the_company_type_whatever_it_named():
    """Final review I1: the request declares one name and its decider another; the decide
    step that names the request's id routes it, so that role decides the company type."""
    installed, m = map_approval_types(
        tmpl(["purchase_order_approval"], doc_type="b", decides=["po_approval"]),
        pack("a", "b"), never)
    assert (m["appr"].company, m["appr"].how) == ("b", "document")
    boss = next(r for r in installed.roles if r.id == "boss")
    assert boss.duties.decides == FS({"b", "po_approval"})
