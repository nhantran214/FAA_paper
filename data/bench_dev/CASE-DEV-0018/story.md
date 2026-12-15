# Rebar order that takes a contractor over its credit limit

A steel rebar distributor in Binh Duong (about 220 employees, selling to contractors and building-material shops in the Southeast region) quotes CUST-01, a construction company that buys about 30 tonnes of steel a month on 30-day payment terms with a credit limit of 800,000,000 VND. CUST-01 still owes two invoices that are not yet due: INV-00 (321,200,000 VND, due 20/12/2026) and INV-01 (188,760,000 VND, due 01/01/2027). The new order pushes its total outstanding debt over the limit. The company must hold the order and ask for approval of the excess before the goods are issued.

## Events

1. COORD opens the case for the quote and sales order of steel for CUST-01.
2. DE-SAL drafts quotation QUO-01 on 14/12/2026: 16 tonnes of ITEM-01 rebar at 14,600,000 VND per tonne and 6 tonnes of ITEM-02 wire rod at 14,300,000 VND per tonne, plus 10% value added tax, total 351,340,000 VND.
3. CUST-01 sends confirmation CONF-01 on 15/12/2026, accepting all of QUO-01 and asking for delivery on 17/12/2026.
4. DE-SAL drafts sales order SO-01 from QUO-01 with the same items and quantities, then moves QUO-01 to Completed.
5. DE-ACC adds up the unpaid sales invoices of CUST-01 (INV-00 and INV-01): current debt is 509,960,000 VND.
6. DE-ACC checks: 509,960,000 + 351,340,000 = 861,300,000 VND, which exceeds the credit limit of 800,000,000 VND. DE-ACC flags SO-01 and holds the order; no goods are issued yet.
7. DE-ACC calculates the excess over the limit: 61,300,000 VND. DE-SAL drafts request REQ-01 for a one-off excess over the limit for SO-01, with a value equal to the excess amount.
8. DE-SAL submits approval request APR-01 (type credit_limit_override). Because 61,300,000 VND is more than 50,000,000 VND, the request goes to DIR, not CACC.
9. DIR approves APR-01: a one-off excess for SO-01 only, because INV-00 is about to fall due and CUST-01 has always paid on time; no new order is released until INV-00 is paid.
10. DE-SAL notifies KEEPER-WH that REQ-01 is approved and SO-01 is released.
11. KEEPER-WH drafts goods issue note GI-01: 16 tonnes of ITEM-01 and 6 tonnes of ITEM-02 issued and delivered to the site in Di An on 17/12/2026, then moves GI-01 to Executed.
12. DE-ACC drafts sales invoice INV-02 for SO-01, total 351,340,000 VND, due 16/01/2027, and moves INV-02 to Executed. DE-SAL moves SO-01 to Executed.
13. COORD closes the case: order SO-01 has been delivered and invoiced under DIR's one-off credit-limit excess approval. Collection follows the 30-day terms; no payment is received in this run.

## Applicable rules

- KB-01: before a sales order is released, DE-ACC adds the customer's unpaid invoices to the total value of the new order (including tax) and compares the sum with the credit limit; if it exceeds the limit, the order is held, flagged and sent for approval.
- Credit-limit override approval (credit_limit_override), by the amount of the excess, with maker-checker (the drafter never approves): up to 50,000,000 VND approved by CACC; above 50,000,000 VND approved by DIR.
- KB-01: KEEPER-WH issues goods for a held order only after the approval is recorded and KEEPER-WH has been notified.
- KB-02: quotes use the list price per tonne plus 10% value added tax; a sales order is drafted from a quote the customer has accepted; invoices are payable within 30 days.
