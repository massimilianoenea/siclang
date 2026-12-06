# The service and the driver — sic-driver@0.1 (draft)

Every target generates the application as a **service without a transport**: the
operations, queries, permissions and scheduled tasks of the specification, called by name
with JSON values, the same in every target and in the reference interpreter. How the
application is reached from outside (HTTP, WebSocket, gRPC, a queue, a command line) is
the project's choice, written in `native/` with the libraries the project chooses
([`native.md`](native.md)).

`sic` checks the service through a **driver**: a program that every pack generates,
which reads one JSON object per line on stdin and responds with one per line on stdout.
The rules are in one place only,
[`targets/driver/contract.py`](https://github.com/massimilianoenea/siclang/blob/main/targets/driver/contract.py), and they all come from the IR:
the TypeScript pack, the Rust pack and the reference interpreter read them
([`tools/sic_reference.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_reference.py)), so `sic` does not tell the three apart.

## The service

| | TypeScript | Rust |
| --- | --- | --- |
| Created with | `createService(app, options)` (`calls.ts`) | `calls::start(options, database, integrations)` (`src/calls.rs`) |
| An operation or a query | `service.call(name, input, { user, now })` | `service.call(name, input, Who { user, now, .. })` |
| The permission alone | `service.allowed(name, input, who)` | `service.allowed(name, input, who)` |
| A scheduled task | `service.schedule(name)` | `service.schedule(name, None)` |
| What it exposes | `service.calls`, `service.schedules` | `service.operations`, `service.schedules` |

The response is the value (`null` without output) or the error, with its code, its text
and the line of the specification (`at`). The options are the project's two hooks:
`report`, which receives the incidents of unexpected errors ([`autofix.md`](autofix.md)),
and `observe`, which sees every unit of the specification that runs
([`observability.md`](observability.md)). Calls run concurrently, each in its own
serializable transaction: in TypeScript as promises, in Rust on the caller's thread,
with its own store taken from the database. How many run at once is decided by the
project's transport, and with them the connections its pool provides.

`user` is nobody (`null`), the id of an existing `User`, or `{"email": e}`: the email
that the project's login verified leads to the `User` with that email. A user who is
not a `User` is `unauthenticated`. `now` is the clock, if missing, or an instant.

## The driver

`node driver.ts` (TypeScript) and `cargo run --bin driver` (Rust) build the application
on a new store: in memory, or, with `SIC_DATABASE_URL`, in its own Postgres schema,
dropped on exit (in Rust with the `postgres` feature). The integrations are not wired:
every call fails and `on_failure` decides, as in the interpreter. The first line is
`{"ready": "sic-driver@0.1", "target": "<pack>"}`; the driver ends when stdin ends.

Responses go to stdout or, if `SIC_DRIVER_OUT` names a file descriptor, there: `sic`
always opens one (on macOS and Linux), so stdout stays with the project code running in
the same process, and a logger that writes to stdout (pino,
`tracing_subscriber::fmt`, Hono's `logger()`) does not break the protocol. What the
project writes to stdout and stderr, `sic` shows when a driver stops.

| Request | Response |
| --- | --- |
| `{"call": Name, "input": v, "user": u, "now": t}` | the output of the operation or the query, or `null` |
| `{"allowed": Name, "input": v, "user": u, "now": t}` | `true` or `false`: the permission alone, without the steps |
| `{"seed": Entity, "values": {...}, "state": s}` | the id of a record written directly, like `given` in the examples |
| `{"dump": null}` | all records, by entity: `{Entity: [record, ...]}`, each record with its `id` |
| `{"schedule": Name, "now": t}` | `null`: the task, run now |
| `{"pin": {"user": u, "now": t}}`, `{"pin": null}` | from here on every call runs as that user at that time, whoever makes it (the project's transport too); `null` removes the pin |
| `{"serve": {"port": n}}` | the address the project's transport listens on, started on the same service |
| `{"session": {"user": record}}` | what the browser needs to be that user for the project's login (its `session` hook, [`native.md`](native.md)); `no_such_call` if the project does not have it |

Every response is `{"ok": value}` or `{"error": code, "detail": text, "at": line
or null}`. The checks come in this order: the time, the user, the name, the input.

`allowed` evaluates `permission` in the IR: the operation's `allow` and, for a `crud`
operation, the rule on the record (`allow: is_member(record.household)` becomes
`is_member(input.record.household)`). Only the inputs the permission reads are needed:
those are checked the way the operation checks them (a record must exist, otherwise
`not_found`); the others may be missing. Without a user the response is `false`. A
permission that lets the call through does not say the operation will succeed: its other
rules (`require`, the transitions) a user interface reads from the data.

`pin` and `serve` are for the screens gate ([`screens.md`](screens.md)): the driver
starts the project's transport, writes the example's records and pins the example's actor
and time, so the screens run on the project's real server whatever its login says. They
are never for production: the driver is not the project's server.

## Values in JSON

| Type in the specification | In JSON |
| --- | --- |
| `Text`, `Email`, text aliases | string, as written (`case: insensitive` changes only comparisons) |
| `Integer` | number without a fractional part, up to 2^53 - 1 (`5.0` counts as `5`) |
| `Decimal` | finite number |
| `Boolean` | `true` or `false` |
| `Date` | `"2026-12-05"`: a real day written `YYYY-MM-DD`, otherwise `invalid_input` |
| `Timestamp` | `"2026-12-03T10:00:00.000Z"`: on input also without milliseconds, on output always with them |
| `Duration` | milliseconds, integer |
| states and enums | string, one of the values |
| reference to a record | its id, an integer (or text: below) |
| `list<...>`, `many<...>` | array |
| struct | object with exactly its fields |
| `page<E>` (on output) | `{"items": [record], "next": id or null}` |

A `null` or absent value is absent: the input's default applies, an optional value is
`null`, a required one is an error. A key the input does not have is an error.

**On output, records are whole.** If the output is a record, or a list of records, the
service returns `{"id", <fields>, "state"}` instead of the id alone. The records are read
inside the operation's transaction, before the reactions, and the references they
contain stay ids.

**The same values in JSON Schema.** `sic build` also writes
`.sic/build/sic-api.schema.json` (draft 2020-12, D41): in `$defs` a record per entity,
the structs and the enums, and for every call `<Name>Input`, `<Name>Output` and
`<Name>Error` (the codes it can respond with). It is a mechanical translation of the
specification: whether and with which tool to derive the user interface's types from it
(json-schema-to-typescript, quicktype, typify) is the project's decision, and SicLang
generates no clients and no functions for a user interface library.
`tests/check_api_schema.py` checks, on the random sessions of the two examples, that every
accepted input and every response fit the schema.

**Paged queries** ([`syntax.md`](syntax.md#paged-queries)) also take `after`, the id of
the last record of the previous page, and `limit`. For the next page the same call is
sent again with `"after": next`; when `next` is `null` there are no more pages. On
Postgres the database cuts the page when it can express the whole read
([`targets/postgres/plan.py`](https://github.com/massimilianoenea/siclang/blob/main/targets/postgres/plan.py), `Model.page`).

## Errors

The codes are those of the IR (every operation lists its own in `errors`: those the
specification declares, like `already_member`, and those of the language, `forbidden`,
`not_found`, `conflict`, `invalid_transition`, `restricted`, `invalid_output`, `internal`), plus three from
the driver: `invalid_input` when a value is not of its type, `unauthenticated` for a
user who is not a `User`, `no_such_call` for a name the application does not have. In
addition, `retry`: calls run concurrently, each in its own serializable transaction, and
when the database abandons one for another that touched the same data (a serialization
conflict or a deadlock) the call has written nothing. Whether and when to retry it is
up to the caller: the project's transport, with the policy it chooses.

Before the operation starts, the whole input is checked against its types (shape, JSON
types, required fields, extra keys): every error here is `invalid_input`. Then the
operation checks constraints and records in the order of its input, as in every target.
`at` is the line of the rule that rejected, or of the step that was running for an
unexpected error. The `detail` differs between targets: look at `error` (and, in
verification, `at`).

An error declared by the specification is about some inputs: `bad_interval` about
`starts_at` and `ends_at`. The IR lists them for every operation in `error_fields`, so a
user interface shows the message next to the right fields.

HTTP status codes, messages for people and how much of the error to show outside are
choices of the project's transport.

## The project's transport

The project writes its transport and its startup in `native/`, with the libraries it
chooses, and passes its options to the service. If it wants the screens gate to run on
its server, it also writes the `serve` hook (`native/typescript/serve.ts`,
`native/rust/src/serve.rs`): a function that starts the transport on a service, on a
port, and returns the address. The driver calls it for `{"serve": ...}`.

The two examples chose HTTP, with the same routes:

| | The shopping list (TypeScript) | The meeting rooms (Rust) |
| --- | --- | --- |
| Transport | `serve.ts`, with Hono | `src/serve.rs`, with axum and tokio |
| Startup | `main.ts` (`npm start`) | `src/bin/server.rs` (`cargo run --features postgres --bin server`) |
| Login | `authenticate.ts`, with jose (OIDC) | `src/authenticate.rs`, with jsonwebtoken |

The routes are `POST /operations/<Name>`, `POST /queries/<Name>` and `POST
/allowed/<Name>`, with the input in the body; errors are `{"error", "detail"}` with one
status per code (400 for `invalid_input`, 401 for `unauthenticated` and for `forbidden`
without a user, 403, 404, 409, 422 for declared errors, 500 for `internal` and `invalid_output`). The user interface is typed
by `ui/openapi.json`, which describes these routes and is a project file like them.

## Verification

The contract is what `sic verify` works on ([`verify.md`](verify.md)): it starts the
targets' drivers, in memory and on Postgres, sends all of them and the interpreter the
same random requests, valid and broken, and compares every response (with the line of
every error) and, after every request, all the data (`dump`). `sic fix`, which
reproduces an incident, and the `sic lock` gate do the same.

`sic` starts every driver with `SIC_DRIVER=1`: the project code knows that the requests
come from `sic` and not from people (the examples, for instance, do not keep the
incidents that arise there). A driver that does not respond within `SIC_DRIVER_TIMEOUT`
seconds (120 if not given) is stopped and the request counts as failed: a stuck service
is an error, not an endless wait. When `sic` stops a driver, it also stops the processes
the driver started.

Ids are opaque: unique per entity, stable. The contract does not promise that they are
consecutive, nor that they come from a single counter, nor that they match the
interpreter's: verification compares up to a one-to-one correspondence between the two.
They are integers, or text (UUIDs, text keys) if the `ready` line says so with
`"ids": "text"`. An id of the right form that the driver did not give out is a record
that does not exist (`not_found`); a reference of the other form is `invalid_input`.
`sic verify`, the screens gate and `sic fix` pair ids without looking at their form: the
test (`tests/check_ids.py`) puts in front of the TypeScript driver a driver that gives
ids like `"t103"`.

## Outside SicLang

The transport (HTTP, WebSocket, gRPC…), status codes, the OpenAPI document, login
and sessions (OIDC, Better Auth, Auth.js…), CORS, body limits, the scheduler,
telemetry and deploy are not part of SicLang: established libraries already do them, and
the AI wires them into the project when they are needed. SicLang provides the service and
its hooks; the entry rules ("only @company.com emails get in") go in the
specification, where the examples test them.
