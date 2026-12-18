# Handling a duplicate invoice when paying a printing paper supplier

Hung Vuong Stationery Joint Stock Company, a business supplying stationery and printing equipment with 30 stores in Hanoi and Ho Chi Minh City, is processing an invoice for the purchase of 100 reams of A4 printing paper from the supplier CTTGIML. The supplier sent invoice PINV-001-2, which duplicates invoice PINV-001 that was paid earlier. The accounting digital employee (DE-ACC) detects the duplicate and flags an exception, blocking automatic payment; the process is currently stopped, waiting for the Chief Accountant (CACC) to review and approve.

## Events

1. **Coordinator** opens the process with the title "Handling duplicate invoice PINV-001 from SUP-01".
2. **CTTGIML** sends invoice PINV-001-2, requesting payment for 100 reams of A4 printing paper.
3. **DE-ACC** creates payment request PRQ-001 from invoice PINV-001-2, requesting payment of 7,150,000 VND (including 10% VAT).
4. **DE-ACC** detects that invoice PINV-001-2 duplicates PINV-001, which was already paid, and marks it as an exception.
5. **DE-ACC** submits payment request PRQ-001 to the Chief Accountant for approval.
6. **DE-ACC** requests payment of the amount from payment request PRQ-001, but it is refused because approval is pending.
7. **Coordinator** stops the process to wait for approval of the payment request approval form from the **Chief Accountant**.