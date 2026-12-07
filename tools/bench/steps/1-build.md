Build the first version of the lending library.

People register themselves: `POST /users` with `{"email", "name", "role"}`, where role is
`member` or `librarian`. This request needs no `X-User`. It answers 201 with
`{"id", "email", "name", "role"}`. An email already registered, in any case ("Ana@x.com" and
"ana@x.com" are the same), is 409 `email_taken`. The name is 1 to 60 characters after trimming
spaces.

Librarians add items: `POST /items` with `{"title"}` (1 to 100 characters after trimming),
answering 201 with `{"id", "title", "available": true}`. Anyone else gets 403 `forbidden`.
`GET /items` lists every item as `{"id", "title", "available"}`, by title ignoring case, then
by id.

Anyone registered borrows an available item: `POST /loans` with `{"item_id"}`, answering 201
with `{"id", "item_id", "borrowed_at"}`. An item that does not exist is 404 `not_found`; one
already on loan is 409 `item_on_loan`. Nobody may have more than 3 items on loan at once: the
fourth is 409 `too_many_loans`.

`POST /loans/{id}/return` gives it back (200, the loan with `"returned_at"`). Only the person
who borrowed it may return it: anyone else gets 403 `forbidden`. A loan that does not exist is
404 `not_found`; one already returned is 409 `already_returned`.

`GET /loans/mine` lists the caller's loans not yet returned, oldest first, each
`{"id", "item_id", "borrowed_at"}`.
