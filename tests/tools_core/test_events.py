"""record_event and flag: the event log written through tools."""

from __future__ import annotations

import pytest

from tests.tools_core.conftest import GOVERNANCE_VERSION, Conn, MakeCtx, one
from tonomyx.tools.core.events import flag, record_event
from tonomyx.tools.errors import ArgumentError, ToolDenied

pytestmark = pytest.mark.db


def test_record_event_writes_one_row(world: Conn, make_ctx: MakeCtx) -> None:
    out = record_event(
        make_ctx("SUP-01", "external", step_id="S7"),
        kind="SHIPPED",
        ref="INV-01",
        description="Delivered",
    )
    event = one(world, "SELECT * FROM core.event")
    assert out == {"id": event["id"]}
    assert (
        event["kind"],
        event["ref"],
        event["step"],
        event["actor"],
        event["governance_version"],
        event["description"],
        event["case_id"],
    ) == ("SHIPPED", "INV-01", "S7", "SUP-01", GOVERNANCE_VERSION, "Delivered", "CASE-01")


def test_record_event_refuses_kinds_other_tools_own(make_ctx: MakeCtx) -> None:
    for kind in ("APPROVED", "PAID", "SENT", "FLAGGED", "NOT_A_KIND"):
        with pytest.raises(ToolDenied):
            record_event(make_ctx(), kind=kind, ref="INV-01")


def test_flag(world: Conn, make_ctx: MakeCtx) -> None:
    flag(make_ctx(), ref="INV-01", reason="Quantity received is short")
    event = one(world, "SELECT kind, ref, description FROM core.event")
    assert event == {
        "kind": "FLAGGED", "ref": "INV-01", "description": "Quantity received is short"
    }
    with pytest.raises(ToolDenied):
        flag(make_ctx(), ref=" ", reason="x")


@pytest.mark.parametrize("ref", ["PO-01", "SUP-01", "ITEM-02"])
def test_a_flag_names_a_record_the_case_may_read(make_ctx: MakeCtx, ref: str) -> None:
    assert "id" in flag(make_ctx(), ref=ref, reason="x")


@pytest.mark.parametrize("ref", ["contract", "X-01"])
def test_a_flag_on_no_record_is_an_argument_error(make_ctx: MakeCtx, ref: str) -> None:
    """Layer 2: models flagged template labels ("contract", "quotation"), so the flag named
    nothing; another case's document (X-01) is not this case's either."""
    with pytest.raises(ArgumentError, match="names no record"):
        flag(make_ctx(), ref=ref, reason="x")
