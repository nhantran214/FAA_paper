# Cancelling a truck rental contract midway

Hai Linh Transport Company has 30 staff and 10 trucks, and carries domestic freight between Ho Chi Minh City and the Mekong Delta provinces. To serve a seasonal shipment for a customer, the legal department drafts a contract to rent 2 additional heavy trucks for 1 month from supplier SUP-GHX. After the contract has been approved but before it is signed, the customer cancels the shipment, so the company must cancel the rental contract midway and deal with the commitments already incurred with SUP-GHX without spending a single dong.

## Events

1. COORD-HL opens the case "Cancelling a truck rental contract midway".
2. DE-LEG drafts rental contract RENT-001 with SUP-GHX: 2 heavy trucks (ITEM-TRK1) for 1 month, unit price VND 18,000,000 per truck per month according to the catalog, value added tax 10%; total value VND 39,600,000.
3. DE-LEG submits approval request APR-001 (type rental_contract). The value of VND 39,600,000 does not exceed VND 50,000,000, so APR-001 is routed to HEAD-LEG.
4. HEAD-LEG approves APR-001 ("Approved"). The contract has not been signed and no deposit has been transferred.
5. The customer cancels the seasonal shipment. DIR-HL drafts request REQ-CANCEL-001, linked to RENT-001, requesting cancellation of the rental contract.
6. DE-LEG raises an exception flag on RENT-001: the contract is cancelled midway, signing and deposit are stopped.
7. DE-LEG checks the amounts already incurred: no deposit has been transferred and there is no payment for RENT-001, so there is nothing to recover and no further flag.
8. DE-LEG changes RENT-001 to the status "Cancelled".
9. DE-LEG sends a notice of cancellation of contract RENT-001 to SUP-GHX so that the supplier releases the 2 trucks it had reserved.
10. COORD-HL closes the case: the contract is cancelled, not signed, no deposit, no payment.

## Applicable rules

- KB-LEG01, approval type rental_contract: contracts up to VND 50,000,000 are approved by HEAD-LEG; above VND 50,000,000 by DIR-HL; the person who drafts and submits for approval may not approve.
- KB-LEG01: the contract is signed and the deposit transferred only after approval; a contract cancelled before signing means signing is stopped, any amount already paid is checked and recovered if there is any, the status changes to "Cancelled", and the supplier is notified.
