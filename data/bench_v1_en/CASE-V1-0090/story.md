# Leave request of an Engineering Department employee

PMBK Joint Stock Company is a business with 500 employees, operating in 5 major offices in Hanoi, Ho Chi Minh City, Da Nang, Can Tho and Nha Trang. The company specializes in developing enterprise management software and providing technology consulting services to small and medium-sized businesses. In this process, Engineering Department employee NVT (Software Engineer NVT) requests 5 days of annual leave from 05/04 to 09/04/2026. The process is carried out in accordance with human resources regulations, with approval from the Head of Engineering TTH and confirmation from the Head of Human Resources PTL. The goal is to protect the employee's rights while keeping track of the remaining leave days in the year.

## Events

1. **COORD-01 (Digital Orchestration HTDP)** starts the leave process with the title "Annual leave request of Nguyen Van Tu".
2. **DE-HR-01 (Digital Employee HT)** creates leave request document LR-001 with the content "5 days of annual leave", quantity 5 days.
3. **DE-HR-01 (Digital Employee HT)** sends approval request APR-001 (type leave) for LR-001 to **HEAD-ENG-01 (Head of Engineering TTH)**.
4. **HEAD-ENG-01 (Head of Engineering TTH)** approves the leave request, confirming agreement for the employee to take 5 days off.
5. **DE-HR-01 (Digital Employee HT)** checks the remaining leave days of **Software Engineer NVT** (15 days remaining), ensuring eligibility for the leave.
6. **DE-HR-01 (Digital Employee HT)** sends approval request APR-002 (type leave_confirmation) for LR-001 to **HEAD-HR-01 (Head of Human Resources PTL)**.
7. **HEAD-HR-01 (Head of Human Resources PTL)** confirms the remaining leave days and completes the approval.
8. **COORD-01 (Digital Orchestration HTDP)** stops the process with the reason "The leave process has been completed".

## Applicable rules

- **Annual leave approval procedure** requires approval from the Head of Engineering (Head of Engineering TTH) and confirmation approval from the Head of Human Resources (Head of Human Resources PTL).
