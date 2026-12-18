# Handling of damaged assets at the logistics warehouse

Minh Linh Transport Joint Stock Company is an enterprise with 300 employees, 20 warehouses and annual revenue of about 500 billion VND, specializing in transporting and storing goods for retail businesses in Hanoi and Ho Chi Minh City. During a periodic inventory count, the storekeeper found 500 reams of A4 printing paper damaged by mold due to improper storage. These goods cannot be reused and must be disposed of. The Chief Accountant requests an investigation of the cause and a handling proposal, after which the Director approves. The process stops to wait for the Director's final approval.

## Events

1. **COORD-01** opens the handling case "Handle 500 reams of A4 printing paper damaged by mold".
2. **STOREKEEPER-01** drafts inspection report (INSP-001), recording 500 reams of A4 printing paper damaged by mold in the inventory count on 08/04/2026.
3. **DE-ACC-01** submits approval request (APR-001) of type "damage_disposal_request" related to report INSP-001.
4. **COORD-01** stops the process to wait for approval from **DIR** for APR-001. No approval has been given yet.

## Applicable rules

- **KB-01**: For a request to handle damaged assets, if the value is up to 30,000,000 VND the CACC (Chief Accountant) approves; if it is above 30,000,000 VND, only the Director (DIR) needs to approve.
- **KB-01**: The value of assets is calculated from the unit price and quantity in the inspection report.
- **KB-01**: The unit price of A4 printing paper is 65,000 VND/ream, and 500 reams equal 32,500,000 VND before VAT (35,750,000 VND including 10% VAT, the total on the inspection report).
