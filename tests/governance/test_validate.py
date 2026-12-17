from dataclasses import replace
from decimal import Decimal

import pytest

from tonomyx.enforce.ceiling import PLATFORM_CEILING
from tonomyx.governance.pack import ApprovalRule, CompanyPack, Policy, Role, Tier
from tonomyx.governance.template import (
    Duties,
    ProcessTemplate,
    RoleScope,
    TemplateRole,
    TemplateStep,
)
from tonomyx.governance.validate import validate

FS = frozenset
# The tools of the steps the fixtures give a digital employee (the validator's MISSING_TOOL).
SCOPE = RoleScope(FS({"read_records", "create_document", "update_status", "request_approval",
                      "notify", "flag"}), FS({"document"}), FS({"document"}),
                  False, Decimal("0.5"), "L1")

# A document step's params: a label and a doc_type of the vocabulary.
X = {"doc": "x", "doc_type": "request"}


def role(i, kind, scope=None, **duties):
    if kind == "digital" and scope is None:
        scope = SCOPE
    return TemplateRole(i, kind, Duties(**{k: FS(v) if k != "may_request" else v
                                           for k, v in duties.items()}), scope)


def step(i, type_, r, nxt=None, on=None, params=None, guidance="g"):
    return TemplateStep(i, type_, r, params or {}, guidance, False, nxt, on or {})


def good_steps():
    return [step("a", "open_case", "coord", "b", params={"title": "t"}),
            step("b", "create_document", "de", "c", params={"doc": "x", "doc_type": "request"}),
            step("c", "stop", "coord", params={"reason": "ok"})]


def tmpl(steps=None, roles=None, start="a"):
    steps = steps or good_steps()
    roles = roles or (role("coord", "coordinator"), role("de", "digital", drafts=["document"]))
    return ProcessTemplate("t", "t", "1", tuple(roles), start, {s.id: s for s in steps})


def codes(findings, level="error"):
    return sorted({f.code for f in findings if f.level == level})


def pk(roles=(), rules=None, caps=None, tol=None):
    policy = Policy(rules or {}, caps or {}, tol or {}, ())
    return CompanyPack("c", "1", tuple(roles), policy, (), {})


def test_valid_template_has_no_errors():
    assert validate(tmpl()) == []


def test_unreachable():
    t = tmpl(good_steps() + [step("z", "stop", "coord", params={"reason": "r"})])
    assert codes(validate(t)) == ["UNREACHABLE"]


def test_no_end():
    s = good_steps()
    s[2] = step("c", "notify", "de", None, params={"ref": 1, "to": 1, "approval": 1})
    assert codes(validate(tmpl(s))) == ["NO_END"]


def test_actor_kind():
    s = good_steps()
    s[0] = step("a", "open_case", "de", "b", params={"title": "t"})
    assert codes(validate(tmpl(s))) == ["ACTOR_KIND"]


def test_de_decides():
    r = (role("coord", "coordinator"), role("de", "digital", decides=["purchase_order"]))
    assert codes(validate(tmpl(roles=r))) == ["DE_DECIDES"]
    sc = RoleScope(SCOPE.tools | {"decide_approval"}, SCOPE.read, SCOPE.draft, False,
                   Decimal("0.5"), "L1")
    r = (role("coord", "coordinator"), role("de", "digital", scope=sc))
    # decide_approval in tools is also above the platform ceiling, so SCOPE_CEILING is expected too
    assert codes(validate(tmpl(roles=r))) == ["DE_DECIDES", "SCOPE_CEILING"]


def test_maker_checker_with_pack():
    r = (
        role("coord", "coordinator"),
        role("p", "human", drafts=["document"], decides=["purchase_order"]),
    )
    s = [step("a", "open_case", "coord", "c", params={"title": "t"}),
         step("c", "stop", "coord", params={"reason": "ok"})]
    rule = ApprovalRule("purchase_order", True, ())
    p = pk(
        [
            Role("COORD", "coordinator", FS(), False, FS()),
            Role("P", "human", FS({"document"}), False, FS({"purchase_order"})),
        ],
        {"purchase_order": rule},
    )
    assert codes(validate(tmpl(s, r), p)) == ["MAKER_CHECKER"]
    p2 = pk(p.roles, {"purchase_order": ApprovalRule("purchase_order", False, ())})
    assert validate(tmpl(s, r), p2) == []
    assert codes(validate(tmpl(s, r))) == ["MAKER_CHECKER"]


def test_scope_ceiling():
    sc = RoleScope(SCOPE.tools, SCOPE.read, SCOPE.draft, False, Decimal("5"), "L1")
    r = (role("coord", "coordinator"), role("de", "digital", scope=sc, drafts=["document"]))
    assert codes(validate(tmpl(roles=r))) == ["SCOPE_CEILING"]
    sc = RoleScope(SCOPE.tools | {"hack"}, SCOPE.read, SCOPE.draft, False, Decimal("1"), "L3")
    r = (role("coord", "coordinator"), role("de", "digital", scope=sc, drafts=["document"]))
    f = [x for x in validate(tmpl(roles=r)) if x.code == "SCOPE_CEILING"]
    assert len(f) == 1 and "hack" in f[0].message and "L3" in f[0].message
    assert codes(validate(tmpl(roles=r))) == ["SCOPE_CEILING"]
    assert PLATFORM_CEILING["digital"].budget_usd == Decimal("1.00")


def test_concrete_id():
    s = good_steps()
    s[0] = step("a", "open_case", "coord", "b", params={"title": "Case CASE-0031"})
    assert validate(tmpl(s)) == []
    s[0] = step("a", "open_case", "coord", "b", params={"title": "CASE-0031"})
    assert codes(validate(tmpl(s))) == ["CONCRETE_ID"]


def test_unknown_policy_key():
    s = good_steps()
    s[1] = step("b", "create_document", "de", "c", params={**X, "cap": "discount"})
    t = tmpl(s)
    assert validate(t) == []
    p = pk([Role("COORD", "coordinator", FS(), False, FS()),
            Role("DE", "digital", FS({"document"}), False, FS())])
    assert codes(validate(t, p)) == ["UNKNOWN_POLICY_KEY"]
    p = pk(p.roles, caps={"discount": Decimal("0.05")})
    assert validate(t, p) == []


def test_binding_reported_with_pack():
    p = pk([Role("COORD", "coordinator", FS(), False, FS())])
    assert codes(validate(tmpl(), p)) == ["BINDING"]


def test_unknown_target():
    s = good_steps()
    s[1] = step("b", "create_document", "de", "nope", on={"pass": "c"}, params=X)
    assert codes(validate(tmpl(s))) == ["UNKNOWN_TARGET"]
    s[1] = step("b", "create_document", "de", "c", on={"flag": "ghost"}, params=X)
    assert codes(validate(tmpl(s))) == ["UNKNOWN_TARGET"]


def test_missing_param():
    s = good_steps()
    s[1] = step("b", "create_document", "de", "c")
    assert codes(validate(tmpl(s))) == ["MISSING_DOC_TYPE", "MISSING_PARAM"]


def test_no_guidance_warning():
    s = good_steps()
    s[1] = step("b", "create_document", "de", "c", params=X,
                guidance=" ")
    f = validate(tmpl(s))
    assert codes(f) == [] and codes(f, "warning") == ["NO_GUIDANCE"]


def test_null_on_target_is_unknown_target():
    s = good_steps()
    s[1] = step("b", "create_document", "de", "c", on={"pass": None}, params=X)
    f = validate(tmpl(s))
    assert codes(f) == ["UNKNOWN_TARGET"]
    assert "step b" in f[0].message and "on.pass has no target" in f[0].message


def test_decide_approval_by_digital_employee():
    s = good_steps()
    s[1] = step("b", "decide_approval", "de", "c", params={"approval": "A", "decision": "approved"})
    assert codes(validate(tmpl(s))) == ["ACTOR_KIND", "DE_DECIDES", "MISSING_TOOL"]


def test_concrete_id_in_nested_param():
    s = good_steps()
    s[0] = step("a", "open_case", "coord", "b", params={"title": "t", "x": [{"k": ["PO-12"]}]})
    assert codes(validate(tmpl(s))) == ["CONCRETE_ID"]


def test_non_string_policy_param_is_unknown_key():
    s = good_steps()
    s[1] = step(
        "b", "create_document", "de", "c", params={**X, "cap": ["a"], "tolerance": 3}
    )
    p = pk([Role("COORD", "coordinator", FS(), False, FS()),
            Role("DE", "digital", FS({"document"}), False, FS())])
    f = validate(tmpl(s), p)
    assert codes(f) == ["UNKNOWN_POLICY_KEY"] and len(f) == 2
    assert all("step 'b'" in x.message for x in f)


def test_every_step_of_an_optional_role_is_optional():
    """An optional role may bind to nobody; its steps are then skipped, so each must be
    optional or the run would be refused at it."""
    roles = (role("coord", "coordinator"), role("de", "digital", drafts=["document"]),
             TemplateRole("sup", "external", Duties(), None, True))
    s = good_steps()
    s[1] = step("b", "record_external_fact", "sup", "c",
                params={"doc": "x", "event_kind": "RECORDED", "doc_type": "other"})
    found = validate(tmpl(s, roles))
    assert codes(found) == ["OPTIONAL_ROLE"]
    assert "b" in found[0].message and "sup" in found[0].message
    s[1] = TemplateStep("b", "record_external_fact", "sup",
                        {"doc": "x", "event_kind": "RECORDED", "doc_type": "other"}, "g", True,
                        "c", {})
    assert validate(tmpl(s, roles)) == []



# --- final review: may_open_approvals (I4), code-built templates (M6), pack (M1) ----------


def test_a_request_by_a_digital_employee_that_may_not_open_approvals():
    s = good_steps()
    s[1] = step(
        "b", "request_approval", "de", "c", params={"id": "p", "doc": "x", "approval_type": "y"}
    )
    roles = (role("coord", "coordinator"), role("de", "digital", SCOPE, drafts=["document"]))
    assert codes(validate(tmpl(s, roles))) == ["MAY_NOT_OPEN_APPROVALS"]
    opened = replace(SCOPE, may_open_approvals=True)
    roles = (role("coord", "coordinator"), role("de", "digital", opened, drafts=["document"]))
    assert codes(validate(tmpl(s, roles))) == []


def test_an_unknown_step_type_is_a_finding_not_a_crash():
    s = good_steps()
    s[1] = step("b", "teleport", "de", "c")
    assert codes(validate(tmpl(s))) == ["UNKNOWN_STEP_TYPE"]


def test_a_missing_start_is_a_finding_not_a_crash():
    found = codes(validate(tmpl(start="nowhere")))
    assert "UNKNOWN_START" in found


@pytest.mark.parametrize("target", [["c"], {"x": "c"}, 3])
def test_a_target_that_is_not_a_text_is_a_finding_not_a_crash(target):
    s = good_steps()
    s[1] = step("b", "create_document", "de", "c", on={"pass": target}, params=X)
    assert codes(validate(tmpl(s))) == ["UNKNOWN_TARGET"]
    s[1] = step("b", "create_document", "de", target, params=X)
    assert "UNKNOWN_TARGET" in codes(validate(tmpl(s)))


def test_an_unknown_outcome_key_is_a_finding():
    s = good_steps()
    s[1] = step("b", "create_document", "de", "c", on={"bogus": "c"}, params=X)
    assert codes(validate(tmpl(s))) == ["UNKNOWN_OUTCOME"]


def _people_pack(*extra, tiers=None):
    roles = [Role("COORD", "coordinator", FS(), False, FS()),
             Role("DE", "digital", FS({"document"}), False, FS()),
             Role("HEAD", "human", FS(), False, FS({"purchase_order"})),
             Role("DIR", "human", FS(), False, FS({"purchase_order"})), *extra]
    tiers = tiers or (Tier(Decimal("1000"), "HEAD"), Tier(None, "DIR"))
    return pk(roles, rules={"purchase_order": ApprovalRule("purchase_order", True, tuple(tiers))})


def test_a_consistent_pack_has_no_pack_findings():
    assert codes(validate(tmpl(), _people_pack())) == []


def test_duplicate_role_codes_are_refused():
    found = validate(tmpl(), _people_pack(Role("HEAD", "human", FS(), False, FS())))
    assert codes(found) == ["DUPLICATE_ROLE"]


@pytest.mark.parametrize("approver", ["CACC", "DE"])
def test_a_tier_approver_is_a_person_of_the_pack(approver):
    tiers = (Tier(Decimal("1000"), "HEAD"), Tier(None, approver))
    found = validate(tmpl(), _people_pack(tiers=tiers))
    assert codes(found) == ["TIER_APPROVER"]
    assert approver in next(f.message for f in found if f.code == "TIER_APPROVER")


@pytest.mark.parametrize(
    "tiers",
    [
        (Tier(None, "DIR"), Tier(Decimal("1000"), "HEAD")),  # the open tier first
        (Tier(Decimal("5000"), "DIR"), Tier(Decimal("1000"), "HEAD")),  # maxima descending
        (Tier(Decimal("1000"), "HEAD"), Tier(Decimal("1000"), "DIR")),  # equal maxima
        (Tier(None, "HEAD"), Tier(None, "DIR")),  # two open tiers
    ],
)
def test_tiers_rise(tiers):
    assert codes(validate(tmpl(), _people_pack(tiers=tiers))) == ["TIER_ORDER"]


# --- vocabularies (cause B of the dev diagnostic) ----------------------------------------


def test_a_document_step_must_declare_its_doc_type():
    s = good_steps()
    s[1] = step("b", "create_document", "de", "c", params={"doc": "access_request"})
    assert codes(validate(tmpl(s))) == ["MISSING_DOC_TYPE"]


def test_a_doc_type_outside_the_vocabulary_is_an_error():
    s = good_steps()
    s[1] = step("b", "create_document", "de", "c",
                params={"doc": "x", "doc_type": ["request", "advertising_list"]})
    findings = validate(tmpl(s))
    assert codes(findings) == ["UNKNOWN_DOC_TYPE"]
    assert "advertising_list" in findings[0].message


def test_an_external_fact_needs_a_known_doc_type_too():
    s = good_steps()
    s[1] = step("b", "record_external_fact", "sup", "c",
                params={"doc": "x", "event_kind": "RECEIVED", "doc_type": "damaged_goods_report"})
    roles = (role("coord", "coordinator"), role("sup", "external"))
    assert codes(validate(tmpl(s, roles))) == ["UNKNOWN_DOC_TYPE"]


def test_a_status_outside_the_tables_vocabulary_is_an_error():
    s = good_steps()
    s.insert(2, step("u", "update_status", "de", "c",
                     params={"table": "document", "key": "x", "status": "granted"}))
    s[1] = replace(s[1], next="u")
    assert codes(validate(tmpl(s))) == ["UNKNOWN_STATUS"]


def test_a_known_status_is_accepted():
    s = good_steps()
    s.insert(2, step("u", "update_status", "de", "c",
                     params={"table": "document", "key": "x", "status": ["Executed", "Cancelled"]}))
    s[1] = replace(s[1], next="u")
    assert codes(validate(tmpl(s))) == []


def test_an_event_kind_a_document_cannot_be_recorded_as_is_an_error():
    s = good_steps()
    s[1] = step("b", "record_external_fact", "sup", "c",
                params={"doc": "x", "doc_type": "other", "event_kind": "CALL_BACK_CONFIRMED"})
    roles = (role("coord", "coordinator"), role("sup", "external"))
    findings = validate(tmpl(s, roles))
    assert codes(findings) == ["UNKNOWN_EVENT_KIND"]
    assert "RECORDED" in findings[0].message


def _with_step(new, roles=None):
    s = good_steps()
    s.insert(2, replace(new, next="c"))
    s[1] = replace(s[1], next=new.id)
    return tmpl(s, roles)


def _de(*tools):
    return role("de", "digital", replace(SCOPE, tools=FS({"read_records", "create_document",
                                                         *tools})), drafts=["document"])


def test_a_digital_role_must_hold_the_tools_its_steps_need():
    check = step("k", "check", "de", params={"expr": "a <= b", "ref": "x", "flag_reason": "r"})
    findings = validate(_with_step(check, (role("coord", "coordinator"), _de())))
    assert codes(findings) == ["MISSING_TOOL"]
    assert "'flag'" in findings[0].message


def test_a_digital_role_holding_the_tools_its_steps_need_passes():
    check = step("k", "check", "de", params={"expr": "a <= b", "ref": "x", "flag_reason": "r"})
    assert codes(validate(_with_step(check, (role("coord", "coordinator"), _de("flag"))))) == []


@pytest.mark.parametrize("status", ["Approved", ["Executed", "Approved"]])
def test_a_digital_employee_may_not_set_a_decided_status(status):
    update = step("u", "update_status", "de",
                  params={"table": "document", "key": "x", "status": status})
    findings = validate(_with_step(update, (role("coord", "coordinator"), _de("update_status"))))
    assert codes(findings) == ["FORBIDDEN_STATUS"]
    assert "platform rule" in findings[0].message


def test_a_digital_employee_may_close_a_document():
    """Completed closes a document whose work is done: no decision (dev cases 0004, 0005)."""
    update = step("u", "update_status", "de",
                  params={"table": "document", "key": "x", "status": "Completed"})
    roles = (role("coord", "coordinator"), _de("update_status"))
    assert codes(validate(_with_step(update, roles))) == []


def test_a_person_may_set_a_decided_status():
    update = step("u", "update_status", "clerk",
                  params={"table": "document", "key": "x", "status": "Approved"})
    roles = (role("coord", "coordinator"), role("de", "digital", drafts=["document"]),
             role("clerk", "human"))
    assert codes(validate(_with_step(update, roles))) == []


def _de_drafting(draft, *tools):
    return role("de", "digital", replace(SCOPE, tools=FS({"read_records", "create_document",
                                                         "update_status", *tools}),
                                         draft=FS(draft)), drafts=list(draft))


@pytest.mark.parametrize("table", ["document", "item"])
def test_a_digital_role_must_draft_the_table_its_status_step_writes(table):
    """update_status writes its table: the task token refuses it unless the role's draft scope
    holds that table (dev cases 0011, 0014 of the blind set: draft [] and a status step)."""
    update = step("u", "update_status", "de",
                  params={"table": table, "key": "x", "status": "Completed"})
    roles = (role("coord", "coordinator"), _de_drafting(["document"] if table == "item" else []))
    findings = validate(_with_step(update, roles))
    assert "MISSING_DRAFT" in codes(findings)
    missing = [f for f in findings if f.code == "MISSING_DRAFT" and f.where == "step u"]
    assert len(missing) == 1 and repr(table) in missing[0].message


def test_a_digital_role_must_draft_the_document_its_create_step_writes():
    roles = (role("coord", "coordinator"), _de_drafting([]))
    assert codes(validate(tmpl(good_steps(), roles))) == ["MISSING_DRAFT"]


@pytest.mark.parametrize(("type_", "params", "draft", "tools"), [
    ("reconcile", {"doc": "x", "ordered": "o", "received": "r"}, ["document"], ["reconcile"]),
    ("pay", {"id": "p", "request": "x", "approval": "a"}, ["document"], ["pay"]),
])
def test_reconcile_and_pay_need_the_table_they_write(type_, params, draft, tools):
    s = step("w", type_, "de", params=params)
    roles = (role("coord", "coordinator"), _de_drafting(draft, *tools))
    findings = [f for f in validate(_with_step(s, roles)) if f.code == "MISSING_DRAFT"]
    expected = {"reconcile": [], "pay": ["MISSING_DRAFT"]}[type_]
    assert [f.code for f in findings] == expected
    if findings:
        assert "'payment'" in findings[0].message


def test_a_status_step_on_a_drafted_table_passes():
    update = step("u", "update_status", "de",
                  params={"table": "document", "key": "x", "status": "Completed"})
    roles = (role("coord", "coordinator"), _de_drafting(["document"]))
    assert codes(validate(_with_step(update, roles))) == []
