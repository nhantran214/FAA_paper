# Inventory count detects damaged and lost assets

An Phat Distribution Co., Ltd., with 120 employees, 30 retail stores and annual revenue of 200 billion VND, is carrying out an inventory count at its central warehouse. During the count, the storekeeper found 400 packs of laundry detergent missing or damaged compared with the book record of 3,000 packs. The handling of these assets must be inspected and approved in accordance with regulations, but the variance rate exceeds the allowed limit, so the process stops to wait for approval.

## Events

1. **COORD-01** opens the inventory count case, creating the title “Inventory count detects damaged and lost assets”.
2. **STOREKEEPER** drafts inspection report **INSP-001**, recording 200 packs of damaged laundry detergent.
3. **STOREKEEPER** drafts inspection report **INSP-003**, recording 200 packs of missing laundry detergent.
4. **DE-ACC** checks and calculates the variance rate between the total number of missing and damaged products (400 packs) and the book inventory (3,000 packs). The variance rate is 13.3%, exceeding the 2% limit allowed by regulation.
5. **DE-ACC** records an exception (the inventory variance exceeds the 2% tolerance rate, including both damaged and missing goods) and requests verification of the cause before the disposal is approved.
6. **DE-ACC** drafts disposal record **DISP-002** for the 200 packs of damaged laundry detergent.
7. **DE-ACC** requests approval for handling the damaged goods through **APR-001**.
8. **COORD-01** stops the process, waiting for **CACC** to approve **APR-001**. There is currently no response from the approver.

## Applicable rules

- **KB-01**: Procedure for handling damaged and missing goods: damaged goods are disposed of, and missing goods must have responsibility determined and be handled in accordance with regulations. Approval of the disposal of damaged goods may only be given after inspection and confirmation that the variance does not exceed 2% of book inventory. The approver is **CACC** (Chief Accountant).
