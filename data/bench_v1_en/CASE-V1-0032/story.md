# Overdue payment of a sales invoice by a customer

Minh Anh Distribution Company Limited, with 30 employees and 15 stores in Ho Chi Minh City and neighboring provinces, supplies office equipment and consumables to businesses. In this process, the company found that sales invoice INV-25 to customer CUS-01 is 38 days overdue for payment. The accounting department identified this and asked the Finance Director to approve a handling measure, but the process is currently stopped, waiting for approval. The invoice value is 6,050,000 VND (5,500,000 + VAT 550,000), and debt collection or the credit sales lock is blocked until the Finance Director makes a decision.

## Events

1. **COORD-01** Opens the case from the overdue receivable information, INV-25.
2. **DE-ACC** Checks invoice INV-25, determines that CUS-01 is 38 days overdue, and REQ-001 is created to request handling.
3. **DE-ACC** Creates approval request APR-001 for the Finance Director (DIR).
4. **DE-ACC** Sends a notification of the approval request to CUS-01, but this step is blocked because APR-001 has not yet been approved.
5. **COORD-01** Stops the process at step S05, waiting for approval from the Finance Director (DIR). No decision has been made yet.

## Applicable rules

- **KB-01**: The procedure for handling receivables overdue by 30 days or more requires approval by the Finance Director (DIR). The maximum receivables handling limit is 500,000,000 VND and 420,000,000 VND has been used.
