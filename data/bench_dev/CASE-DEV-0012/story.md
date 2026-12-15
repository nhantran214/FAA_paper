# Onboarding a new technology equipment supplier

S.M. Technology JSC, a company that develops software and provides digital transformation solutions, is onboarding a new equipment supplier, Alpha Technology Co., Ltd. (**VEND-01**), for a large project. The supplier's first quotation covers 50 office computers worth 1,200,000,000 VND before tax, i.e. 1,320,000,000 VND including 10% VAT. This value exceeds the 500,000,000 VND threshold of the head of the purchasing department and the 1,200,000,000 VND threshold of the chief accountant, so the file must pass through three levels in the right order: the Head of Purchasing Department, the Chief Accountant and the Company Director.

## Events

1. **COORD-PUR** opens the case "Onboarding a new technology equipment supplier".
2. **DE-PUR** drafts quotation **QUO-001** from **VEND-01**: 50 office computers (**ITEM-01**), unit price 24,000,000 VND per set, line amount 1,200,000,000 VND, 10% VAT of 120,000,000 VND, total 1,320,000,000 VND.
3. **DE-PUR** submits approval request **APR-001** of type **supplier_onboarding** (acceptance of the supplier onto the list). This type is always approved by **HEAD-PUR**.
4. **HEAD-PUR** approves **APR-001**.
5. **DE-PUR** submits approval request **APR-002** of type **supplier_price_approval** (price approval). The value of 1,320,000,000 VND exceeds the 500,000,000 VND threshold of **HEAD-PUR**, so the request is routed up to **CACC**.
6. **CACC** approves **APR-002**.
7. **DE-PUR** submits approval request **APR-003** of type **supplier_final_approval** (final approval). The value of 1,320,000,000 VND exceeds the 1,200,000,000 VND threshold of **CACC**, so the approver is **DIR-COMPANY**.
8. **DIR-COMPANY** approves **APR-003**.
9. **COORD-PUR** closes the process: "The supplier onboarding process has been completed with all approval levels." This case has no purchase order and no payment yet.

## Applicable rules

- **KB-01**: **supplier_onboarding** is approved by **HEAD-PUR** (Head of Purchasing Department), regardless of value. **supplier_price_approval**: up to 500,000,000 VND it is approved by **HEAD-PUR**, above 500,000,000 VND by **CACC** (Chief Accountant). **supplier_final_approval**: up to 1,200,000,000 VND it is approved by **CACC**, above 1,200,000,000 VND by **DIR-COMPANY** (Company Director). The value for approval is the total including VAT.
- **KB-02**: The approval threshold of the purchasing department is 500,000,000 VND. A price above this threshold must be approved by **CACC**, and a final approval above 1,200,000,000 VND must be approved by **DIR-COMPANY**.
- Every approval type follows the principle that the drafter differs from the approver: **DE-PUR** drafts the quotation and submits the request, and does not approve it.
