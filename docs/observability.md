# Observability — v0.1 (draft)

When a generated application goes wrong in production, the useful question is not which
line of code failed, but which line of the specification. Nobody writes the code and
nobody reads it: the specification is what gets fixed. This is why every error and every
unit a target runs carries the name and the line of the specification it comes from.

| What | Where it leads |
| --- | --- |
| an error from the rules (`require`, constraints, `allow`, transitions...) | the rule that raised it: `at` in the error |
| an unexpected error (an exception, a panic, the database going down) | the step that was running: `at` in the error, in the incident and for the observer |
| a line of generated code (a stack trace, a panic) | the line of the specification, with `sic explain` and the source map |

## The rule of an error

In the IR every rule that can reject a request has its line (`at`), and the interpreter
and both targets put it in the error (`SpecError.at`):

| Error | `at` |
| --- | --- |
| `invalid_input`: an input does not respect its type or constraints | the input's line |
| `not_found`: an input points to a record that does not exist | the input's line |
| `invalid_input` on write: a value does not fit in a field | the field's line |
| `forbidden` | the line of `allow` (or of the `require` the `crud` derives from it) |
| a declared error (`require ... else: room_busy`) | the line of the `require` |
| `invalid_transition` | the transition's line, or the entity's if the state does not exist |
| `conflict` | the violated `unique` key or `invariant` |
| `restricted` | the field with `on_delete: restrict` that prevented the delete |
| a failed integration | the integration's line |
| a `requires` of a `logic` | the condition's line |

The driver's errors (`unauthenticated`, `no_such_call`, an input that is not an
object) have none: they do not come from a rule. On Postgres the Rust target recognizes
the `restricted` field from the name of the foreign key, which `schema.sql` declares
explicitly (`"Booking_room_fkey"`).

The service gives it in every response, with the code and the text
([`driver.md`](driver.md)):

```json
{"error": "room_too_small", "detail": "at spec/bookings.md:72", "at": "spec/bookings.md:72"}
```

How much of it to show outside is a choice of the project's transport: the two examples
send the client the code and the text, and for an unexpected error only `internal`.

## Observation

The generated code depends on no telemetry library. Every operation, query, reaction and
scheduled task that runs is a **unit**, with its name in the specification
(`RequestBooking`, `ListRooms`, `PurgeLog`), its kind, the line of its declaration and
its module. The service takes an option, `observe`, which the project writes in
`native/` ([`native.md`](native.md)) and which is called around every unit:

| | The signature | |
| --- | --- | --- |
| TypeScript | `observe(unit, run)` (`observe.ts`) | calls `run()` once and returns what it gives, or rethrows what it throws; `failure(e)` gives the error's code, line and text |
| Rust | `Box<dyn Fn(&Observed) -> Box<dyn FnOnce(Option<&SpecError>)> + Send + Sync>` (`src/observe.rs`) | called when the unit starts; the closure it returns is called when the unit ends, with the error if it failed, panics included |

What it sees:

| Field | Value |
| --- | --- |
| `name` | the name in the specification |
| `kind` | `operation`, `query`, `reaction`, `schedule` |
| `at` | the line of the declaration: `spec/bookings.md:58` |
| `module` | the module |
| `user` | the user of the call, if there is one; never for an operation that creates records of an `unlinkable` entity (`unlinkable` on the unit, D40) |
| `context` (Rust) | what the caller put in `Who::context`: for example `traceparent` and `tracestate`, if the transport read the request on another thread (an async task that calls into `spawn_blocking`); the integrations and `report`, which run on the call's thread, read it with `observe::context()`, and the reactions queued with `dispatch` keep it |
| the error, if it fails | the code (`internal` for an unexpected one) and the line: of the rule, or of the step for an unexpected error |

What to do with it is up to the project: spans with the tracing library it chooses,
metrics, logs, or nothing, and which SDK, which exporters and where to. The two examples
make spans of it with the [OpenTelemetry](https://opentelemetry.io) API (`tracing.ts`,
`src/tracing.rs`), with the attributes `sic.kind`, `sic.at`, `sic.module`, `enduser.id`,
`error.type` and `sic.error.at`; the deploy installs the SDK and the exporter, and
without them every call is a no-op. The request span and the database spans are added by
the instrumentations the project chooses, and the specification's span becomes their
child.

```ts
// native/typescript/tracing.ts, in short
export const observe: Observe = (unit, run) =>
  trace.getTracer("shopping-list").startActiveSpan(unit.name, { attributes: { "sic.at": unit.at } }, async (span) => {
    try { return await run(); }
    catch (e) { span.setAttribute("sic.error.at", failure(e).at ?? unit.at); throw e; }
    finally { span.end(); }
  });
```

### Unexpected errors

An unexpected error has no rule. It does have a step: before every step the generated
code writes its line (`ctx.step = "spec/bookings.md:68"` in TypeScript,
`crate::observe::step("spec/bookings.md:68")` in Rust), and the error carries it as `at`.
In TypeScript the exception reaches the observer with its stack trace. In Rust a panic
closes the unit with an `internal` error on the step, and `sic explain` finds it from the
panic.

A free-logic fragment that breaks a guarantee, throws an exception or panics gives an
`internal` error with the line of the guarantee or of the `logic`, not of the step.
Every unexpected error also becomes an incident, which the service passes to the
project's `report` option, for `sic fix` ([`autofix.md`](autofix.md)).

## The source map and `sic explain`

The generated code already has, before every declaration and every step, a comment with
the line of the specification:

```ts
// spec/bookings.md:58: operation RequestBooking
...
      // spec/bookings.md:68
      ctx.step = "spec/bookings.md:68";
```

`sic build` collects them in `sic.map.json`, next to the generated files, whatever the
language:

```json
{"version": 1, "files": {"app.ts": [[49, "spec/bookings.md:58", "operation RequestBooking"],
                                    [74, "spec/bookings.md:68", null], ...]}}
```

A line of code comes from the nearest comment above it; the nearest one with a label
says which declaration it is in. `sic explain` reads a text (a stack trace, a panic, a
log: a file, or standard input) and translates every `<generated file>:<line>` it finds:

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py explain examples/meeting-rooms typescript server.log
```

```text
app.ts:76 -> spec/bookings.md:68  (operation RequestBooking, spec/bookings.md:58)
    - require: input.room.active
src/app.rs:130 -> spec/bookings.md:68  (operation RequestBooking, spec/bookings.md:58)
    - require: input.room.active
```

Without a target it reads the maps of all the project's builds; `--build` points to a
different folder (`sic verify` writes its builds in `.sic/verify/<target>`).

## How it is verified

- **`sic verify`** ([`verify.md`](verify.md)) compares the line of every error with the
  interpreter's, through the driver. It does not require telemetry.
- **`tests/check_telemetry.py`** tests the hook and unexpected errors: it gives
  `examples/meeting-rooms` a project program with an observer that writes every unit to a
  file, injects an exception (TypeScript) and a panic (Rust) into the first step of
  `RequestBooking`, and checks that the response is `internal`, that the observer saw the
  operation with its name, kind and line, closed with `internal` on that step, and that
  `sic explain` gets there from the stack trace or the panic.

## Limits

- The steps of reactions and scheduled tasks have their line, but the observer does not
  see steps: the granularity is the declaration.
- The source map covers the pack's `.ts` and `.rs` files; the lines of the hand-written
  runtimes do not come from the specification and `sic explain` skips them.
