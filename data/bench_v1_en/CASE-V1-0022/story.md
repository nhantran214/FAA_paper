# Ordering ballpoint pens under a framework contract - Short delivery of 30 boxes

Minh Anh Stationery Co., Ltd, a business with 150 staff and 30 stationery stores nationwide, is carrying out purchasing under a framework contract. In this case, the company orders 500 boxes of ballpoint pens under the framework contract, at a unit price of 60,000 VND/box. However, on delivery only 470 boxes were received, 30 boxes short of the quantity ordered. The Storekeeper reports this discrepancy, and the system proposes paying for the quantity received while asking the supplier to make up the 30 missing boxes. The Chief Accountant approves the payment request to pay for the 470 boxes and handles the exception. The case stops after the payment is completed.

## Events

1. **COORD-MA** opens the case with the title "Ordering ballpoint pens under a framework contract - Short delivery of 30 boxes".
2. **DE-PUR** creates purchase order **PO-MA-2604** for 500 boxes of ballpoint pens from supplier **SUP-01**.
3. **STOREKEEPER** confirms receiving 470 boxes of ballpoint pens and creates goods receipt note **GRN-MA-2604**.
4. **DE-PUR** compares the quantity received with the quantity ordered, detects a shortage of 30 boxes, and records an exception.
5. **DE-PUR** records the exception "Short delivery of 30 boxes of ballpoint pens".
6. **DE-PUR** calculates the total amount to be paid (470 × 60,000 + VAT 10%) and creates payment request **PAY-MA-2604**.
7. **DE-PUR** submits approval request **APR-MA-2604** for payment request **PAY-MA-2604**.
8. **SUP-01** sends purchase invoice **VINV-MA-2604** for 470 boxes of ballpoint pens.
9. **DE-PUR** checks that invoice **VINV-MA-2604** matches the goods receipt note **GRN-MA-2604** (470 boxes received).
10. **CACC** approves payment request **PAY-MA-2604** under approval **APR-MA-2604** with a value of 31,020,000 VND.
11. **DE-PUR** makes the payment of 31,020,000 VND to **SUP-01**.
12. **COORD-MA** stops the case with the reason "Short delivery exception of 30 boxes handled and completed".

## Applicable rules

- **KB-01**: Payment request approval procedure: Payment requests up to 50,000,000 VND are approved by the **CACC** (Chief Accountant).
