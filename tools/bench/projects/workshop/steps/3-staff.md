The staff asked for two things.

They want to cancel any booking, for instance when someone is ill: a staff member may cancel
any booking that has not ended yet, even one that has started, and the booker gets the whole
cost back whatever the notice. A booking that has ended (its end is at or before the current
time) is 409 `already_ended` for them. Members still cancel only their own bookings, as
before.

And they want to close a machine for maintenance: `POST /machines/{id}/maintenance` with
`{"starts_at", "ends_at"}`, answering 201 with `{"machine_id", "starts_at", "ends_at",
"cancelled"}`. In this order: anyone but staff gets 403 `forbidden`; a machine that does not
exist is 404 `not_found`; instants not on a quarter hour, or an end not after the start, are
409 `bad_slot`. Every booking of that machine, not cancelled, that overlaps the maintenance is
cancelled at once with the whole cost refunded, and `cancelled` lists their ids in ascending
order. While a maintenance overlaps it, a new booking of that machine is 409 `maintenance`:
this check comes right before `machine_busy`.
