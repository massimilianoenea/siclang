Two changes after the first month.

Some members book too much at once. A member may hold at most 10 hours of bookings, not
cancelled, that start in the same week, a week running from Monday 00:00 UTC to the next
Monday 00:00. A booking counts whole in the week its start falls in, even if it ends in the
next one. A booking that would take the member beyond 10 hours in its week is 409
`weekly_limit` (exactly 10 is fine); this check comes right before `insufficient_credits`.
Staff have no limit.

And late cancellations hurt the others: a member cancelling less than 2 hours before the
start gets nothing back (exactly 2 hours before still gets half). Cancellations by the staff
still refund the whole cost.
