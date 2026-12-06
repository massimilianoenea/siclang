# The language's semantics, for a backend — v0.1 (draft)

This page says exactly what a backend must do: what every value, error and check means.
It is for whoever writes a backend, normally the AI.

SicLang generates no code (D52). The backend is project code, in `native/<target>/`, in
the language and with the libraries the project chooses ([`native.md`](native.md)). Written
once per project, the part described here is usually a small module that knows nothing of
the project's domain and reads everything from the IR. In the examples: `native/typescript/runtime.ts`
(shopping list) and `native/python/siclang_rt.py` (meeting rooms). SicLang ships no runtime
to copy.

The semantics is defined by the reference interpreter
([`tools/sic_run.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_run.py),
behind the driver in [`tools/sic_reference.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_reference.py)).
`sic verify` compares the backend with it ([`verify.md`](verify.md)). Where this page and
the interpreter disagree, one has a bug: open an issue.

## The IR is the source

The backend reads the specification from the IR ([`ir.md`](ir.md)), the JSON that `sic ir`
writes: types and constraints, entities (fields, states, transitions, `unique` keys,
invariants), the inputs and errors of every operation, and the line (`at`) of every rule.

- Under `sic`, `SIC_IR` is the absolute path of the IR written for that run. The backend
  reads it, or keeps its own copy, which must be the IR of the specification being verified.
- In production the server needs the IR too. The deploy runs `sic ir <project>` (it writes
  `<project>/.sic/ir.json`) before starting it, or ships the backend's copy. The examples
  read `SIC_IR` and, without it, `<project>/.sic/ir.json`.
- **Never write a line of the specification by hand in the backend.** Read every `at` from
  the IR, found by meaning: an operation's `require` by its error, a field by its name, a
  transition by its name. When the specification changes, the lines move and the backend
  follows.

## Values

A value arrives from the driver or the transport as JSON ([`driver.md`](driver.md#values-in-json)).
It is checked in two phases: first its shape, then its constraints and records (see
[the order of the checks](#the-order-of-the-checks)).

### Text

- **`trim`** removes white space at both ends. White space is what Python's `str.strip()`
  removes: tab, line feed, vertical tab, form feed, carriage return, `U+001C`–`U+001F`,
  space, `U+0085`, `U+00A0`, `U+1680`, `U+2000`–`U+200A`, `U+2028`, `U+2029`, `U+202F`,
  `U+205F`, `U+3000`. `U+FEFF` (byte order mark) and `U+200B` (zero width space) are not
  white space. A language whose own trim differs (JavaScript's removes `U+FEFF` and keeps
  `U+001C`–`U+001F` and `U+0085`) must not use it as it is.
- **`length`** counts code points, not UTF-16 units, bytes or what a reader sees as one
  character: `"😀"` is 1, an `e` plus a combining accent is 2. `size()` on a text counts
  the same way.
- **Order**: by code points, one at a time. A language that compares UTF-16 units orders
  `"😀"` and `"ﬀ"` the other way.
- **`case: insensitive`** changes only comparisons: the text is kept as written. Two texts
  are equal when their lower case is equal. Lower case is Unicode's default mapping, as
  Python's `str.lower()` gives it, not case folding: `"ß"` and `"SS"` differ, `"É"` and
  `"é"` are equal, a final `"Σ"` becomes `"ς"`, `"İ"` becomes two code points. Order is by
  the code points of the lower case.
- A comparison is insensitive when either side is: a field, an input or a named type with
  `case: insensitive`, or a rule parameter of such a type. The same holds for `startsWith`,
  `endsWith`, `contains` and `unique` keys.
- On entry into a field or input: first `trim`, then the length check on the trimmed text.

### Email

A text with exactly one `@`, at least one character on each side, and no white space
anywhere. The pattern is `^[^@\s]+@[^@\s]+$` on the whole text, with white space as above:
a final line feed is `invalid_input`. Nothing else is checked (no domain, no length).
Emails are compared with their case unless a type says otherwise. The built-in `User`'s
`email` is unique with its case.

### Integer

- Range: -(2^53 - 1) to 2^53 - 1. In JSON, a number with no fractional part (`5.0` is
  `5`). Outside the range: `invalid_input`.
- Arithmetic is exact: the interpreter uses integers of any size. A value is checked only
  when written into a field or input, returned or emitted. A sum of two large quantities
  that leaves the range is `invalid_input` at the line of the field it is written into,
  and nothing is written. A backend whose numbers are doubles must still compute such sums
  exactly, or know they cannot occur.
- `/` between integers truncates toward zero (`-7 / 2` is `-3`). `%` takes the sign of the
  dividend (`-7 % 2` is `-1`). Division by zero is an unexpected error (`internal`).

### Decimal

A finite binary64 float (IEEE 754 double), as a JSON number is in most languages. `5` and
`5.0` are the same `Decimal`. Arithmetic is binary64. `Integer` with `Decimal` gives
`Decimal`.

- `/` keeps the fraction if either side is a `Decimal` (`5 / 2` of two `Decimal`s is
  `2.5`); only two `Integer`s divide as integers. `%` takes the sign of the dividend (`-7.5 % 2`
  is `-1.5`, C's `fmod`). Division by zero is `internal`.
- A `Decimal` with no fraction goes where an `Integer` goes, checked on the value (D50),
  wherever it comes from: input, field or computation (`2.5 * 2` into an `Integer` field
  is `5`). With a fraction it is `invalid_input` there.

### Date

A real day written `YYYY-MM-DD`; `2026-02-30` is `invalid_input`. `date(t)` is the day of
the instant `t` in the manifest's time zone (`timezone`, UTC if missing, D38).

### Timestamp and Duration

- **`Timestamp` in JSON**: `YYYY-MM-DDTHH:MM:SSZ`, with 0 to 3 digits of fraction (`.1`,
  `.12`, `.123`), in UTC, a real instant, years 1 to 9999. Hour 24, minute 60, second 60
  and February 30 are `invalid_input`.
- Only that form. All of these are `invalid_input`: an offset (`+00:00`), four digits of
  fraction, a point with no digits, a lower-case `z` or `t`, a space for `T`, no seconds,
  a sign or five digits in the year, trailing space, fullwidth or Arabic-Indic digits,
  anything after `Z` (a line feed too). A parser like JavaScript's `Date.parse` accepts
  several of these.
- On output, always three digits of milliseconds.
- The precision is the millisecond. `now` is fixed for the whole call; if absent, it is
  the clock cut to the millisecond.
- **`Duration` in JSON**: a whole number of milliseconds, read like an `Integer` (`5.0` is
  `5`), at most the span from year 1 to year 9999 (±315537897599999 ms). Outside:
  `invalid_input`, `at: null`.
- A span the specification computes has the same limit. `days(n)`, `hours(n)`, `minutes(n)`
  beyond it, and a `+` or `-` on instants and durations that lands outside years 1 to 9999,
  are `invalid_input` at the line of the expression (see
  [the line of an expression](#the-line-of-an-expression)).

### Enumerations, states, references, lists

- An enumeration or state is one of its values, as text.
- A reference is the id of a record of that entity. The record must exist when the value
  enters an input or field (`not_found` otherwise).
- Ids are opaque: integers within ±(2^53 - 1), or texts if the driver's `ready` line says
  `"ids": "text"`. An integer id may arrive as a number with no fractional part (`3.0` is
  record 3), in inputs, fields and the request's user. An id of the wrong form or out of
  range is `invalid_input`, not `not_found`.
- `many<...>` removes repetitions, keeping the first.
- A struct has exactly its fields. An unknown key is `invalid_input`. A missing optional
  field stays missing.

## Expressions

- `==`, `!=` and `in` compare values. Two references are equal if they point to the same
  record, two lists if their elements are equal in order, two missing values are equal.
  Texts follow [Text](#text).
- `&&` and `||` evaluate the right side only if needed; `? :` only its branch.
- Reading a field of a missing value, a `one` that finds several records, or a text method
  on a missing value are unexpected errors (`internal`). The compiler's checks (E0221,
  E0215) keep them out of a valid specification.
- **An expression that can fail is evaluated only when needed.** In a read, `where` is
  evaluated per record, left to right. Take `item.state == "bought" && item.bought_at < now - days(7)`
  with a `now` in year 1: it fails only if some record is bought, and a read with no records
  does not fail. A backend that computes such a value once, before the read (to pass it to
  a database query, say), must fail only when the interpreter would: when some record
  reaches it.

### The line of an expression

Some expression nodes carry their own `at`, the line of the expression they are in:

- `me.<field>`: `forbidden` if the caller has no record (D39);
- a value with fields written in the expression: `invalid_input` if it does not fit its
  type (D48);
- `days`, `hours`, `minutes`, and `+` or `-` on a `Timestamp` or `Duration`:
  `invalid_input` out of range.

An error from one of these nodes carries the node's `at`. In a scheduled task's `where`, that
is the line of the `where`.

## Reads and order

- `all` with `where` keeps the records for which the condition is true. Without `order_by`
  it promises no order: `sic verify` compares the answer as a set.
- `order_by` compares key by key. Missing values come **last**, ascending or `desc`:
  `desc` reverses only the order of the present values (D53). A database whose default
  differs (Postgres puts `NULL`s first in `DESC`) must be told (`NULLS LAST`).
- On equal keys, the record created first comes first.
- A page (`page<E>`) takes the records after `input.after` in the order of the read, at
  most `input.limit`. The `after` record need not match the `where` any more. `next` is the
  last record returned when more follow, `null` otherwise.

## Writes and transactions

- Every call (operation, query, scheduled task, `seed`) is a transaction. It works on a
  copy of the data, and at the end either everything is written or nothing. A failed
  transaction also cancels the events it emitted.
- At the end, `unique` keys and invariants are checked, but only those whose `reads` (in
  the IR) include an entity the transaction wrote. A query checks none. Order: entity by
  entity as in the IR, `unique` keys first, then invariants.
- In a `unique` key two missing values are equal, and a text with `case: insensitive` is
  compared without case. Two records with the same key: `conflict` at the line of the
  `unique`. A record that breaks an invariant: `invalid_input` at the invariant's line.
- A value written into a field (`create`, `update`, a transition's `set`) goes through its
  type and constraints. An error is `invalid_input` (or `not_found` for a record that does
  not exist) at the field's line. A field not given takes its `default`.
- `update` and `apply` on a read work on every record the read finds, read once before
  the first change. In a `crud` update only the inputs that arrive change the record.
- `apply` from a state the transition does not start from: `invalid_transition` at the
  transition's line.
- `delete` follows `on_delete` for every field that points to the record: `cascade`
  deletes, `clear` empties, `restrict` is `restricted` at that field's line. The record
  also leaves every `many<...>` list.
- Ids: the interpreter numbers all records with one counter, which a failed transaction
  gives back. A backend numbers as it likes (D34): unique per entity, stable, random for an
  `unlinkable` entity (D40).

## The order of the checks

When a request is wrong in several ways, the error is the first one in this order. The
backend must keep the order: `sic verify` compares the code and the line.

### A call

```mermaid
flowchart TB
    A["1. the line is a JSON object"] --> B["2. the kind of request"]
    B --> C["3. the time"]
    C --> D["4. the user"]
    D --> E["5. the name"]
    E --> F["6. the shape of the whole input"]
    F --> G["7. each input in order:<br/>default, constraints, records"]
    G --> H["8. the permission"]
    H --> I["9. the steps"]
    I --> J["10. unique keys and invariants"]
    J --> K["11. after the commit: the reactions"]
```

1. The line is a JSON object (`NaN` and `Infinity` are not JSON), otherwise
   `invalid_input`. A request ends only at a line feed (`"\n"`); `U+2028` and `U+2029` may
   arrive raw inside a string and do not end it ([`driver.md`](driver.md#the-protocol)).
2. The kind of request: a key the contract does not have, or a name that is not a text, is
   `no_such_call`.
3. The time (`now`): `invalid_input`.
4. The user: `null`, the id of an existing `User` (`3.0` too), or `{"email": e}` with the
   email of a `User` (compared with its case). Anything else, an id that does not exist
   included, is `unauthenticated`. A pinned user and time (`pin`) replace the request's.
5. The name: `no_such_call`.
6. The shape of the **whole** input against its JSON types: an object, no unknown keys,
   every required value present, every value of its JSON type, integers in range,
   enumeration values, well formed timestamps. Every error is `invalid_input`.
7. Each input, in the order the operation declares them: an absent value takes its
   `default`; then the constraints of the type and of the input (`trim`, `length`, `min`,
   `max`), the `Email` form, the `Date`, and the records it points to (`not_found`), inside
   lists and structs too.
8. The permission: `forbidden`. A wrong input is reported as the input's error even
   without a user.
9. The steps, in order.
10. The `unique` keys and invariants, at the end of the transaction.
11. After the commit, the reactions (see [Reactions](#reactions)).

### `allowed`

Time, user and name as for a call. Then the shape of every input that is present. Then, in
the input's order, only the inputs the permission reads (`not_found` for a missing record).
With `allow: anyone` the answer is `true`. Otherwise, without a user, it is `false`; so is
a `me.<field>` the caller does not have. Nothing changes.

### `seed`

Time; the entity (`no_such_call`); `values` an object with no unknown fields and the shape
of every field; the state (a text, a state of the entity). Then, in a transaction: the
fields in order, with defaults, constraints and records (at each field's line); then the
`unique` keys and invariants. No user: a seed is not a call of the specification.

### `schedule`

Time, then the name (`no_such_call`). The task runs as a transaction at that time, then its
reactions.

### `logic`

The name (`no_such_call`); the input an object. Its records are whole records with their
`id`, checked like inputs (shape, constraints) without looking for them in the data: the
driver's records are never read or written. Then `requires` (`invalid_input` at the
condition's line), the logic, and its output: whole records, each one a record of the
input, unchanged.

### `together`

A list of `call` requests, otherwise `invalid_input`. Each call goes through its own checks.

## Errors and their line

Every error the specification can give has a code and a line (`at`). The backend gives the
same pair as the interpreter. `detail` is free text: nobody compares it.

| Error | `at` |
| --- | --- |
| the line is not JSON, the user is not one, the name does not exist, a `seed` with a state its entity does not have | `null` |
| `invalid_input` on the shape of the input: not an object, unknown key, missing required value, wrong JSON type, integer out of range, not a value of the enumeration, malformed timestamp | `null` |
| `invalid_input` on a constraint of an input (`length`, `min`, `max`), on the `Email` form or on a `Date` | the input's line |
| `not_found`: an input points to a record that does not exist | the input's line |
| `invalid_input` or `not_found` on write: a value that does not fit a field | the field's line |
| `forbidden` | the line of `allow` (or of the `require` a `crud` operation derives from it); for `me.<field>`, the line of the expression |
| a declared error (`require ... else: room_busy`) | the line of the `require` |
| `invalid_transition` | the transition's line |
| `conflict` | the line of the violated `unique` key; `null` for the built-in `User`'s `email` |
| `invalid_input` from an invariant | the invariant's line |
| `restricted` | the line of the field with `on_delete: restrict` that stopped the delete |
| `invalid_input` from a node with its own `at` | the line of the expression ([above](#the-line-of-an-expression)) |
| `invalid_output`: a returned value or an event field that does not fit its type (D51) | the line of the `return`, or of the field in the event's declaration |
| a failed integration with `on_failure: { error: name }` | the integration's line |
| a `requires` of a `logic` | the condition's line |
| a declared field of a `seed` for the built-in `User` | `null`: `User`'s fields have no line |

An **unexpected error** (an exception, a database that goes away) is `internal`. Its `at`
is the line of the step that was running, if the backend can tell, otherwise the line of
the operation's declaration.

- A `logic` whose code fails is `internal` at the line of the `logic`.
- A result that breaks a guarantee is `internal` at the line of the guarantee.
- `sic fix` relies on these two: an incident at the line of a `logic` or of one of its
  guarantees is the logic's code ([`autofix.md`](autofix.md)).
- `sic verify` expects no `internal` answer at all.

`retry` has no line: the store gave the call up for another one and nothing was written
([`driver.md`](driver.md#errors)).

## Reactions

The reactions of a call run after its commit, in the order of the events, each in its own
transaction, with the operation's `now`. An event emitted by a reaction starts its own
reactions after it.

A failing reaction, for any reason, does not change the operation's answer, which is
already written. An error of the specification is just the reaction not happening. An
unexpected error is an incident, if the project keeps them.

When to start them (before answering, after, on a queue) is the project's choice. Under
`sic` they have run when the call answers, so the data compared after every request
includes them.

## Integrations

Under `sic` the integrations are not wired: every call fails and `on_failure` decides, as
in the interpreter.

- `absent` gives a missing value.
- `{ error: name }` ends the call with that error at the integration's line.
- `{ return: expr }` is not run by the interpreter yet ([`ir.md`](ir.md#known-limits)).

In production the project's binding calls the real service. A call that fails, takes
longer than the project waits, or returns a result that does not fit the action's output
type is a failure, and `on_failure` decides the same way.

## Free logic

A `logic` is code the AI writes in the backend, from its `requires` and `guarantees`. The
runtime checks the input against the logic's types, then `requires` (`invalid_input` at
the condition's line), then runs it.

Checking the guarantees on every result in production is the backend's choice. The examples
do: a broken guarantee is then `internal` at its line. `sic verify` checks the logic on its
own, through the driver's `logic` request, on cases made from the IR. Every result must meet
every guarantee.

## Scheduled tasks

The specification says when (`cron` in the IR, in the manifest's time zone). The project's
scheduler says how, in `native/`. The runtime runs a task by name, at a time, in a
transaction, then its reactions.

## Calls at the same time

A backend may run calls at the same time, each in its own transaction. The result, answers
and data, must be that of some order of the calls, one after the other. A call the store
gives up for another answers `retry` and writes nothing. `sic verify` sends batches with
`together` and checks that some serial order of the calls not retried explains answers and
data. A backend that runs them one at a time passes.

## How `sic verify` checks it

Everything on this page is exercised through the driver ([`verify.md`](verify.md)):

- the specification's examples;
- the logic's cases;
- the language's semantics: a fixed list of requests built from the IR on these rules (the
  trim set, lengths, case-insensitive comparison and order, order of texts, timestamps
  accepted and refused, edges of `Integer` and `Duration`, ids written as floats, the order
  of the checks);
- random sessions aimed at the specification's edges: times on and around a comparison
  with `now`, integer sums at the ends of the range, texts that collide by case, records
  that share an ordering key.
