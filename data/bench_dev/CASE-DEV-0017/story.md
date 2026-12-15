# Truck tyre purchase with a supplier request to change its bank account

HP Transport JSC in Hai Phong has about 140 employees and 60 container tractor heads, carrying goods between Dinh Vu port and the industrial zones of northern Vietnam. In March 2026 the company buys 40 truck tyres from supplier VEND-01 under its regular tyre replacement plan. Right after sending its invoice, the supplier sends a letter asking to be paid into a new account. This kind of request is easily abused for fraud, so the company must verify it through an independent channel and submit the account change to the director for approval; meanwhile, money may be paid only to the account registered in the supplier record.

## Events

1. COORD opens the case.
2. DE-PUR drafts purchase order PO-01: 40 tyres ITEM-01 (radial tyre 11R22.5) from VEND-01, unit price 6,350,000 VND, VAT 10%, 279,400,000 VND in total.
3. DE-PUR submits it for approval as APR-01. Because the amount is above 100,000,000 VND, the purchase order is within the authority of DIR; DIR approves APR-01.
4. KEEPER-WH receives all 40 tyres at the Dinh Vu depot on 09/03/2026 and draws up goods receipt note GRN-01.
5. VEND-01 sends invoice VINV-01 on 09/03/2026 for the 40 tyres, due on 16/03/2026.
6. On 10/03/2026 VEND-01 sends letter REQ-01 asking that VINV-01 and later invoices be paid into a new account 19036688220011 at another bank, because it is moving its main bank.
7. DE-ACC reconciles VINV-01 with PO-01 and GRN-01: quantity and unit price match, result "Matched".
8. DE-ACC compares the account in letter REQ-01 with account 0031000456789 in the VEND-01 record, finds them different and raises a warning flag on REQ-01: nothing is paid to the new account before it is verified and approved.
9. On 11/03/2026 CACC calls the supplier back on the phone number in the file, not the number printed on the letter, and records verification VRF-01: the supplier's chief accountant confirmed the request and the new account number, and added that the old account stays open until 30/04/2026. DE-ACC records that the call-back confirmed the request.
10. DE-ACC submits the account change to DIR for approval as request APR-02 (type supplier_account_change).
11. DE-ACC drafts payment request PRQ-01 for invoice VINV-01, 279,400,000 VND, paid to the account on file, then submits it as APR-03. The amount does not exceed 300,000,000 VND, so CACC is the approver; CACC approves APR-03.
12. DE-ACC pays PAY-01: 279,400,000 VND to the registered account 0031000456789, on the invoice due date.
13. COORD stops to wait for the DIR decision on APR-02. At this point DIR has not decided, the supplier record has not been changed and no money has been transferred to the new account.

## Applicable rules

- KB-01: a request to change an account number must be verified by calling back the phone number in the file, then submitted to DIR for approval (type supplier_account_change; the author and the sender may not approve); until DIR approves and CACC updates the record, all payments go only to the registered account.
- KB-02, purchase order (purchase_order): HEAD-PUR approves up to 100,000,000 VND, above that DIR approves.
- KB-02, payment request (payment_request): CACC approves up to 300,000,000 VND, above that DIR approves.
- Only invoices reconciled with the purchase order and the goods receipt are paid; VAT follows VAT_10.
