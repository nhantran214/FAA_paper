# Customer returns a sales management software licence

M.H. Technology JSC is a software company of about 150 employees in Ho Chi Minh City that develops and sells sales management software for small businesses and household businesses. Customer CUST-01 (Business Solutions Co., Ltd.) bought 1 set of licence ITEM-SW-01 at 2,000,000 VND, but found that the software did not fit its needs and asked to return it while the licence was not yet activated and still within the return period. This is an ordinary return: the documents, quantities, amounts and approvals all match, and the process runs through to refunding the customer with no exception.

## Events

1. COORD-01 opens the case "Customer returns a sales management software licence".
2. OPS-HEAD-CS-01, a customer care officer, records the request from CUST-01 and draws up return form PDR-2026-03001: return of 1 set of ITEM-SW-01.
3. CUST-01 sends a copy of sales invoice INV-2026-03001 for the purchase: 1 set of ITEM-SW-01 at a unit price of 2,000,000 VND; software licences are not subject to value added tax, so the invoice total is 2,000,000 VND.
4. OPS-HEAD-CS-01 draws up sales order SO-2026-03001 recording the original sale (1 set of ITEM-SW-01) as the basis for reconciliation.
5. DE-CS-01 reconciles INV-2026-03001 with SO-2026-03001 and PDR-2026-03001: the quantity and unit price match, and the invoice is marked Matched.
6. DE-CS-01 submits approval request APR-RET-03001 (type return_claim) for PDR-2026-03001; HEAD-CS-01 approves: Approved.
7. DE-CS-01 drafts refund payment request RF-2026-03001 for CUST-01, based on PDR-2026-03001: 1 set of ITEM-SW-01, total 2,000,000 VND, then checks that the refund amount does not exceed the limit of 5,000,000 VND per refund.
8. DE-CS-01 submits approval request APR-REF-03001 (type refund_request) for RF-2026-03001, amount 2,000,000 VND; CACC-01 approves: Approved.
9. DE-CS-01 transfers refund PAY-2026-03001: 2,000,000 VND to the registered account 1234567890123456 of CUST-01.
10. COORD-01 closes the case with the reason "The refund process has been completed".

## Applicable rules

- KB-01: a return request (return_claim) is approved by HEAD-CS-01 (Head of Customer Care Department); a refund request (refund_request) is approved by CACC-01 (Chief Accountant); both follow the maker-checker principle, so the person who drafts and the person who submits the request do not approve it themselves.
- The refund limit is at most 5,000,000 VND per refund.
- When reconciling, the unit price on the invoice may differ from the sales order by at most 2%.
