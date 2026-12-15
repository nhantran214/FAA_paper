# Buying a server for a software company when the quotation is higher than the approved price

Viet Software Joint Stock Company is a software development company of about 50 employees in Ho Chi Minh City. The company needs to buy a 2U rack storage server (ITEM-01) for its internal development and testing environment. This is a fixed asset, and the price approved in the 2026 procurement budget is VND 160,000,000 excluding VAT. When supplier SUP-02 sent its quotation, the price was 15% higher than the approved price, so the company must reconcile it and ask for approval of the difference before placing the order.

## Events

1. COORD-03 opens the case "Buying a server for a software company when the quotation is higher than the approved price".
2. SUP-02 sends quotation QUO-001: 1 unit of ITEM-01, unit price VND 184,000,000 excluding VAT, VAT 10%.
3. DE-FAST drafts purchase order PO-001 for SUP-02 based on quotation QUO-001: 1 unit of ITEM-01 at the quoted unit price, VAT 10%. The total is VND 202,400,000.
4. DE-FAST compares the quoted price with the approved price of VND 160,000,000. The difference is VND 24,000,000, that is 15%, above the allowed 10%, so DE-FAST records a flag on QUO-001.
5. DE-FAST submits approval request APR-001 for PO-001, approval type purchase order, together with the price difference flag. The total of VND 202,400,000 exceeds VND 20,000,000, so APR-001 falls under the authority of DIR.
6. COORD-03 stops at the step of waiting for DIR to decide APR-001. At this point DIR has not decided, and there is no order placement or payment yet.

## Applicable rules

- KB-01: The difference between the quoted price and the approved price may not exceed 10% (caps.price_variance_max = 0.1). If it does, a flag must be recorded and the difference submitted for approval.
- KB-01: A purchase order (purchase_order) is approved by total amount including VAT: up to VND 20,000,000 by HEAD-FAST, above VND 20,000,000 by DIR. The drafter may not approve their own order.
