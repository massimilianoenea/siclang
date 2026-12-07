Build the first version of the workshop.

People register themselves: `POST /users` with `{"email", "name", "role"}`, where role is
`member` or `staff`. This request needs no `X-User`. It answers 201 with
`{"id", "email", "name", "role", "credits"}`, credits starting at 0. An email already
registered, in any case ("Ana@x.com" and "ana@x.com" are the same), is 409 `email_taken`. The
name is 1 to 60 characters after trimming spaces. `GET /me` answers the caller the same way,
with their current credits.

Staff top up credits: `POST /users/{id}/credits` with `{"amount"}`, an integer from 1 to
10000, answering 200 with the user as `GET /me` shows it. Anyone else gets 403 `forbidden`; a
user that does not exist is 404 `not_found`.

Staff add machines: `POST /machines` with `{"name", "rate", "max_hours"}`: the name 1 to 60
characters after trimming, the rate (credits per hour) an integer from 1 to 1000, `max_hours`
an integer from 1 to 8. It answers 201 with `{"id", "name", "rate", "max_hours"}`; anyone else
gets 403 `forbidden`. `GET /machines` lists them by name ignoring case, then by id.

Anyone registered books a machine: `POST /bookings` with `{"machine_id", "starts_at",
"ends_at"}`, instants written as in the answers (anything else is 400 `invalid_input`). It
answers 201 with `{"id", "machine_id", "user", "starts_at", "ends_at", "cost"}`, `user` being
the booker's email, and takes the cost from the booker's credits at once. The checks come in
this order, and the first that fails is the answer:

1. the machine exists, else 404 `not_found`;
2. both instants fall on a quarter hour (minute 0, 15, 30 or 45, with no seconds or
   milliseconds) and the end is after the start, else 409 `bad_slot`;
3. the booking lasts at most the machine's `max_hours` (exactly is fine), else 409 `too_long`;
4. it starts after the current time (a start equal to the current time is too late), else
   409 `in_the_past`;
5. no other booking of the same machine, not cancelled, overlaps it, else 409
   `machine_busy`; bookings that only touch (one ends when the other starts) do not overlap;
6. the booker has no other booking, not cancelled, on any machine, that overlaps it, else 409
   `you_are_busy`;
7. the booker has the credits for the cost (exactly enough is fine), else 409
   `insufficient_credits`.

The cost is the machine's rate for each hour, a quarter hour costing a quarter of the rate,
rounded up to a whole credit once for the whole booking: at 10 credits an hour, 45 minutes
cost 8.

`GET /bookings/mine` lists the caller's bookings that are not cancelled and not yet ended
(they end after the current time), by start, then by id, each as `POST /bookings` answers it.

`POST /bookings/{id}/cancel` (no body) cancels a booking and gives the refund back to the
booker's credits, answering 200 with the booking plus `"cancelled_at"` and `"refund"`. In
this order: a booking that does not exist is 404 `not_found`; only the booker may cancel it,
anyone else gets 403 `forbidden`; one already cancelled is 409 `already_cancelled`; one that
has started (its start is at or before the current time) is 409 `already_started`. The
refund is the whole cost when the cancellation comes at least 24 hours before the start,
otherwise half the cost rounded down.
