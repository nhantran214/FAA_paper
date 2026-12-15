# Over-delivery on a stock transfer from the central warehouse to the Can Tho branch

MP Distribution JSC has about 320 employees and distributes fast-moving consumer goods (instant noodles, cooking oil, laundry detergent) to about 2,500 grocery stores in the Mekong Delta. Goods are received at the central warehouse in Binh Duong and then transferred internally to the Can Tho branch warehouse every week. On this transfer the central warehouse loaded one extra pallet of noodles on the truck, so the Can Tho warehouse received more than the quantity on the transfer slip. The company has to check whose goods the excess is and decide whether to keep it or send it back, so that the stock records at both sites match the physical goods.

## Events

1. COORD opens the case.
2. DE-WH drafts internal transfer slip GI-01 (goods issue with internal transport) from the Binh Duong central warehouse to the Can Tho warehouse: 400 cartons of noodles ITEM-01 (10 pallets) and 150 cartons of cooking oil ITEM-02 (3 pallets), valued at cost, total 116,700,000 VND, with no VAT invoice because it is an internal transfer.
3. DE-WH submits APR-01 (type stock_transfer); HEAD-WH approves APR-01.
4. The carrier CARR-01 issues waybill WB-01: a 15-tonne truck left Binh Duong on 10/03/2026 carrying 14 sealed pallets, 1 more than the 13 pallets on GI-01.
5. KEEPER-WH-BR receives the goods on 11/03/2026 with the seal intact, counts each pallet and drafts goods receipt GR-01 for the quantities actually received: 440 cartons of ITEM-01 (11 pallets) and 150 cartons of ITEM-02.
6. DE-WH compares GR-01 with GI-01 item by item. ITEM-01 was received at 440 cartons against 400 on the transfer slip, 40 cartons over, so DE-WH flags GR-01. ITEM-02 matches at 150 cartons, with no flag.
7. KEEPER-WH-CEN does a spot count of the noodle location at the central warehouse and drafts count sheet SC-01: actual stock is 40 cartons less than the book, because the picker loaded one pallet too many. The extra goods belong to the company, not to a third party.
8. Noodle stock in Can Tho covers less than one week of sales, and sending a pallet back would need a separate truck run of about 170 km. So DE-WH drafts supplementary transfer slip GI-02 for 40 cartons of ITEM-01, worth 4,200,000 VND at cost, and submits APR-02 (type transfer_adjustment). The approved GI-01 stays as it is and is not edited.
9. The value of 4,200,000 VND does not exceed 20,000,000 VND, so HEAD-WH is the approver; HEAD-WH approves APR-02, the 40 cartons stay in Can Tho and the central warehouse books them out.
10. DE-WH moves GR-01 to "Completed".
11. COORD closes the case: the Can Tho warehouse books in 440 cartons of ITEM-01 and 150 cartons of ITEM-02 under GI-01 and GI-02, and the stock records at both sites match the physical goods. There is no payment in this case.

## Applicable rules

- KB-01: every internal transfer slip is approved by HEAD-WH (type stock_transfer) before the goods leave; the drafter and the person who submits it never approve; the receiving warehouse records the goods receipt from the actual count.
- KB-02: every difference between the goods receipt and the transfer slip must be flagged; goods delivered over the slip are returned or kept under a supplementary transfer slip, and the original slip is not edited.
- KB-02, transfer adjustment (transfer_adjustment): HEAD-WH approves up to 20,000,000 VND at cost, above that DIR approves.
