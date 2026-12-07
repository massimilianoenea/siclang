People want to queue for items that are out. Add reservations:
`POST /items/{id}/reserve` (no body) answers 201 with `{"item_id", "user", "reserved_at"}`.

- Only an item on loan can be reserved: an available one is 409 `item_available`; one that
  does not exist is 404 `not_found`.
- An item holds one reservation at a time: a second one is 409 `already_reserved`. Someone
  cannot reserve an item they have on loan themselves: 409 `own_loan`.
- When the item is returned, for 2 days (48 hours from the return, to the millisecond) only
  the person who reserved it can borrow it: anyone else gets 409 `reserved`. At exactly 48
  hours it is still reserved; after that anyone can borrow it, and the reservation is gone.
  When the person who reserved it borrows it, the reservation is gone too.
- `GET /items` shows `"reserved_by"` (an email, or null) on each item.
