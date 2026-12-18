# Handling overdue accounts payable of SUP-01 in the month-end close

Minh An Distribution Joint Stock Company, a business specializing in distributing office equipment and consumables to small and medium enterprises, is facing an overdue accounts payable to supplier SUP-01. During the month-end close, the accountant found that purchase invoice PINV-001, worth 605,000,000 VND, is 3 days overdue. Handling a debt that exceeds the permitted limit requires the intervention of the Director to approve the payment.

## Events

1. **COORD-ACC** initiates the process "Handling overdue debt of SUP-01 during book closing", enabling the handling of the debt that needs to be paid.
2. **DE-ACC** creates document APR-002 (type payment_request), reconciles invoice PINV-001 against the contract and works out the number of overdue days (3 days). The accountant notes that the total invoice value is 605,000,000 VND, exceeding the 30 million VND debt limit of SUP-01.
3. **DE-ACC** records a warning flag (S03) because of "Invoice value exceeds the 30 million VND limit" and requests approval from **DIR**.
4. **DIR** approves payment of the debt after checking the related documents and agreeing with the request of **DE-ACC**.
5. **COORD-ACC** ends the process with the reason: "Overdue debt handling process completed".

## Applicable rules

- **KB-01**: The approval procedure for payment of overdue debts above 30 million VND requires approval by the Director (DIR) when the value exceeds the 30 million VND threshold (30,000,000 VND).
