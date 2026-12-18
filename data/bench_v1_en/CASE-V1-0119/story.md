# Transfer digestive enzymes from the Ho Chi Minh City warehouse to the Hanoi warehouse

Hoa Da Pharmaceutical Co., Ltd., a business specializing in producing and distributing essential pharmaceutical products nationwide, has just completed the process of transferring 200 boxes of digestive enzymes from the Ho Chi Minh City warehouse to the Hanoi warehouse. This is a regular activity to balance inventory between warehouses and meet supply demand in different regions. The total transfer value is 80,000,000 VND, which is below the Chief Accountant's approval limit, so the process was approved quickly and no VAT was incurred.

## Events

1. **COORD** Opens the case with the title "Transfer digestive enzymes from the Ho Chi Minh City warehouse to the Hanoi warehouse".
2. **STOREKEEPER-SG** Creates internal goods issue note (GI-001), recording 200 boxes of digestive enzymes at a unit price of 400,000 VND/box.
3. **DE-WH** Requests approval (APR-001) for the internal goods issue note, checking the condition "the drafter is different from the approver".
4. **DE-WH** Checks the roles of the drafter (STOREKEEPER-SG) and the approver (CACC), confirming they are not the same.
5. **CACC** Approves the request with the reason "Quantity and value are below the approval limit".
6. **STOREKEEPER-HN** Creates goods receipt note (GRN-001) at the Hanoi warehouse, recording receipt of the full 200 boxes of digestive enzymes.
7. **DE-WH** Checks the quantity match between the goods issue note (GI-001) and the goods receipt note (GRN-001); the result is a match.
8. **COORD** Ends the process with the reason "Stock transfer process completed".

## Applicable rules

- **KB-AP-01**: The internal goods issue approval procedure requires the drafter to be different from the approver, and the Chief Accountant approves internal goods issue notes valued below 100,000,000 VND per document.
