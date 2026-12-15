# Handling the write-off of damaged goods at a freight forwarding company's warehouse

Minh Hai Transport Co., Ltd. has about 70 employees and 4 distribution centers, and transports consumer goods for retail chains. Its Ho Chi Minh City warehouse holds engine oil (ITEM-01, 18-liter cans) for maintaining the company's vehicle fleet. After a forklift collision, some cans were damaged and have to be written off. During reconciliation, the book stock does not match the physical count. The company may write off only the damaged goods covered by a report; the remaining difference must have its cause found and be adjusted with approval.

## Events

1. COORD-PUR opens the case "Resolving the stock data discrepancy for damaged goods".
2. KEEPER-WH draws up report RPT-DMG-001 dated 05/12/2026: 6 cans of motor oil ITEM-01 dented and leaking after a forklift collision, no longer usable.
3. KEEPER-WH counts the stock on 08/12/2026 and draws up stock count sheet SC-001: 112 intact cans, not counting the 6 damaged cans.
4. DE-ACC reconciles: the book stock shows 120 cans, so after deducting the 6 damaged cans there should be 114, but only 112 cans are actually there. DE-ACC flags SC-001 because 2 cans are missing for an unknown reason, and these 2 cans must not be included in the write-off.
5. KEEPER-WH draws up write-off slip GI-WO-001 from RPT-DMG-001: exactly 6 cans, unit price VND 1,450,000 per can, no value added tax; value VND 8,700,000.
6. DE-ACC submits approval request APR-001 (type damaged_stock_adjustment) for GI-WO-001; per the rules, APR-001 is routed to CACC-PUR.
7. COORD-PUR waits for CACC-PUR to decide APR-001. The goods have not been destroyed, the book stock has not been reduced, and the 2 missing cans are still waiting for their cause to be found.

## Applicable rules

- KB-01: book stock minus damaged goods must equal the physical count exactly, with no tolerance; a difference of unknown cause must not be put into the write-off slip.
- KB-02, approval type damaged_stock_adjustment: a single fixed approver, CACC-PUR (Chief Accountant); the person who drafts the slip and the person who submits the request may not approve their own request; until a decision is made, the goods are not destroyed.
