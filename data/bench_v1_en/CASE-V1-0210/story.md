# Purchase warehouse management software for an information technology company

Viet Software Joint Stock Company (50 employees, office in Ho Chi Minh City) is purchasing warehouse management software from supplier SUP-01. The transaction has a total value of 50,000,000 VND, but the supplier delivered 10 days later than the deadline in the contract. This causes a problem in the payment process, because under the contract there will be compensation of 10% of the transaction value. The system detected the delay and requires approval from the competent level before payment.

## Events

1. **COORD-01** Opened the purchasing case, creating the transaction file with the title "Purchase warehouse management software from SUP-01".
2. **DE-PUR** Drafted a purchase order (PO-001) for 1 set of warehouse management software from SUP-01.
3. **SUP-01** Delivered the goods (waybill SHIP-001) on 30/03/2026, 10 days later than the committed delivery date of 20/03/2026.
4. **DE-PUR** Checked the delivery date and detected the delay, recorded 10 days of delay, and noted the issue.
5. **DE-PUR** Recorded the purchase invoice (INV-001) from SUP-01 and checked it against purchase order PO-001 and waybill SHIP-001.
6. **DE-PUR** Calculated the 10% compensation (5,000,000 VND) under the contract and created a payment request (PAY-001) with a total amount of 49,500,000 VND (45,000,000 VND after deducting the compensation of 5,000,000 VND plus 10% VAT of 4,500,000 VND).
7. **DE-PUR** Requested approval of the payment request (APR-002) from **CACC-01**.
8. **COORD-01** Waited for **CACC-01** to approve payment request APR-002.

## Applicable rules

- **KB-001**: The payment approval procedure for late delivery requires the Chief Accountant (CACC-01) to approve the payment request (payment_request) with a value not exceeding 50,000,000 VND and a price deviation of no more than 2%. The payment request must be accompanied by the invoice and waybill that have been reconciled.
- **payment_request**: Requires maker-checker; the approver is **CACC-01**.
- **payout_max**: 50,000,000 VND.
- **VAT_10**: Value-added tax applied at 10%.
