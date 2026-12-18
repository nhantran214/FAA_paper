# Transfer 200 truck cargo boxes from the Ho Chi Minh City warehouse to the Hanoi warehouse

Hong Minh Transport Company, with 150 employees, 30 trucks and 2 large warehouses, is carrying out the process of transferring 200 truck cargo boxes from the Ho Chi Minh City warehouse to the Hanoi warehouse at the request of the Hanoi storekeeper. This is a regular activity in managing and distributing domestic goods, ensuring efficiency and compliance with regulations.

## Events

1. **COORD** starts the process with the title "Transfer 200 truck cargo boxes from the Ho Chi Minh City warehouse to the Hanoi warehouse".
2. **DE-ACC** creates goods issue note **GI-TRANSFER-01**, recording 200 truck cargo boxes at a unit price of 250,000 VND/carton, with 10% VAT (25,000 VND/carton).
3. **DE-ACC** requests approval **APR-TRANSFER-01** for goods issue note **GI-TRANSFER-01**.
4. **DE-ACC** checks the quantity of 200 cartons against the stock transfer limit of 200, no warning is raised.
5. **HEAD-WH** approves request **APR-TRANSFER-01**.
6. **VTV** records successful transport from Ho Chi Minh City to Hanoi.
7. **STOREKEEPER-HN** creates goods receipt note **GRN-TRANSFER-01** recording 200 truck cargo boxes with no damage.
8. **COORD** ends the process with the reason "Stock transfer process completed successfully".

## Applicable rules

- **KB-01**: The stock transfer request approval procedure requires approval by **HEAD-WH** (Head of Ho Chi Minh City Warehouse), with a stock transfer limit of 200 units.

The process ensures transparency and compliance, with no exceptions or warnings occurring.
