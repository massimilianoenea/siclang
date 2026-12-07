Loans should have a due date now. A loan is due 14 days after it was borrowed, to the
millisecond, and the loan answers (`POST /loans`, `GET /loans/mine`) show it as `"due_at"`.
At its due instant a loan is still fine; one millisecond later it is overdue.

Someone with an overdue loan cannot borrow anything else until they give it back:
`POST /loans` answers 409 `has_overdue`. If they also have 3 loans, `has_overdue` is the
answer that matters.
