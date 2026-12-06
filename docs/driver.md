# The driver — sic-driver@0.1 (draft)

This page is the contract between `sic` and a project's backend. It is for whoever writes a
backend (the AI) and whoever wants to know exactly what `sic` sends it.

The backend is project code (D52), in `native/<target>/` ([`native.md`](native.md)). `sic`
never reads it. It checks the backend through a **driver**: a program of the project's that
reads one JSON request per line on stdin and answers with one JSON line per request.

Through the driver, `sic verify` ([`verify.md`](verify.md)), the screens gate
([`screens.md`](screens.md)) and `sic fix` ([`autofix.md`](autofix.md)) send the backend the
same requests as the reference interpreter and compare answers and data. The interpreter is
behind the same contract
([`tools/sic_reference.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_reference.py)).
The contract's rules are in
[`targets/driver/contract.py`](https://github.com/massimilianoenea/siclang/blob/main/targets/driver/contract.py),
all derived from the IR.

## The backend in `project.yaml`

The manifest says how to build the backend and how to start its drivers:

```yaml
backend:
  build: npm ci --prefix native/typescript --no-audit --no-fund   # optional
  drivers:
    memory: node native/typescript/driver.ts
    sqlite: node native/typescript/driver.ts --store sqlite
```

| Key | What |
| --- | --- |
| `build` | optional: a command run once before the drivers start (install, compile) |
| `drivers` | one or more drivers, by name: usually one per store the project chose. `sic verify` checks each; the screens gate and `sic fix` use the first, or the one `--driver` names |

A command is a string split into words as a POSIX shell does (quotes and backslashes; no
pipes, variables or globs: nothing runs through a shell), or the list of its words. Every
command runs in the project's folder, with `sic`'s environment plus:

| Variable | What |
| --- | --- |
| `SIC_IR` | the absolute path of the IR, as JSON, that `sic` wrote for this run (`<project>/.sic/ir.json`): the backend reads the lines (`at`) and the rest of the specification from it, or keeps a copy of its own ([`runtime.md`](runtime.md#the-ir-is-the-source)) |
| `SIC_DRIVER` | `1`, for the drivers: the requests come from `sic`, not from people (the examples, for instance, keep no incidents under it) |
| `SIC_DRIVER_OUT` | for the drivers: the file descriptor to answer on (see below) |

Language, runtime and libraries are the project's choice: `sic` only runs the commands. The
examples: the shopping list in TypeScript on Node, the meeting rooms in Python with the
standard library and no build.

## The protocol

A driver starts the backend on a new, empty store of its kind (memory, a file of its own, a
schema of its own in a database) and writes as its first line:

```json
{"ready": "sic-driver@0.1", "target": "shopping-list/typescript"}
```

`target` is free text that `sic` shows. `"ids": "text"` says its ids are texts (below). Then
the driver answers every request with one line, in order, and ends when stdin ends.

- **A request is one line ended by a line feed (`"\n"`), and only by it.** `sic` writes
  non-ASCII characters as they are, so `U+2028` and `U+2029` may arrive raw inside a string.
  A reader that also ends lines at them (Node's `readline`, Python's `str.splitlines()`)
  would cut the request in two.
- **The integrations are not wired**: every call fails and `on_failure` decides, as in the
  interpreter.
- **Answers** go to stdout or, if `SIC_DRIVER_OUT` names a file descriptor, there. `sic`
  always opens one (macOS and Linux), so stdout stays with the project code in the same
  process, and a logger that writes to stdout does not break the protocol. When a driver
  stops, `sic` shows what the backend wrote to stdout and stderr.

| Request | Answer |
| --- | --- |
| `{"call": Name, "input": v, "user": u, "now": t}` | the output of the operation or the query, or `null` |
| `{"allowed": Name, "input": v, "user": u, "now": t}` | `true` or `false`: the permission alone, without the steps |
| `{"seed": Entity, "values": {...}, "state": s, "now": t}` | the id of a record written directly, as `given` in the examples |
| `{"dump": null}` | all records, by entity: `{Entity: [record, ...]}`, each record with its `id` |
| `{"schedule": Name, "now": t}` | `null`: the task, run now |
| `{"logic": Name, "input": v}` | the output of the `logic` block run on its own, as the interpreter runs it for an example whose `when` calls it |
| `{"together": [call, ...]}` | the answers of the calls, in the order of the requests, the calls run at the same time |
| `{"pin": {"user": u, "now": t}}`, `{"pin": null}` | from here on every call runs as that user at that time, whoever makes it (the project's transport too); `null` removes the pin |
| `{"serve": {"port": n}}` | the address the project's transport listens on, started on the same backend |
| `{"session": {"user": record}}` | what the browser needs to be that user for the project's login ([`native.md`](native.md#the-serve-and-session-hooks)); `no_such_call` if the project does not have it |

Every answer is `{"ok": value}` or `{"error": code, "detail": text, "at": line or null}`.

- `user` is nobody (`null`), the id of an existing `User`, or `{"email": e}`: the `User` with
  that email, as the project's login would say.
- `now` is an instant; if missing, it is the clock.
- `allowed` evaluates `permission` in the IR: the operation's `allow` and, for a `crud`
  operation, the rule on the record (`allow: is_member(record.household)` becomes
  `is_member(input.record.household)`). Only the inputs the permission reads are needed:
  they are checked as the operation checks them (a record must exist, otherwise
  `not_found`). The others may be missing; if present they are checked only against their
  type. A permission that lets the call through does not say the operation will succeed: a
  user interface reads the operation's other rules (`require`, the transitions) from the
  data.
- `logic` runs a `logic` block without the data. The records it takes come whole in the
  input (the logic's input types, with a record, `id` included, in place of a reference).
  The records of its output are whole too, each one a record of the input, unchanged. It
  reads and writes none of the driver's records. `sic verify` checks the guarantees on its
  answers.
- `together` runs `call` requests at the same time, each in its own transaction. A call may
  answer `retry` if the store gave it up for another (it wrote nothing). Answers and data
  must be those of some order of the calls not retried, one after the other: a backend that
  runs them one at a time passes.
- `pin`, `serve` and `session` are for the screens gate ([`screens.md`](screens.md)). The
  driver starts the project's transport, writes the example's records and pins the example's
  actor and time, so the screens run on the project's real server whatever its login says. A
  backend without a transport answers `no_such_call` to `serve`, and the gate says so.

## Values in JSON

| Type in the specification | In JSON |
| --- | --- |
| `Text`, `Email`, text aliases | string, as written (`case: insensitive` changes only comparisons) |
| `Integer` | number without a fractional part, within ±(2^53 - 1) (`5.0` counts as `5`) |
| `Decimal` | finite number |
| `Boolean` | `true` or `false` |
| `Date` | `"2026-12-05"`: a real day written `YYYY-MM-DD` |
| `Timestamp` | `"2026-12-03T10:00:00.000Z"`: on input with 0 to 3 digits of fraction and `Z`, nothing else (no offset), on output always with milliseconds |
| `Duration` | milliseconds, a number without a fractional part within ±(2^53 - 1), as an `Integer` |
| states and enums | string, one of the values |
| reference to a record | its id, an integer, `3.0` counting as `3` (or text: below) |
| `list<...>`, `many<...>` | array |
| struct | object with exactly its fields |
| `page<E>` (on output) | `{"items": [record], "next": id or null}` |

A `null` or absent value is absent: the input's default applies, an optional value is
`null`, a required one is an error. A key the input does not have is an error. What each type
accepts, exactly, is in [`runtime.md`](runtime.md#values).

**On output, records are whole.** If the output is a record or a list of records, the answer
is `{"id", <fields>, "state"}` instead of the id alone. Records are read inside the
operation's transaction, before the reactions, and the references they contain stay ids.

**Paged queries** ([`syntax.md`](syntax.md#paged-queries)) also take `after`, the id of the
last record of the previous page, and `limit`. For the next page, send the same call again
with `"after": next`. When `next` is `null` there are no more pages.

## Errors

The codes are those of the IR. Every operation lists its own in `errors`:

- the ones the specification declares, like `already_member`;
- the language's: `forbidden`, `not_found`, `conflict`, `invalid_transition`, `restricted`,
  `invalid_output`, `internal`.

Plus three from the driver: `invalid_input` when a value is not of its type,
`unauthenticated` for a user who is not a `User`, `no_such_call` for a name or request the
backend does not have.

Plus `retry`: when the store abandons a call for another that touched the same data (a
serialization conflict, a deadlock), the call has written nothing. Whether and when to run it
again is up to the caller: the project's transport, with the policy it chooses.

Which error comes first when a request is wrong in several ways, and which line (`at`) each
carries, is the language's semantics ([`runtime.md`](runtime.md#the-order-of-the-checks)). In
short: the time, the user, the name, the shape of the whole input (`at: null`), then the
constraints and records of each input in order (the input's line), then the permission
(`allow`). `detail` is free text: `sic` compares the code and `at`.

An error declared by the specification is about some inputs: `bad_interval` about
`starts_at` and `ends_at`. The IR lists them for every operation in `error_fields`, so a user
interface shows the message next to the right fields.

HTTP status codes, messages for people and how much of an error to show outside are choices
of the project's transport.

## The project's transport

The project writes its transport and startup in `native/`, with the libraries it chooses. If
it wants the screens gate to run on its server, its driver also answers `serve`: it starts the
transport on the same backend, on the given port, and returns the address.

The two examples chose HTTP, with the same routes:

| | The shopping list (TypeScript) | The meeting rooms (Python) |
| --- | --- | --- |
| Transport | `serve.ts`, with Hono | `serve.py`, with `http.server` |
| Startup | `main.ts` (`npm start`) | `server.py` (`python3 native/python/server.py`) |
| Login | `authenticate.ts`, with jose (OIDC) | `authenticate.py`, an HS256 token checked with `hmac` |
| Stores | memory, SQLite with `node:sqlite` | memory, SQLite with `sqlite3` |

The routes are `POST /operations/<Name>`, `POST /queries/<Name>` and `POST /allowed/<Name>`,
with the input in the body. Errors are `{"error", "detail"}` with one status per code. The UI
is typed by `ui/openapi.json`, which describes these routes and is a project file like them.

## How `sic` uses it

`sic verify` starts each driver the manifest declares, sends it and the interpreter the same
requests, and compares every answer (with the line of every error) and, after every request,
all the data (`dump`) ([`verify.md`](verify.md)). The screens gate and `sic fix` do the same
on one driver.

- `sic` starts every driver with `SIC_DRIVER=1`.
- A driver that does not answer within `SIC_DRIVER_TIMEOUT` seconds (120 by default) is
  stopped and the request counts as failed: a stuck backend is an error, not an endless wait.
- When `sic` stops a driver, it also stops the processes the driver started.

**Ids are opaque**: unique per entity, stable.

- The contract does not promise that they are consecutive, come from one counter, or match
  the interpreter's. `sic` compares up to a one-to-one correspondence.
- They are integers, or text (UUIDs, text keys) if the `ready` line says `"ids": "text"`.
- An integer id may arrive written as a float with no fractional part (`3.0`), in an input, a
  field or the request's `user`: it is the same id.
- An id of the right form that the driver did not give out is a record that does not exist
  (`not_found`). A reference of the other form is `invalid_input`.
- `tests/check_backend.py` checks `sic verify` with a driver whose ids are texts.

## In production

The driver is for `sic`, never the project's server: production starts the project's own
program (in the examples `main.ts`, `server.py`). That program needs the IR as the drivers do.
Either the deploy runs `sic ir <project>` (it writes `<project>/.sic/ir.json`) before starting
it, or the backend ships its own copy of the IR it was verified against.

## Outside SicLang

Not part of SicLang: the transport (HTTP, WebSocket, gRPC…), status codes, the OpenAPI
document, login and sessions (OIDC, Better Auth, Auth.js…), CORS, body limits, the scheduler,
telemetry, the stores and deploy. Established libraries already do them, and the AI wires them
into the project when needed. SicLang asks only for the driver. The entry rules ("only
@company.com emails get in") go in the specification, where the examples test them.
