We are starting the booking context in `src/kursportal/booking/`. Employees
book seats on courses; each course has a capacity, and a full course keeps a
waitlist. When a seat frees up, the waitlist promotes by rules we keep
changing: mandatory trainings first, then the department's remaining
training days, then booking time. A booking moves to another date of the
same course only if that date has room and the employee has no clash.
Billing reads the bookings to invoice departments. Nobody sells this; our
booking rules are why departments use us instead of the course providers'
portals. Pick the business-logic pattern and set up the rules our coding
agents follow when they write booking code.
