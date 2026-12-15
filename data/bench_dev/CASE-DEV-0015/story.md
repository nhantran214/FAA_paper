# Month-end receivables reconciliation and handling of an overdue debt

Alpha Software JSC is a company with 200 employees in Ho Chi Minh City that develops and supplies business management software for small and medium-sized enterprises in Viet Nam. At the April 2026 period close (30/04/2026), the digital accounting employee DE-ACC reviews the aging of receivables and finds that invoice INV-001 of customer CUS-001 is past its payment due date. Reconciling receivables and handling overdue debt is an important part of financial control, ensuring a stable cash flow and compliance with company policy.

## Events

1. **COORD-FIN** starts the process with the title "Receivables reconciliation for CUS-001 and overdue debt handling".
2. **DE-ACC** checks the number of days overdue of invoice INV-001 (10 sets of software ITEM-001, total 200,000,000 VND, not subject to VAT, issued on 10/02/2026, payment due 10/03/2026, not yet collected). As of 30/04/2026 the debt is 51 days overdue, above the 30-day threshold of the receivables policy, so DE-ACC raises an exception flag for CUS-001.
3. **DE-ACC** drafts request document **DEBT-001** linked to customer CUS-001 and invoice INV-001, asking to send a formal payment reminder to the customer.
4. **DE-ACC** submits approval **APR-001** (type overdue debt handling) to the chief accountant **CACC-01** under the receivables policy.
5. **COORD-FIN** pauses the process to wait for **CACC-01** to decide APR-001. At this point, request DEBT-001 is still pending approval, no payment reminder has been sent, and no collection or payment has occurred. Once approved, the sales employee in charge of the customer (EMP-SAL-01) will contact CUS-001 to chase the payment.

## Applicable rules

- **KB-001**: Overdue receivables handling policy: when a customer's number of days past due is greater than or equal to 30 days, the chief accountant (CACC-01) must review and approve the overdue debt handling under the process. Approval of overdue debt handling has a single level, CACC-01, with no value threshold.
