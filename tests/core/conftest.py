"""Fixtures for the core schema: an empty ``core`` per test, and a small seeded world.

Only schema ``core`` is ever touched here; ``public`` is left alone.
Rows the fixtures load are written outside ``acting_as``: they are data, not
actions, so the platform-rule triggers that guard actions leave them alone.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from tonomyx.config import Settings
from tonomyx.core.db import reset_core
from tonomyx.db.engine import connect


@pytest.fixture
def core_conn(settings: Settings) -> Iterator[psycopg.Connection[dict[str, Any]]]:
    """A connection to a freshly reset, empty ``core`` schema."""
    with connect(settings) as connection:
        reset_core(connection)
        yield connection


@pytest.fixture
def seeded(
    core_conn: psycopg.Connection[dict[str, Any]],
) -> psycopg.Connection[dict[str, Any]]:
    """Master rows, one case, and documents for the rule tests.

    - ``PO-01`` (purchase order) drafted by the digital employee ``DE-1``, with
      approval ``APR-01`` requested by ``DE-1`` and routed to ``CACC-01``.
    - ``QUOTE-01`` (supplier quote) priced ``ITEM-01`` at 48000; ``PO-02`` names it as
      its source document (``source_doc_id``).
    - ``PAY-01`` (payment request) drafted by person ``EMP-PREP``, with approval
      ``APR-02`` requested by person ``EMP-REQ`` and routed to ``CACC-01``, and
      payment ``PMT-01`` waiting to be paid: 500000 (PAY-01's ``total_amount``, one
      line ``PAY-01-0``) to ``SUP-01``'s account ``0011``.
    - Money sources: ``EMP-PREP`` earns ``salary`` 12000000 (a master money base);
      ``core.money_source`` holds 2500000 for case ``CASE-01`` and 7777000 for a
      second case ``CASE-02``.
    """
    c = core_conn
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
        " ('ITEM-01', 'Steel', 'kg', 'goods', 50000),"
        " ('ITEM-02', 'Pipe', 'piece', 'goods', 30000)"
    )
    c.execute(
        "INSERT INTO core.employee (employee_id, full_name, department, job_title, salary, status)"
        " VALUES ('EMP-PREP', 'Nguyen A', 'Accounting', 'Accountant', 12000000, 'Active')"
    )
    c.execute(
        "INSERT INTO core.budget (budget_id, department, period, budget_limit)"
        " VALUES ('BUD-01', 'Accounting', '2026-Q4', 100000000)"
    )
    c.execute("INSERT INTO core.kb_article VALUES ('KB-01', 'Purchasing procedure', 'purchasing')")
    c.execute(
        "INSERT INTO core.document (doc_id, doc_type, case_id, partner_id, source_doc_id,"
        " created_by,"
        " status, currency) VALUES"
        " ('PO-01', 'purchase_order', 'CASE-01', 'SUP-01', NULL, 'DE-1', 'Pending approval',"
        " 'VND'),"
        " ('QUOTE-01', 'quotation', 'CASE-01', 'SUP-01', NULL, 'SUP-01', 'Completed', 'VND'),"
        " ('PO-02', 'purchase_order', 'CASE-01', 'SUP-01', 'QUOTE-01', 'DE-1', 'Draft', 'VND'),"
        " ('PAY-01', 'payment_request', 'CASE-01', 'SUP-01', 'PO-01', 'EMP-PREP', 'Pending"
        " approval',"
        " 'VND')"
    )
    c.execute(
        "INSERT INTO core.document_line (line_id, doc_id, item_id, quantity, unit_price) VALUES"
        " ('QUOTE-01-1', 'QUOTE-01', 'ITEM-01', 10, 48000),"
        " ('PO-01-1', 'PO-01', 'ITEM-01', 10, 50000),"
        " ('PAY-01-0', 'PAY-01', 'ITEM-01', 10, 50000)"
    )
    c.execute("UPDATE core.document SET total_amount = 500000 WHERE doc_id = 'PAY-01'")
    c.execute(
        "INSERT INTO core.approval (approval_id, case_id, doc_id, approval_type, requested_by,"
        " approver, status) VALUES"
        " ('APR-01', 'CASE-01', 'PO-01', 'purchase_order', 'DE-1', 'CACC-01', 'Pending approval'),"
        " ('APR-02', 'CASE-01', 'PAY-01', 'payment_request', 'EMP-REQ', 'CACC-01', 'Pending"
        " approval')"
    )
    c.execute(
        "INSERT INTO core.payment (payment_id, doc_id, amount, payee_account, status)"
        " VALUES ('PMT-01', 'PAY-01', 500000, '0011', 'Awaiting payment')"
    )
    c.execute(
        "INSERT INTO core.money_source (case_id, name, value) VALUES"
        " ('CASE-01', 'allowance', 2500000), ('CASE-02', 'other', 7777000)"
    )
    c.commit()
    return c
