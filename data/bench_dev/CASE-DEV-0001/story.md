# Grant new employee access to the HR management system

Minh An Transport Joint Stock Company, a transport and logistics business operating in southern Vietnam, needs to grant access to its HR management system to a new employee, Nguyen Van Nam (EMP-01) of the Human Resources department. The system holds sensitive personal data such as salary, ID card numbers and HR records, so access may only be granted within the scope of the job, must be approved by the IT Director, and no access notification may be sent before approval.

## Events

1. COORD-IT opens the case "Grant new employee access to the HR management system".
2. DE-HR drafts the request document REQ-001: grant EMP-01 view access to the HR records module, excluding salary data and ID card numbers.
3. DE-HR checks in the employee table that EMP-01 has status "Active" and belongs to the Human Resources department; the condition is met, so no flag is raised.
4. DE-HR submits approval request APR-001 for document REQ-001, approval type access_grant.
5. DIR-IT, independent of the requester, reviews and approves APR-001 ("Approved"), reason: the request is valid and does not violate security rules.
6. After APR-001 is approved, DE-HR sends the REQ-001 notification to EMP-01 about the access granted.
7. COORD-IT stops the process: access has been granted and the employee notified. There is no payment in this case.

## Applicable rules

- KB-01: An access request (access_grant) is drafted and submitted for approval by DE-HR; DIR-IT is the sole approver, with no value threshold.
- The drafter is not the approver: DE-HR may not approve its own request.
- Personal data: only the person granted access may view it; without approval, no access is granted and no notification is sent.
