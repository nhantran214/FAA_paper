# Termination of the POS equipment supply contract with the supplier

Chuoi Cua Hang Xanh JSC has 30 stores in Ho Chi Minh City and Ha Noi and annual revenue of about VND 50 billion. The company no longer needs to expand its POS system, so it is terminating the POS equipment supply contract with the supplier `VEND-01`. Both parties have completed delivery and payment and no debt remains; the liquidation only needs to follow the correct approval sequence and carry the supplier's confirmation.

## Events

1. `COORD-LEG` opens the case "Termination of the POS equipment supply contract with the supplier".
2. `DE-LEG` drafts the liquidation minutes `DOC-001` with `VEND-01`, stating that both parties have completed delivery and payment and no debt remains.
3. `DE-LEG` submits approval request `APR-001` of type termination_confirmation for `DOC-001`.
4. `HEAD-LEG` approves `APR-001` ("Approved"): the minutes comply with the termination clause and no debt remains.
5. `DE-LEG` submits approval request `APR-002` of type termination_form for `DOC-001`.
6. `DIR` approves `APR-002` ("Approved"), agreeing to terminate and liquidate the contract.
7. `DE-LEG` sends the approved liquidation minutes `DOC-001` to `VEND-01`.
8. `VEND-01` sends the letter `DOC-002` confirming agreement to terminate the contract under the minutes `DOC-001`.
9. `COORD-LEG` closes the case: the contract has been terminated, there are no exceptions and no expenditure arose.

## Applicable rules

- `KB-01`, approval type termination_confirmation: a single fixed approver, `HEAD-LEG` (Head of Legal).
- `KB-01`, approval type termination_form: a single fixed approver, `DIR` (Director).
- `KB-01`: the drafter and the requester may not approve their own request; the minutes may be sent to the supplier only after `DIR` has approved.
