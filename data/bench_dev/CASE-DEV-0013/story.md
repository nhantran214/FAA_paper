# Purchasing inventory management software under a framework contract

T.C. Information Technology JSC rolls out management solutions for retail customers and needs 50 inventory management software licenses for a project. The company places a call-off under the framework contract signed with the supplier Hop Tac Software JSC (**SUP-01**) on 05/01/2026, at a fixed unit price of 1,200,000 VND per license. Computer software is not subject to value added tax, so the total value of the call-off order is 60,000,000 VND, exactly equal to the 60,000,000 VND approval threshold of the Head of Purchasing. Under the rules, an order equal to the threshold still belongs to the **HEAD-PUR** tier: it must not be escalated to **DIR** and must not be blocked by mistake.

## Events

1. **COORD-PUR** opens the case "Purchase of 50 inventory management software licenses under a framework contract".
2. **DE-PUR** drafts purchase order **PO-PUR-01** to **SUP-01**: 50 inventory management software licenses (**ITEM-PUR-01**), unit price 1,200,000 VND per license under the framework contract, no value added tax, total 60,000,000 VND.
3. **DE-PUR** submits approval request **APR-PUR-01** of type **purchase_order** for order **PO-PUR-01**. The value of 60,000,000 VND equals exactly the maximum of the **HEAD-PUR** tier, so the request belongs to **HEAD-PUR**.
4. **HEAD-PUR** approves **APR-PUR-01** with the decision "Approved".
5. **SUP-01** hands over all 50 license activation codes. **DE-PUR** creates goods receipt **GRN-01** against order **PO-PUR-01**, recording 50 licenses received.
6. **DE-PUR** reconciles **GRN-01** with **PO-PUR-01**: the quantities match, result "Matched".
7. **COORD-PUR** ends the process with the reason "The purchasing process completed successfully". This case has no payment and no flag.

## Applicable rules

- **KB-01**: A purchase order (**purchase_order**) with a total value up to 60,000,000 VND is approved by **HEAD-PUR** (Head of Purchasing); above 60,000,000 VND it is approved by **DIR** (Director). An order of exactly 60,000,000 VND belongs to the **HEAD-PUR** tier.
- The person who drafts the order and submits the request (**DE-PUR**) must not approve the order themselves.
- In reconciliation, a price difference of at most 2% from the purchase order is accepted.
