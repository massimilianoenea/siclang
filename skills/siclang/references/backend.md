# Writing the backend

Everything the backend must do is on this page, for any language: do not look for other
pages or for example projects, and do not copy a backend from elsewhere. Write it in the
project's language with the libraries the project chose (ask the person when the choice is
theirs). `sic verify` checks it against the reference interpreter.

## What you write

In `native/<target>/` (`<target>` is a name you choose, like `go` or `python`):

- **the runtime**: the language's semantics below (values, checks, errors and their lines,
  transactions). It knows nothing of the domain and reads everything from the IR.
- **the application**: what each operation, query, reaction, schedule and `logic` does, on
  top of the runtime.
- **the stores**: where records are kept (memory, SQLite, Postgres...).
- **the driver**: a program that speaks `sic-driver@0.1` on a new, empty store.
- the rest, which `sic` does not run (transport, login, scheduler, startup, integrations):
  as the person asked.

The manifest says how to build it and start its drivers; commands run in the project's
folder, split into words like a shell (no pipes or variables):

```yaml
backend:
  build: go build -o native/go/bin/driver ./native/go/cmd/driver   # optional
  drivers:
    memory: native/go/bin/driver --store memory
```

`sic` sets `SIC_IR` (the path of the IR, JSON), `SIC_DRIVER=1` and `SIC_DRIVER_OUT` (a file
descriptor to answer on; when set, answer there, not on stdout).

## The IR

`sic` writes the specification as JSON (`.sic/ir.json`, not committed). Read only the parts
you need from it (`jq`, or a few lines of code), never the whole file: it is large. Run
`sic ir <project>` to write it before reading it.

- Top level: `project` (`timezone`), `types`, `entities`, `events`, `rules`, `operations`
  (queries and the four `crud` operations included), `reactions`, `schedules`, `logic`,
  `integrations`, `examples`.
- A field or input: `{"type": T, "at", "constraints"?: {length: {min,max}, min, max, trim,
  case}, "default"?, "on_delete"?}`. `T` has `kind` (`scalar`, `alias`, `struct`, `enum`,
  `entity`, `list`), `name`, `of`, `many`, `optional`.
- An entity: `fields`, `states` (`values`, `initial`, `transitions` with `from`, `to`,
  `set`, `clear`, `at`), `unique` (each with `fields`, `where`, `at`, `reads`), `invariants`
  (each with `expr`, `at`, `reads`), `me`, `unlinkable`.
- An operation: `kind`, `input`, `output`, `allow`, `permission`, `steps`, `errors`,
  `error_fields`, `at`. A step has `op` (`let`, `require`, `if`, `create`, `update`,
  `apply`, `delete`, `emit`, `return`) and `at`. A read is `{mode, entity, row, where,
  order_by: [{expr, desc}]}`; `"page": true` on a paged query's final read.
- An expression is `{src, type, ast}`; `ast` nodes have `k`: `lit`, `var`, `field`,
  `binary`, `not`, `neg`, `cond`, `list`, `index`, `struct`, `call`, `rule`, `logic`,
  `integration`, `macro`, `method`, `me` (the caller's record read; carries `at`).
  A text `lit` compared with a `Timestamp` is that instant (`"2026-03-02T09:00:00.001Z"`).

You may implement operations by hand on top of the runtime, or evaluate the IR's steps and
expressions generically: your choice. Either way, **never write a spec line by hand**:
every `at` comes from the IR, found by meaning (a `require` by its error name, a field by
its name, a transition by its name), so the backend follows when lines move.

## The driver protocol

The driver starts on a new, empty store, writes `{"ready": "sic-driver@0.1", "target":
"<free text>"}` (add `"ids": "text"` if ids are texts), then answers each request with one
JSON line, in order, until stdin ends. **A request ends only at `"\n"`**: `U+2028` and
`U+2029` may arrive raw inside strings (do not use a reader that splits on them).

| Request | Answer |
| --- | --- |
| `{"call": Name, "input": v, "user": u, "now": t}` | the output, or `null` |
| `{"allowed": Name, "input": v, "user": u, "now": t}` | `true`/`false`: the permission alone |
| `{"seed": Entity, "values": {...}, "state": s, "now": t}` | the id of a record written directly |
| `{"dump": null}` | `{Entity: [record, ...]}`, every record with its `id` |
| `{"schedule": Name, "now": t}` | `null`: the task, run now |
| `{"logic": Name, "input": v}` | the output of the `logic`, run on its own |
| `{"together": [call, ...]}` | the answers; calls may run at the same time |
| `{"pin": {...}}`, `{"serve": ...}`, `{"session": ...}` | for the screens gate: answer `no_such_call` unless the project has screens |

Every answer is `{"ok": value}` or `{"error": code, "detail": text, "at": line or null}`.
`user` is `null`, the id of an existing `User`, or `{"email": e}`. `now` missing is the
clock, cut to the millisecond. Integrations are not wired under the driver: every call
fails and `on_failure` decides (`absent` gives a missing value, `{error: name}` ends the
call with that error at the integration's line).

A line that is not JSON (`NaN`, `Infinity` and `-Infinity` are not JSON: reject them while
parsing) or not an object is `invalid_input`, `at: null`.

**JSON values**: texts as written; `Integer` a number without fraction within ±(2^53 − 1)
(`5.0` is `5`); `Decimal` a finite number; `Date` `"YYYY-MM-DD"` (a real day);
`Timestamp` exactly `YYYY-MM-DDTHH:MM:SS` + 0 to 3 fraction digits + `Z`, years 1–9999
(offsets, lower-case `z`/`t`, a space, four fraction digits: all `invalid_input`), always
three fraction digits on output; `Duration` whole milliseconds; enums and states their
text; references the record's id (`3.0` is `3`); lists arrays; structs objects with
exactly their fields; `page<E>` `{"items": [...], "next": id or null}`. `null` or absent
is absent. **A record on output is whole**: `{"id", fields..., "state"}`, an optional field without a value as `null` (in `dump` too), references inside
stay ids, read inside the transaction before the reactions. Ids: unique per entity,
stable, any numbering (random for an `unlinkable` entity); an unknown id of the right
form is `not_found`, of the wrong form `invalid_input`.

## The order of the checks of a call

When a request is wrong in several ways, the error is the first in this order:

1. not a JSON object: `invalid_input`; an unknown request key or a name that is not a
   text: `no_such_call`;
2. the time: `invalid_input`; the user (not `null`, not an existing `User` id or email):
   `unauthenticated`; the name: `no_such_call` (all `at: null`). For steps 1 and 2, and a
   `seed`'s checks before its transaction, `sic verify` asks only for an error: no user
   of the application can send these requests;
3. the shape of the **whole** input: an object, no unknown keys, every required value
   present, JSON types, integers in range, enum values, well formed timestamps:
   `invalid_input`, `at: null`;
4. each input in declared order: the `default` if absent, then `trim`, `length`, `min`,
   `max`, the `Email` form, the `Date`, and the records it points to (`not_found`), inside
   lists and structs too: at the input's line;
5. the permission (`allow`): `forbidden` at its line;
6. the steps, in order;
7. at the end of the transaction, `unique` keys and invariants, only those whose `reads`
   include an entity the transaction wrote, entity by entity in IR order, keys first:
   `conflict` at the key's line (`null` for `User`'s email), `invalid_input` at the
   invariant's line;
8. after the commit, the reactions: each in its own transaction, in event order, with the
   call's `now`; a failing reaction never changes the answer.

`allowed`: time, user, name; the shape of the inputs present; in order, only the inputs the
permission reads; `allow: anyone` is `true`, no user is `false`, a `me.<field>` the caller
lacks is `false`. `seed`: time, entity, `values` shape, state; then in a transaction the
fields with defaults and constraints (at each field's line), then keys and invariants; no
user. `schedule`: time, name, then the task as a transaction, then its reactions. `logic`:
the input checked like inputs (records arrive whole, not looked up), `requires`
(`invalid_input` at its line), then the code; its output is records of the input, unchanged.

## Errors and their line

| Error | `at` |
| --- | --- |
| a declared error (`require ... else`) | the `require`'s line |
| `forbidden` | the `allow` line (or the `require` a `crud` operation derives); for `me.<field>` without a record, the expression's line |
| `invalid_input` / `not_found` on an input's constraint or record | the input's line |
| `invalid_input` / `not_found` writing a field (`create`, `update`, a transition's `set`) | the field's line |
| `invalid_transition` | the transition's line |
| `restricted` | the line of the field with `on_delete: restrict` |
| `invalid_output`: a returned value or event field that does not fit its type | the `return`'s line, or the event field's |
| `invalid_input` from `days`/`hours`/`minutes`, `±` on instants out of range, a struct built outside its constraints | the expression's line |
| `internal`: anything unexpected | the running step's line, else the operation's; `sic verify` accepts none |

## Semantics that are easy to get wrong

- **Transactions**: every call is all or nothing, events included. `update`/`apply` on a
  read change every record found, read once before the first change; one record that
  cannot transition is `invalid_transition` and nothing changes. `delete` follows
  `on_delete` (`cascade` deletes, `clear` empties, `restrict` fails) and removes the record
  from every `many<...>`.
- **Text**: `trim` removes exactly Python's `str.strip()` white space (not JavaScript's
  `trim`: `U+FEFF` and `U+200B` stay, `U+001C`–`U+001F` and `U+0085` go); trim before the
  length check. Length and order are by code points. `case: insensitive` compares
  `str.lower()` (not case folding) and applies when either side is insensitive, also to
  `startsWith`, `endsWith`, `contains` and `unique` keys.
- **Email**: `^[^@\s]+@[^@\s]+$` on the whole text, white space as above.
- **Patterns**: every pattern (email, `Date`, `Timestamp`) matches the whole text, with no
  final line feed allowed, and digits are ASCII `0-9` only (a `\d` that accepts other
  scripts' digits is wrong).
- **Integer**: exact arithmetic, checked only when written, returned or emitted; `/`
  truncates toward zero, `%` takes the dividend's sign; division by zero is `internal`.
  `Decimal` is a double; a `Decimal` without fraction goes where an `Integer` goes.
- **Time**: `now` is fixed for the whole call; `date(t)` is the day in the manifest's
  `timezone`; `Duration` within ±315537897599999 ms.
- **Comparisons**: references are equal if they point to the same record, lists element
  by element, two missing values are equal. `&&`, `||` and `? :` evaluate lazily.
- **Reads**: `where` is evaluated per record, left to right; an expression that can fail
  fails only when some record reaches it. `order_by` puts missing values **last**, also
  with `desc` (tell a database `NULLS LAST`); equal keys keep creation order; without
  `order_by` the result is a set. A page takes the records after `after` in the read's
  order, at most `limit`; `next` is the last one returned when more follow.
- **Values**: `many<...>` drops repetitions keeping the first; a field not given takes its
  `default`; a `me` node reads the caller's record (none: `forbidden` at its line).
- **Concurrent calls** (`together`): the result must be that of some serial order; a call
  the store gives up answers `retry` and writes nothing. Running them one at a time passes.

## The verify loop

`sic verify` runs the whole gate in one command; read only what fails:

```bash
sic verify <project>
sic verify <project> --driver memory --sessions 1 --steps 100   # faster, while iterating
```

1. Fix the **specification** first (`sic check`, the examples on the interpreter), then
   the backend's **examples**: each failure names the example and its line.
2. Then the **semantics** cases: they target the runtime; the message shows the request,
   the interpreter's answer and yours.
3. Then the **random sessions**: read the shrunk sequence, find which rule's edge it hits
   (often an off-by-one on a comparison or two checks in another order), fix the backend.
4. Finish with the default run (all drivers, 3 sessions). Only then is the backend done.

If the interpreter itself does something the person did not want, the backend is not the
problem: the specification is. Stop and say so.
