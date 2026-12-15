# Settling a store manager's cash advance when a repair invoice is claimed twice

HB Mart Retail JSC runs 24 convenience stores in Ha Noi with about 380 employees. On 01/03/2026 a burst water main flooded store 07. The store manager STORE-07 (employee EMP-07) received cash advance ADV-00 of 10,000,000 VND, transferred on 03/03/2026 as PAY-00, for urgent repairs. On 09/03/2026 she settled part of it with STL-00 (invoice 00001875 from VEND-01 for the cold-room compressor repair, 3,240,000 VND), which was offset against the advance. This run settles the rest; the risk is that an invoice that has already been settled gets paid a second time.

## Events

1. COORD opens the case to settle cash advance ADV-00 of the store 07 manager.
2. STORE-07 drafts final advance settlement STL-01 on 20/03/2026, with four VAT invoices at 8%: invoice 00001875 from VEND-01 (3,000,000 VND before tax), invoice 00000932 from VEND-02 for the shop-front lightbox sign repair (4,500,000 VND), invoice 00002410 from VEND-03 for post-flood cleaning (2,800,000 VND) and invoice 00000317 from VEND-04 for the ceiling lighting circuit repair (1,200,000 VND); 12,420,000 VND in total.
3. DE-ACC checks each invoice against earlier documents and finds that invoice 00001875 from VEND-01 was already settled on STL-00: STL-01 is flagged for a duplicate invoice. The other three invoices appear on no other document.
4. DE-ACC changes STL-01 to Cancelled and returns it to STORE-07.
5. STORE-07 redrafts the settlement as STL-02 with only the three invoices from VEND-02, VEND-03 and VEND-04, 9,180,000 VND in total (including 680,000 VND VAT).
6. DE-ACC sends STL-02 for approval as APR-01; because the amount is not above 20,000,000 VND, HEAD-OPS is the approver, and HEAD-OPS approves.
7. DE-ACC computes the remaining advance balance: 10,000,000 - 3,240,000 = 6,760,000 VND; the spending above the advance is 9,180,000 - 6,760,000 = 2,420,000 VND.
8. DE-ACC drafts payment request PRQ-01 to EMP-07 for 2,420,000 VND and sends it for approval as APR-02; CACC approves.
9. DE-ACC pays PAY-01, 2,420,000 VND, to the registered account 0451000387214 of EMP-07. Had the duplicate not been found, the company would have paid 5,660,000 VND, that is 3,240,000 VND twice.
10. DE-ACC changes ADV-00 to Completed and COORD closes the case.

## Applicable rules

- KB-01: an advance settlement up to 20,000,000 VND (VAT included) is approved by HEAD-OPS, above 20,000,000 VND by DIR; the approver may be neither the author nor the sender of the settlement.
- KB-01: the advance balance equals the advance less earlier settlements; spending above it is paid through a payment request approved by CACC up to 50,000,000 VND, above that by DIR, again with the rule that the author does not approve; money goes only to the registered account.
- KB-02: each invoice may be settled or paid only once; a document with a duplicate invoice is flagged, cancelled and redrafted without that invoice.
- VAT on the 2026 repair and cleaning invoices is at VAT_8.
