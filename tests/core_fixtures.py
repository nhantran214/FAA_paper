"""Plain helpers behind the database fixtures of the new packages' tests.

Each test package's ``conftest.py`` defines its own fixtures with these, so no conftest
imports another's fixtures (Task 13 F4).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg

from tonomyx.config import Settings
from tonomyx.core.db import reset_core
from tonomyx.db.engine import connect

Conn = psycopg.Connection[dict[str, Any]]


@contextmanager
def fresh_core(settings: Settings) -> Iterator[Conn]:
    """A connection to a freshly reset, empty ``core`` schema."""
    with connect(settings) as c:
        reset_core(c)
        yield c


def seed_world(c: Conn) -> None:
    """The small tools world (see ``tests/tools_core/conftest.py``), as given data."""
    c.execute(
        "INSERT INTO core.case_file VALUES"
        " ('CASE-01', 'Buy supplies', 'In progress'), ('CASE-02', 'Other case file', 'In progress')"
    )
    c.execute(
        "INSERT INTO core.partner (partner_id, type, name, bank, account_no)"
        " VALUES ('SUP-01', 'supplier', 'Company A', 'VCB', '0011')"
    )
    c.execute(
        "INSERT INTO core.item (item_id, name, unit, type, unit_price) VALUES"
        " ('ITEM-01', 'Steel', 'kg', 'goods', 50000), ('ITEM-02', 'Pipe', 'piece', 'goods', 30000)"
    )
    c.execute(
        "INSERT INTO core.employee (employee_id, full_name, department, job_title, status)"
        " VALUES ('EMP-01', 'Tran B', 'Warehouse', 'Storekeeper', 'Active')"
    )
    c.execute(
        "INSERT INTO core.kb_article VALUES"
        " ('KB-01', 'Purchasing procedure', 'purchasing'),"
        " ('KB-02', 'Leave policy', 'hr')"
    )
    c.execute(
        "INSERT INTO core.document (doc_id, doc_type, case_id, partner_id, source_doc_id,"
        " created_by,"
        " status, currency) VALUES"
        " ('PO-01', 'purchase_order', 'CASE-01', 'SUP-01', NULL, 'EMP-PUR', 'Approved', 'VND'),"
        " ('GRN-01', 'goods_receipt', 'CASE-01', 'SUP-01', 'PO-01', 'EMP-01', 'Completed', 'VND'),"
        " ('INV-01', 'purchase_invoice', 'CASE-01', 'SUP-01', 'PO-01', 'SUP-01', 'Draft', 'VND'),"
        " ('X-01', 'purchase_order', 'CASE-02', 'SUP-01', NULL, 'EMP-PUR', 'Draft', 'VND')"
    )
    c.execute(
        "INSERT INTO core.document_line (line_id, doc_id, item_id, quantity, unit_price) VALUES"
        " ('PO-01-1', 'PO-01', 'ITEM-01', 15, 50000),"
        " ('GRN-01-1', 'GRN-01', 'ITEM-01', 12, NULL),"
        " ('INV-01-1', 'INV-01', 'ITEM-01', 15, 50000),"
        " ('X-01-1', 'X-01', 'ITEM-02', 1, 30000)"
    )
    c.commit()
