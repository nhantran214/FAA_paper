# Handling of an overdue customer complaint

Minh Huy Software Joint Stock Company (Minh Huy), a company with 50 employees and annual revenue of about 15 billion VND, provides business management software to small and medium-sized companies in Vietnam. In this case, a customer submitted a complaint about a software error and a slow response, exceeding the company's commitment of 3 working days. The system detected this delayed handling and marked it as an exception, requiring a review of the process to ensure improved customer experience and compliance with the commitment.

## Events

1. **COORD** opens a complaint case with the title "Overdue complaint about a software error from CUS-01".
2. **DE-CS** creates complaint document **CMP-001** with the note "Customer reported a software error and slow response".
3. **DE-CS** checks the handling time: the current date (day 4) has exceeded the handling deadline (3 working days). The handling is **overdue**.
4. **DE-CS** records an exception: the complaint has not been responded to within 3 working days as required.
5. **DE-CS** requests approval from **HEAD-CS** to reassess the complaint, with approval code **APR-001**.
6. **COORD** is waiting for approval from **HEAD-CS**. Processing is paused at this step.

## Applicable rules

- **KB-01**: The customer complaint handling procedure requires the Head of Customer Service (HEAD-CS) to approve the reassessment of a complaint when the handling deadline has been exceeded.
