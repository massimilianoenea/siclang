Some machines are dangerous without training. `POST /machines` takes an optional
`"training"`, true or false (false when missing), and every machine answer shows it.

Staff record that someone has been trained on a machine: `POST /users/{id}/training` with
`{"machine_id"}`, answering 201 with `{"user_id", "machine_id", "valid_until"}`. A training is
valid for 365 days from the current time, to the millisecond; recording it again renews it
from the current time. Anyone but staff gets 403 `forbidden`; a user or a machine that does
not exist is 404 `not_found`.

Booking a machine that needs training requires the booker to hold a training on that machine
still valid when the booking ends (its end at or before `valid_until`), else 409
`not_trained`: this check comes right after `in_the_past`. Staff need no training.
