# Onboarding a printing supplier exactly at the approval threshold

CCHSMV, a chain of bookstores and stationery shops with 15 stores and 45 employees, is carrying out the process of onboarding a new supplier specializing in children's books and reference books. The contract value is 55,000,000 VND (including VAT), exactly equal to the approval threshold of the Head of Purchasing. Approval on time ensures the supplier is added to the official partner list, helping the store chain supply products to customers steadily and with good quality.

## Events

1. **COORD-MV** opens the case with the title "Onboarding a printing supplier exactly at the approval threshold".
2. **DE-PUR-MV** creates contract record **CON-01-INFO** for supplier **SUP-01**, recording 2,000 copies of children's books (**ITEM-01**) at a unit price of 15,000 VND and 1,000 copies of reference books (**ITEM-02**) at a unit price of 20,000 VND. The record is subject to the VAT rate of 10% as required by regulation, so its total is 55,000,000 VND including 5,000,000 VND VAT.
3. **DE-PUR-MV** submits approval request **APR-SUP-01** (approval type supplier_info) for **CON-01-INFO** to approve the supplier information.
4. **HEAD-PUR-MV** reviews and approves **APR-SUP-01** with the reason: "Information is complete, the contract value is exactly at the approval threshold".
5. **COORD-MV** ends the process with the reason: "Supplier onboarding process completed".

## Applicable rules

- **KB-01**, new supplier onboarding procedure: The new supplier onboarding process includes collecting information, creating the file, sending it for approval and updating the official partner list when approved.
- **KB-02**, rules on the contract approval threshold: The contract approval threshold of the Head of Purchasing (HEAD-PUR-MV) is 55,000,000 VND (including VAT). The file may be approved only when the value does not exceed the threshold.
