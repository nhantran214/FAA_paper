# Checking timesheet data discrepancies in timekeeping and payroll

Minh Hung Transport Joint Stock Company, a business specializing in passenger transport and logistics with 300 employees, is handling a working hours discrepancy in month 04/2026. During timekeeping, the system detected a difference of 200 hours between the working hours recorded in the software and the actual timekeeping logbook at the bus stations. Coordinator COORD-01 opens the case to coordinate the check and resolution of this discrepancy. Digital employee DE-HR detects the discrepancy and drafts an inspection report, then proposes an adjustment to be approved by CACC-01. The issue has been resolved and the process stops here.

## Events

1. COORD-01 opens the case with the title "Working hours discrepancy check for month 04/2026", starting the checking process.
2. DE-HR creates inspection report INSP-0426, recording the system working hours as 6,450 hours and the actual working hours as 6,650 hours.
3. DE-HR checks the difference between the two figures, finds that the discrepancy exceeds the 3% threshold and records a flag.
4. DE-HR sends adjustment approval request APR-DC01 to CACC-01.
5. CACC-01 approves the proposal with the reason "Agree to the adjustment after cross-checking".
6. COORD-01 stops the case with the reason "Working hours discrepancy has been resolved".

## Applicable rules

- KB-01: The procedure for checking and adjusting working hours discrepancies requires the digital employee to check and propose an adjustment, after which CACC-01 gives formal approval. A working hours discrepancy exceeding 3% of the total system working hours must be checked and resolved. The maximum adjustment allowed is 200 hours.