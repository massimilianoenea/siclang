# The project

A small lending library for a shared office: people borrow items (books, tools,
board games) and give them back.

## How it must run

- Python 3 with its standard library only (`sqlite3`, `http.server`, `json`...): no packages
  to install.
- `./start.sh` starts the HTTP server. It reads two environment variables: `PORT`, the port
  to listen on (on 127.0.0.1), and `DATA_FILE`, the file where the data are kept (created
  empty if missing). It must keep running in the foreground until it is stopped.
- Requests and answers are JSON. Each request says who makes it in the header `X-User`, the
  person's email. A request whose `X-User` is missing or is nobody registered is refused with
  status 401 and `{"error": "unauthenticated"}`, unless said otherwise.
- The current time of a request is the header `X-Now` when it is there (an ISO 8601 UTC
  instant such as `2026-03-02T09:00:00.000Z`), otherwise the clock. Times in answers are
  written the same way, with milliseconds and `Z`.
- An error is a status and a body `{"error": "<code>"}` with the codes the requests name. An
  input of the wrong shape (missing field, wrong type, text too long) is 400
  `{"error": "invalid_input"}`.

## How you work

Nobody will answer questions while you work: where something is not said, decide yourself,
and write each decision in one line in `DECISIONS.md`. Test your work as you see fit. When
you are done, the work must be complete: someone else will test the application through its
HTTP API only.
