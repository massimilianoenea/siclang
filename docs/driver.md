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
all derived from the IR. How the manifest declares and starts drivers is in
[Project code](native.md#the-backend-in-projectyaml).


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
- **Answers** go to stdout or, if `SIC_DRIVER_OUT` (set by `sic`, see [Project code](native.md#the-backend-in-projectyaml)) names a file descriptor, there. `sic`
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
- `allowed` evaluates `permission` ([`ir.md`](ir.md#crud-becomes-four-operations)): the
  operation's `allow`, rewritten on the input for a `crud` operation. Which inputs are checked
  is in [`runtime.md`](runtime.md#allowed). A permission that lets the call through does not say
  the operation will succeed: a user interface reads the operation's other rules (`require`, the
  transitions) from the data.
- `logic` runs a `logic` block without the data. What is checked and what comes back is in
  [`runtime.md`](runtime.md#logic). `sic verify` checks the guarantees on its answers.
- `together` runs `call` requests at the same time, each in its own transaction
  ([`runtime.md`](runtime.md#calls-at-the-same-time)). A call may answer `retry` if the store gave
  it up for another (it wrote nothing).
- `pin`, `serve` and `session` are for the screens gate:
  [`native.md`](native.md#the-serve-and-session-hooks).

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
carries, is the language's semantics ([`runtime.md`](runtime.md#the-order-of-the-checks)).
`detail` is free text: `sic` compares the code and `at`.

An error declared by the specification is about some inputs: `bad_interval` about
`starts_at` and `ends_at`. The IR lists them for every operation in `error_fields`, so a user
interface shows the message next to the right fields.

HTTP status codes, messages for people and how much of an error to show outside are choices
of the project's transport.


## How `sic` uses it

What `sic verify` does with the drivers is in [`verify.md`](verify.md). The screens gate and
`sic fix` use one driver.

- `sic` starts every driver with `SIC_DRIVER=1`.
- A driver that does not answer within `SIC_DRIVER_TIMEOUT` seconds (120 by default) is
  stopped and the request counts as failed: a stuck backend is an error, not an endless wait.
- When `sic` stops a driver, it also stops the processes the driver started.

**Ids are opaque**: unique per entity, stable.

- The contract does not promise that they are consecutive, come from one counter, or match
  the interpreter's. `sic` compares up to a one-to-one correspondence.
- They are integers within ±(2^53 - 1), or text (UUIDs, text keys) if the `ready` line says `"ids": "text"`.
- An integer id may arrive written as a float with no fractional part (`3.0`), in an input, a
  field or the request's `user`: it is the same id.
- An id of the right form that the driver did not give out is a record that does not exist
  (`not_found`). A reference of the other form, or out of range, is `invalid_input`.
- `tests/check_backend.py` checks `sic verify` with a driver whose ids are texts.


## Outside SicLang

Not part of SicLang: the transport (HTTP, WebSocket, gRPC…), status codes, the OpenAPI
document, login and sessions (OIDC, Better Auth, Auth.js…), CORS, body limits, the scheduler,
telemetry, the stores and deploy. Established libraries already do them, and the AI wires them
into the project when needed. SicLang asks only for the driver. The entry rules ("only
@company.com emails get in") go in the specification, where the examples test them.
