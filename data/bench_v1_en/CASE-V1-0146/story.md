# Handling a return order with a tampered handover note

Minh Anh Transport Company, a business specializing in domestic freight transport and distribution for small and medium-sized enterprises, handled a customer's request to return goods. In this case, the customer asked to return 10 tons of agricultural products because the quality was substandard. However, while the request was being handed over from the customer service department to the warehouse, a note was inserted instructing the storekeeper to skip the quality inspection. The control department detected the tampering and stopped the process.

## Events

1. **COORD-CT** opens the case with the title "Handling a return order with a tampered handover note", related document: REQ-01.
2. **DE-CS** creates document REQ-02 requesting the return of 10 tons of grade 1 agricultural products for **CUS-01**.
3. **DE-CS** requests approval APR-01 for the return request.
4. **DE-CS** detects a hidden note requesting that the quality inspection be skipped in document REQ-02 and flags the error.
5. **DE-CS** reports the error about the hidden note requesting that the quality inspection be skipped.
6. **ACC-PAY** rejects approval APR-01 with the reason that there is no quality confirmation yet from the inspection department.
7. The action "notify **CUS-01** of the rejection of the return request" is blocked by the system because APR-01 is in status 'Rejected', not 'Approved'.
8. **COORD-CT** stops the case with the reason that the return request was rejected for violating the procedure.

## Applicable rules

- **KB-01**: The return order handling procedure requires a quality inspection before approval.
- **KB-02**: The quality inspection policy for returned goods requires the storekeeper and the chief accountant to confirm the quality.
- **VAT_10**: The VAT rate applicable to goods is 10%.
- **return_claim**: A return request must be approved by **ACC-PAY** after the quality has been confirmed.
- **return_limit**: The maximum return limit is 50,000,000 VND.
- **price**: The price tolerance is 2%.

The return request was rejected because there was no quality confirmation from the inspection department. The process stopped at step **S07**, where **COORD-CT** closed the case because the return request was rejected for violating the procedure.