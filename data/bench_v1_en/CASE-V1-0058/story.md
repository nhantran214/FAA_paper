# Month-end close finds discrepancy in fixed asset data

Hung Linh Transport Joint Stock Company, a business operating in logistics and freight transport, with 150 employees and 20 trucks, has just found a discrepancy between the fixed asset ledger and the actual stock count report at the end of March 2026. The period-end check shows that 2 trucks were recorded incorrectly in the accounting books, affecting the accuracy of the financial statements. The adjustment process was initiated to ensure the books reflect the actual state of the assets.

## Events

1. **COORD-ACC** opens the case "Month-end close finds discrepancy in fixed asset data".
2. **DE-ACC** drafts a stock count sheet (SCS-001) recording 20 trucks in use according to the books.
3. **STOREKEEPER** provides a stock count sheet (SCS-002) showing that only 18 trucks are actually on the list in use.
4. **DE-ACC** compares the actual quantity (18) with the books (20) and detects a discrepancy. The system records a warning.
5. **DE-ACC** cross-checks and drafts the disposal record (DISP-001) for 2 trucks that have been disposed of but not yet reduced in the asset ledger.
6. **DE-ACC** sends an approval request (APR-001) to adjust the books.
7. **CACC** approves the request with the reason confirming 2 vehicles have been disposed of and agreeing to update the books.
8. **COORD-ACC** closes the case, recording that the discrepancy has been explained and corrected.

## Applicable rules

- **KB-01**: The fixed asset ledger adjustment procedure requires approval by the Chief Accountant (CACC) whenever the actual count does not match the books.