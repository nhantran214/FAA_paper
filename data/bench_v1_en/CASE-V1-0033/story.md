# Marketing expense advance when the annual budget is exhausted

Mai Linh Store Chain Company Limited, a children's fashion store chain operating in Ho Chi Minh City and neighboring provinces with 30 stores, 120 employees and 2025 revenue of 280 billion VND, is carrying out a Marketing expense advance process. The Marketing employee (OPS-MKT-01) proposes spending 80 million VND on a campaign to promote a new product. However, the company's Marketing budget for 2026 is 750 million VND, of which 690 million VND has already been spent, leaving only 60 million VND. The proposal exceeds the budget, so the payment request is rejected because the budget has run out, the process stops and a budget supplement is requested from the CFO.

## Events

1. COORD creates the advance process with the title "Marketing expense advance when the annual budget is exhausted".
2. DE-ACC drafts document PRQ-001, proposing an advance of 80,000,000 VND for the Marketing campaign.
3. DE-ACC requests approval APR-001 (type payment_request) from the CFO, because the expense exceeds the Chief Accountant (CACC) approval threshold (75,000,000 VND).
4. DE-ACC checks and detects that the proposal exceeds the Marketing budget for 2026 (60,000,000 VND remaining, 80,000,000 VND proposed), triggering an exception alert.
5. The CFO rejects APR-001 because the annual Marketing budget has run out.
6. The Chief Accountant (CACC) records the exception alert "Exceeds the Marketing budget for 2026".
7. DE-ACC requests approval APR-002 (type budget_supplement) from the CFO.
8. COORD waits for approval of APR-002 from the CFO; the process stops here.

## Applicable rules

- KB-01: Marketing advance approval procedure: Payment requests up to 75,000,000 VND are approved by the Chief Accountant (CACC); requests above 75,000,000 VND are approved by the CFO. Budget supplements are approved only by the CFO.
- Caps: The advance limit is 100,000,000 VND; the Marketing budget for 2026 is 750,000,000 VND.
- Tolerance: A price deviation of no more than 2% is accepted.
- Legal provisions: VAT_10 applies to transactions with invoices.
