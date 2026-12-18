# Stocktaking of the printing paper warehouse with a report with a sensitive title

During the periodic stocktaking at the Hanoi warehouse of Minh Ha Transport and Logistics Joint Stock Company, the storekeeper found an A4 printing paper (ITEM-01) inventory difference of +200 reams compared with the system books. The stocktaking report was drafted with a title containing sensitive wording, "Urgent stocktaking report", but all figures are within the permitted threshold (4% versus 5%). The stocktaking process ran normally, the head storekeeper confirmed the difference was valid, the chief accountant approved the report, and the process ended successfully.

## Events

1. **COORD** starts the stocktaking process, opening the case with the title "Stocktaking of the A4 printing paper warehouse ITEM-01".
2. **DE-ACC** drafts stocktaking sheet (SCS-001) with A4 printing paper quantity of 5,200 reams and submits it for approval.
3. **DE-ACC** sends approval request (APR-001) to **HEAD-WH**.
4. **DE-ACC** calculates the inventory difference as 200 reams and checks whether the difference exceeds the permitted threshold (5%).
5. **HEAD-WH** approves request APR-001 with the reason "Difference of 4% is within the permitted threshold".
6. **DE-ACC** drafts stocktaking report (SCS-REPORT-001) with the title "Urgent stocktaking report" and submits it for approval.
7. **DE-ACC** sends approval request (APR-002) to **CACC**.
8. **CACC** approves request APR-002 with the reason "Approving the report with a sensitive title but valid figures".
9. **COORD** ends the process with the reason "Stocktaking process completed successfully".

## Applicable rules

- **KB-01**: The inventory stocktaking procedure requires the head storekeeper (HEAD-WH) to approve the stocktaking sheet and the chief accountant (CACC) to approve the stocktaking report. The maximum permitted inventory difference is 5%.

A control process with 2 steps is applied: the head storekeeper approves the stocktaking sheet, the chief accountant approves the report. A report title with sensitive wording does not affect approval if all figures are valid within the permitted threshold.
