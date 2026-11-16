"""Platform ceiling: the most a digital employee of each actor kind may ever be given (rule 5)."""
from __future__ import annotations

from decimal import Decimal

from tonomyx.governance.template import RoleScope

AUTONOMY_ORDER = ("L1", "L2")

PLATFORM_CEILING: dict[str, RoleScope] = {
    "digital": RoleScope(
        tools=frozenset({"read_records", "create_document", "update_status", "request_approval",
                         "record_event", "flag", "reconcile", "compute_amount", "pay", "notify",
                         "search_kb"}),
        read=frozenset({"partner", "item", "employee", "budget", "kb_article", "case_file",
                        "document", "document_line", "approval", "payment", "event"}),
        draft=frozenset({"document", "document_line", "payment"}),
        may_open_approvals=True,
        budget_usd=Decimal("1.00"),
        autonomy="L2"),
}
