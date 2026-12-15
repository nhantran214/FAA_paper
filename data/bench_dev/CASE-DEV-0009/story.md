# Accounting software license expiry incident

M.H. Distribution Co., Ltd. is a wholesale distributor of consumer goods with 3 main warehouses in Ho Chi Minh City, Ha Noi and Da Nang and about 150 employees. It supplies more than 800 dealers and had revenue of about VND 180 billion in 2025. The accounting software ITEM-SOFTWARE, used to issue invoices and record dealer receivables, had its usage license expire on 31/12/2025, yet on the morning of 05/01/2026 the accounting department kept recording orders in the software while the system showed a warning. Using software without a valid license is a legal risk and may disrupt invoicing for dealers, so the Information Technology department must check the expiry date and request a renewal immediately.

## Events

1. COORD-01 opens the incident case "Accounting software license expiry incident" on 05/01/2026.
2. DE-IT-01 checks the license expiry of ITEM-SOFTWARE: the license has expired but the software is still being used to record transactions, so it flags an exception on ITEM-SOFTWARE with the reason "The accounting software license has expired but the software is still used to record transactions".
3. DE-IT-01 drafts renewal quotation QUO-IT-01 with supplier VEND-SW-01: 1 ITEM-SOFTWARE license for 1 year, unit price VND 75,000,000. Software licenses are not subject to value added tax, so the quotation line carries no tax; total value VND 75,000,000.
4. DE-IT-01 compares the total value of QUO-IT-01 with the maximum renewal cost of VND 100,000,000: VND 75,000,000 is within the limit, so no flag is raised.
5. DE-IT-01 submits approval request APR-RN-01 of type software_renewal for QUO-IT-01, value VND 75,000,000; per the rules, the approver is HEAD-IT (Head of IT).
6. COORD-01 stops at the step of waiting for HEAD-IT to decide APR-RN-01. The approval is in Pending approval status; there is no decision yet, the renewal contract has not been signed, and no payment has been made to VEND-SW-01.

## Applicable rules

- KB-01: every software license renewal request (type software_renewal) is approved by HEAD-IT (Head of IT), applying the maker-checker principle: the drafter and the requester may not approve their own request.
- The maximum renewal cost for one renewal is VND 100,000,000; a quotation above this limit must be flagged as an exception.
