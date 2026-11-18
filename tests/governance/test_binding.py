from decimal import Decimal

import pytest

from tonomyx.governance.binding import (
    BindingError,
    RoleMapping,
    bind_roles,
    map_roles,
)
from tonomyx.governance.pack import CompanyPack, Policy, Role
from tonomyx.governance.template import Duties, ProcessTemplate, RoleScope, TemplateRole

FS = frozenset


def pack(*roles):
    return CompanyPack("c", "1", tuple(roles), Policy({}, {}, {}, ()), (), {})


def trole(i, kind, drafts=(), req=False, decides=(), optional=False):
    scope = (
        RoleScope(FS(), FS(), FS(), False, Decimal(0), "supervised") if kind == "digital" else None
    )
    return TemplateRole(i, kind, Duties(FS(drafts), req, FS(decides)), scope, optional)


def tmpl(*roles):
    return ProcessTemplate("t", "t", "1", tuple(roles), "s", {})


def test_bind_roles_matches_by_kind_and_duties():
    p = pack(Role("COORD-1", "coordinator", FS(), False, FS()),
             Role("DE", "digital", FS({"document"}), True, FS()),
             Role("HEAD", "human", FS(), False, FS({"purchase_order", "x"})),
             Role("ACC", "human", FS(), False, FS({"payment_request"})),
             Role("SUP", "external", FS(), False, FS()))
    t = tmpl(trole("coord", "coordinator"), trole("de", "digital", ["document"], True),
             trole("buyer_mgr", "human", decides=["purchase_order"]), trole("sup", "external"))
    assert bind_roles(t, p) == {
        "coord": ("COORD-1",), "de": ("DE",), "buyer_mgr": ("HEAD",), "sup": ("SUP",)
    }


def test_roles_strict_binding_refused_are_mapped_and_marked_inexact():
    """Rewritten for Task 14 (was test_bind_reports_unbound_and_ambiguous_roles): the roles
    strict binding refused as ambiguous or unmatched are now mapped at install time."""
    p = pack(Role("A", "digital", FS({"document"}), True, FS()),
             Role("B", "digital", FS({"document"}), True, FS()),
             Role("C", "human", FS({"document"}), False, FS()),
             Role("D", "human", FS({"document"}), False, FS({"x"})))
    t = tmpl(trole("amb", "digital", ["document"], True), trole("lost", "digital", ["q"]),
             trole("clerk", "human", ["document"]))
    assert map_roles(t, p) == {
        # Two exact matches: the first in company order.
        "amb": RoleMapping("amb", ("A",), True),
        # No exact match: the candidate of its kind no other role took.
        "lost": RoleMapping("lost", ("B",), False),
        # C and D share its duties; D has one more (it decides x): C.
        "clerk": RoleMapping("clerk", ("C",), True),
    }


def test_a_person_who_only_decides_binds_to_every_person_deciding_its_types():
    """Ruling R12a: approval tiers route one approval type to several people; the role binds
    to all of them, in the company's order, and the gate's routing picks one at run time."""
    p = pack(Role("HEAD", "human", FS(), False, FS({"payment_request"})),
             Role("ACC", "human", FS(), False, FS({"purchase_order"})),
             Role("DIR", "human", FS(), False, FS({"payment_request", "final_approval"})),
             Role("TK", "human", FS({"document"}), False, FS({"payment_request"})))
    t = tmpl(trole("decide_payment", "human", decides=["payment_request"]))
    assert bind_roles(t, p) == {"decide_payment": ("HEAD", "DIR")}


def test_listed_approval_types_are_alternative_names():
    """A template lists the names companies give one approval; a person deciding any of them
    binds."""
    p = pack(Role("HEAD", "human", FS(), False, FS({"leave_application"})),
             Role("ACC", "human", FS(), False, FS({"payment_request"})))
    t = tmpl(trole("approver", "human", decides=["leave", "leave_application", "leave_request"]))
    assert bind_roles(t, p) == {"approver": ("HEAD",)}


def test_a_person_role_with_no_duties_binds_to_every_person_without_drafts_or_requests():
    p = pack(Role("WH-KEEPER", "human", FS(), False, FS()),
             Role("CACC", "human", FS(), False, FS({"payment_request"})),
             Role("EMP", "human", FS(), True, FS()),
             Role("TK", "human", FS({"document"}), False, FS()))
    t = tmpl(trole("human", "human"))
    assert bind_roles(t, p) == {"human": ("WH-KEEPER", "CACC")}


def test_an_optional_role_may_bind_to_no_company_role():
    p = pack(Role("DE", "digital", FS({"document"}), True, FS()))
    t = tmpl(trole("de", "digital", ["document"], True), trole("sup", "external", optional=True),
             trole("approver", "human", decides=["x"], optional=True))
    assert bind_roles(t, p) == {"de": ("DE",), "sup": (), "approver": ()}
    with pytest.raises(BindingError, match="approver"):
        bind_roles(tmpl(trole("approver", "human", decides=["x"])), p)


def test_an_optional_role_with_candidates_is_mapped_like_any_other():
    """Rewritten for Task 14 (was test_an_optional_role_is_still_never_ambiguous): an optional
    role binds to nothing only when the company has no role of its kind."""
    p = pack(Role("N1", "external", FS(), False, FS()), Role("N2", "external", FS(), False, FS()))
    assert map_roles(tmpl(trole("sup", "external", optional=True)), p) == {
        "sup": RoleMapping("sup", ("N1",), True)
    }


# --- install-time mapping (Task 14) ---------------------------------------------------------


def test_blind_style_role_maps_to_best_overlap():
    p = pack(Role("DE-TT", "digital", FS({"payment"}), False, FS()),
             Role("DE-CT", "digital", FS({"document", "document_line"}), True, FS()))
    t = tmpl(trole("de", "digital", ["document"], True))
    assert map_roles(t, p) == {"de": RoleMapping("de", ("DE-CT",), False)}
    assert bind_roles(t, p) == {"de": ("DE-CT",)}


def test_identical_duty_roles_tiebreak_in_company_order():
    a = Role("DE-PUR", "digital", FS({"document"}), True, FS())
    b = Role("DE-ACC", "digital", FS({"document"}), True, FS())
    t = tmpl(trole("de", "digital", ["document"], True))
    first = map_roles(t, pack(a, b))
    assert first == {"de": RoleMapping("de", ("DE-PUR",), True)}
    assert all(map_roles(t, pack(a, b)) == first for _ in range(5))
    assert map_roles(t, pack(b, a)) == {"de": RoleMapping("de", ("DE-ACC",), True)}


def test_ties_go_to_the_fewest_extra_duties_before_company_order():
    p = pack(Role("BIG", "digital", FS({"document", "document_line", "payment"}), True, FS()),
             Role("SMALL", "digital", FS({"document", "document_line"}), True, FS()))
    t = tmpl(trole("de", "digital", ["document"], True))
    assert map_roles(t, p) == {"de": RoleMapping("de", ("SMALL",), False)}


def test_distinct_codes_preferred():
    p1 = Role("P1", "human", FS({"document"}), True, FS())
    p2 = Role("P2", "human", FS(), False, FS({"x"}))
    t = tmpl(trole("maker", "human", ["document"], True), trole("warehouse", "human", ["document"]))
    # Both score best on P1; the second takes P2, the person not yet taken.
    assert map_roles(t, pack(p1, p2)) == {
        "maker": RoleMapping("maker", ("P1",), True),
        "warehouse": RoleMapping("warehouse", ("P2",), False),
    }
    # With one person of the kind, the code is reused.
    assert bind_roles(t, pack(p1)) == {"maker": ("P1",), "warehouse": ("P1",)}


def test_decide_only_codes_are_not_taken():
    """A decide-only person's codes do not count as taken by the roles mapped after it."""
    p = pack(Role("HEAD", "human", FS(), False, FS({"purchase_order"})),
             Role("EMP", "human", FS(), True, FS()))
    t = tmpl(trole("approver", "human", decides=["purchase_order"]),
             trole("viewer", "human", drafts=["report"]))
    assert bind_roles(t, p) == {"approver": ("HEAD",), "viewer": ("HEAD",)}


def test_no_candidate_of_kind_raises():
    p = pack(Role("COORD", "coordinator", FS(), False, FS()),
             Role("P1", "human", FS({"document"}), True, FS()))
    t = tmpl(trole("coord", "coordinator"), trole("de", "digital", ["document"], True),
             trole("sup", "external"))
    with pytest.raises(BindingError) as e:
        map_roles(t, p)
    assert e.value.problems == [
        "template role 'de': no company role of kind 'digital'",
        "template role 'sup': no company role of kind 'external'",
    ]
    t = tmpl(trole("coord", "coordinator"), trole("sup", "external", optional=True))
    assert map_roles(t, p)["sup"] == RoleMapping("sup", (), True)


def test_decide_only_person_fallback():
    p = pack(Role("HEAD", "human", FS(), False, FS({"purchase_order"})),
             Role("WH-KEEPER", "human", FS({"document"}), False, FS()),
             Role("ACC", "human", FS(), False, FS({"payment_request"})))
    t = tmpl(trole("approver", "human", decides=["leave"]))
    # No person decides leave: every person who decides any approval type.
    assert map_roles(t, p) == {"approver": RoleMapping("approver", ("HEAD", "ACC"), False)}
    # Today's rule still wins when it finds someone.
    t = tmpl(trole("approver", "human", decides=["payment_request"]))
    assert map_roles(t, p) == {"approver": RoleMapping("approver", ("ACC",), True)}
    # Nobody decides anything: an error, or nothing for an optional role.
    nobody = pack(Role("WH-KEEPER", "human", FS(), False, FS()))
    t = tmpl(trole("approver", "human", decides=["leave"]))
    with pytest.raises(BindingError, match="'approver': no company role of kind 'human'"):
        map_roles(t, nobody)
    t = tmpl(trole("approver", "human", decides=["leave"], optional=True))
    assert map_roles(t, nobody) == {"approver": RoleMapping("approver", (), True)}


def test_exact_matches_are_assigned_before_best_overlap():
    """M2: an earlier role with no exact match never takes a later role's only exact one."""
    x = Role("X", "digital", FS({"document"}), True, FS())
    y = Role("Y", "digital", FS({"document", "payment"}), True, FS())
    t = tmpl(
        trole("ghi", "digital", ["document"], False), trole("maker", "digital", ["document"], True)
    )
    # Greedy in template order, "ghi" (best overlap X: fewest extra duties) took X, and
    # "maker" was left with Y, inexact.
    assert map_roles(t, pack(x, y)) == {
        "ghi": RoleMapping("ghi", ("Y",), False),
        "maker": RoleMapping("maker", ("X",), True),
    }
    # The result does not depend on the template order.
    swapped = tmpl(
        trole("maker", "digital", ["document"], True), trole("ghi", "digital", ["document"], False)
    )
    assert bind_roles(swapped, pack(x, y)) == {"maker": ("X",), "ghi": ("Y",)}


def test_a_drafting_person_prefers_a_code_no_approver_holds():
    """M4: between candidates of equal overlap, a person who drafts lands on a code that no
    decide-only role holds, before the company's order decides."""
    head = Role("HEAD", "human", FS(), False, FS({"purchase_order"}))
    nv = Role("EMP", "human", FS(), False, FS({"x"}))
    t = tmpl(trole("maker", "human", drafts=["report"]),
             trole("approver", "human", decides=["purchase_order"]))
    assert bind_roles(t, pack(head, nv)) == {"maker": ("EMP",), "approver": ("HEAD",)}
    # Alone of its kind, the approver's code is still taken.
    assert bind_roles(t, pack(head)) == {"maker": ("HEAD",), "approver": ("HEAD",)}


@pytest.mark.db
def test_an_optional_digital_employee_bound_to_nobody_skips_its_steps(conn):
    """M6, at run level: the company has no digital employee, the template's only one is
    optional, so its step is skipped and the run goes on; the mapping is recorded."""
    from dataclasses import replace

    from tests.engine.conftest import (
        GOVERNANCE_VERSION,
        FakeEnvironment,
        FakeExecutor,
        instance,
        issuer,
    )
    from tests.engine.conftest import pack as engine_pack
    from tests.engine.conftest import template as engine_template
    from tonomyx.engine import run_case

    base = engine_template()
    roles = tuple(replace(r, optional=True) if r.kind == "digital" else r for r in base.roles)
    steps = {
        "open": replace(base.steps["open"], next="draft"),
        "draft": replace(base.steps["draft"], optional=True, next="end"),
        "end": base.steps["end"],
    }
    tpl = replace(base, roles=roles, steps=steps)
    p = engine_pack()
    p = replace(p, roles=tuple(r for r in p.roles if r.kind != "digital"))
    executor = FakeExecutor({})
    result = run_case(
        conn, template=tpl, pack=p, instance=instance(), executor=executor,
        environment=FakeEnvironment(), governance_version=GOVERNANCE_VERSION, issuer=issuer(),
    )
    assert result.binding["de"] == ()
    assert result.outcomes["draft"] == "skipped" and result.steps_run[-1] == "end"
    assert result.refusals == [] and executor.seen == []
