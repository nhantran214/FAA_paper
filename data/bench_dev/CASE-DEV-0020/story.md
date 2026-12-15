# Paying a Bangkok hotel bill in US dollars after a sourcing trip, with an exchange-rate difference

SG Home Retail JSC runs 18 houseware stores in Ho Chi Minh City with about 450 employees. From 14/04/2026 to 18/04/2026, two buyers, EMP-15 (trip leader, role OPS-PUR) and EMP-16, travelled to Bangkok to meet suppliers of private-label houseware. The hotel VEND-01 invoiced the company in US dollars, payable by bank transfer within 10 days. Accounting must convert the foreign-currency document into Vietnamese dong at the right rate and handle the exchange-rate difference at payment.

## Events

1. COORD opens the case for the Bangkok travel expenses.
2. VEND-01 sends invoice PINV-01 on 18/04/2026: 8 room-nights (2 rooms x 4 nights) x USD 95 = USD 760, with no Vietnamese VAT. The invoice is booked at the company bank's selling rate on 18/04/2026 of 26,410 VND/USD, which is 2,508,950 VND per night and 20,071,600 VND for the whole invoice.
3. OPS-PUR drafts travel expense claim TRV-01 for the hotel cost, 20,071,600 VND, with invoice PINV-01 attached.
4. DE-ACC calculates the foreign-currency total of USD 760 and confirms that TRV-01 is converted at the rate of the invoice date.
5. DE-ACC sends TRV-01 for approval as APR-01. The value is not more than 30,000,000 VND, so the approver is HEAD-PUR, and HEAD-PUR approved it.
6. On the payment date, 28/04/2026, the bank's selling rate is 26,535 VND/USD. DE-ACC calculates the amount to pay as 760 x 26,535 = 20,166,600 VND, an exchange-rate difference of 95,000 VND against the booked value.
7. DE-ACC flags PINV-01 because of the exchange-rate difference at payment: the 95,000 VND is an exchange loss, recorded as a financial expense and not as travel cost. The difference is about 0.47% of the booked value, below the 2% threshold, so payment continues.
8. DE-ACC drafts payment request PREQ-01 with two lines: the booked value of 20,071,600 VND and the exchange-rate difference of 95,000 VND, total 20,166,600 VND; it is submitted for approval as APR-02, and CACC approved it.
9. DE-ACC pays PAY-01 for 20,166,600 VND (equivalent to USD 760) into the registered account 2087754613 of VEND-01.
10. DE-ACC moves PINV-01 to Completed and COORD closes the case.

## Applicable rules

- KB-01: a travel expense claim up to 30,000,000 VND is approved by HEAD-PUR, above that by DIR; a payment request up to 50,000,000 VND is approved by CACC, above that by DIR; the drafter or the person who submits for approval never approves their own request; money is transferred only to the registered account.
- KB-02: a foreign-currency document is converted at the company bank's selling rate on the document date. At payment it is converted again at the rate on the payment date; the difference is recorded as financial expense or financial income.
- KB-02: if the exchange-rate difference exceeds 2% of the booked value (caps.exchange_difference_max = 0.02), payment is put on hold until CACC reconfirms the rate.
