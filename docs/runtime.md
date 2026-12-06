# The language's semantics, for a backend — v0.1 (draft)

This page states the language's semantics precisely. It is for whoever writes a
backend (the AI): it says what every value, every error and every check must do.

SicLang generates no code (D52): the backend is project code, written by the AI in
`native/<target>/` in the language and with the libraries the project chooses
([`native.md`](native.md)). Whatever the language, the backend must do what the
specification says, with the language's semantics: the same values, the same errors with
the same lines, the same order of the checks.

Written once per project, this part is usually a small module that knows nothing of the
project's domain and reads everything from the IR. In the examples it is
`native/typescript/runtime.ts` (shopping list) and `native/python/siclang_rt.py` (meeting
rooms). The rest of the backend (what each operation does, the stores, the transport, the
login) uses it.

This page is the guideline the project's AI follows to write that module. It describes
semantics and checks, never code: how to write it, and with which libraries, is the
project's choice, and SicLang ships no runtime to copy or to depend on. The semantics is
defined by the reference interpreter ([`tools/sic_run.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_run.py),
behind the driver in [`tools/sic_reference.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_reference.py)),
and `sic verify` compares the backend with it ([`verify.md`](verify.md)). Where this page
and the interpreter disagree, one of the two has a bug: it becomes an issue.

## The IR is the source

The runtime reads the specification from the IR ([`ir.md`](ir.md)), the JSON that
`sic ir` writes: the types and their constraints, the entities with their fields, states,
transitions, `unique` keys and invariants, the inputs of every operation, the errors it
can give, and the line (`at`) of every rule.

- Under `sic` (the build, the drivers) `SIC_IR` is the absolute path of the IR written for
  that run. The backend reads it, or keeps a copy of its own: it must be the IR of the
  specification being verified.
- In production the server needs the IR too: the deploy runs `sic ir <project>` (it writes
  `<project>/.sic/ir.json`) before starting it, or ships the copy the backend keeps. The
  examples read `SIC_IR` and, without it, `<project>/.sic/ir.json`.
- **A line of the specification is never written by hand in the backend.** Every `at` is
  read from the IR, found by meaning: the `require` of an operation by its error, a field
  by its name, a transition by its name. When the specification changes, the lines move
  and the backend follows without a change.

## Values

A value comes in from the driver or the transport as JSON ([`driver.md`](driver.md#values-in-json))
and is checked in two phases (see [the order of the checks](#the-order-of-the-checks)):
first its shape, then its constraints and records.

### Text

- `trim` removes the white space at both ends, the characters Unicode calls white space:
  tab, line feed, vertical tab, form feed, carriage return, `U+001C`–`U+001F`, space,
  `U+0085`, `U+00A0`, `U+1680`, `U+2000`–`U+200A`, `U+2028`, `U+2029`, `U+202F`,
  `U+205F`, `U+3000` (the interpreter's `str.strip()`, in Python). `U+FEFF` (the byte
  order mark) and `U+200B` (zero width space) are not white space. A language whose own
  trim removes a different set (JavaScript's `trim()` removes `U+FEFF` and keeps
  `U+001C`–`U+001F` and `U+0085`) must not use it as it is.
- `length` counts **code points**, not UTF-16 units nor bytes nor what a reader sees as
  one character: `"😀"` is 1 long, an `e` followed by a combining accent is 2.
  `size()` on a text counts the same way.
- The order of texts is the order of their code points, compared one at a time (a
  language that compares UTF-16 units orders `"😀"` and `"ﬀ"` the other way).
- `case: insensitive` changes only comparisons: the text is kept as written. Two texts are
  equal when their **lower case** is equal (Unicode's default lower-case mapping, as
  Python's `str.lower()` gives it, not case folding: `"ß"` and `"SS"` are different, `"É"`
  and `"é"` are the same, a final `"Σ"` becomes `"ς"`, `"İ"` becomes two code points), and
  they are ordered by the code points of their lower case. A comparison is insensitive when either side is: a field, an input
  or a named type with `case: insensitive`, or a rule parameter of such a type. The same
  holds for `startsWith`, `endsWith` and `contains`, and for `unique` keys.
- When a value enters a field or an input: first `trim`, then the length check on the
  trimmed text.

### Email

A text with exactly one `@`, at least one character before and after it, and no white
space anywhere (the pattern `^[^@\s]+@[^@\s]+$`, with white space as above, matched
against the whole text: a final line feed is `invalid_input`). Nothing else is checked:
no domain rules, no length. Emails are compared with their case, unless
a type says otherwise; the built-in `User`'s `email` is unique with its case.

### Integer

- From -(2^53 - 1) to 2^53 - 1. On the wire a number with no fractional part (`5.0` is
  `5`); anything outside the range is `invalid_input`.
- Arithmetic is exact: the interpreter computes with integers of any size, and a value
  is checked only when it is written into a field or an input, returned or emitted. A sum
  of two large quantities that goes out of the range is `invalid_input` at the line of
  the field it is written into, and nothing is written. A backend whose numbers are
  doubles must still compute these sums exactly (or know they cannot occur).
- `/` between two integers truncates toward zero (`-7 / 2` is `-3`); `%` takes the sign
  of the dividend (`-7 % 2` is `-1`). Division by zero is an unexpected error
  (`internal`).

### Decimal

A binary64 floating-point number (IEEE 754 double), finite: what a JSON number is in
most languages. A `Decimal` is one whether or not it has a fraction: `5` and `5.0` are
the same `Decimal`. Arithmetic is binary64 arithmetic. An `Integer` with a `Decimal`
gives a `Decimal`.

- `/` keeps the fraction when either side is a `Decimal` (`5 / 2` of two `Decimal`s is
  `2.5`); only two `Integer`s divide as integers. `%` takes the sign of the dividend, as
  for integers (`-7.5 % 2` is `-1.5`, C's `fmod`). Division by zero is an unexpected
  error (`internal`).
- A `Decimal` with no fraction goes where an `Integer` goes, checked on the value
  (D50), wherever it comes from: an input, a field, or a computation (`2.5 * 2` into an
  `Integer` field is `5`). One with a fraction is `invalid_input` there.

### Date

A real day written `YYYY-MM-DD`: `2026-02-30` is `invalid_input`. `date(t)` is the day of
the instant `t` in the manifest's time zone (`timezone`, UTC without it, D38).

### Timestamp and Duration

- On the wire a `Timestamp` is `YYYY-MM-DDTHH:MM:SSZ` with 0 to 3 digits of fraction
  (`.1`, `.12`, `.123`), in UTC, and a real instant: hour 24, minute 60, second 60 or
  February 30 are `invalid_input`. Years go from 1 to 9999. Only that form: an offset
  (`+00:00`), four digits of fraction, a point without digits, a lower-case `z` or `t`, a
  space for `T`, no seconds, a sign or five digits in the year, a space after are all
  `invalid_input` (a parser like JavaScript's `Date.parse` accepts several of them). On
  output it is always written with three digits of milliseconds. The digits are ASCII
  only (fullwidth or Arabic-Indic digits are `invalid_input`), and nothing follows the
  `Z`, not even a line feed.
- The precision is the millisecond. `now` is fixed for the whole call; without one, it is
  the clock, cut to the millisecond.
- On the wire a `Duration` is a whole number of milliseconds, read as an `Integer` is
  (`5.0` is `5`), and no longer than the span from year 1 to year 9999
  (±315537897599999 ms); outside it is `invalid_input`, `at: null`. A span the
  specification computes has the same limit: `days(n)`,
  `hours(n)`, `minutes(n)` beyond it, and a `+` or `-` on instants and durations whose
  result falls outside years 1 to 9999, are `invalid_input` at the line of the
  expression (see [the line of an expression](#the-line-of-an-expression)).

### Enumerations, states, references, lists

- An enumeration or a state is one of its values, as text.
- A reference is the id of a record of that entity, which must exist when the value
  enters an input or a field (`not_found` otherwise). Ids are opaque: integers within
  ±(2^53 - 1), or texts if the driver's `ready` line says so (`"ids": "text"`). An
  integer id may arrive as a number with no fractional part (`3.0` is the record 3), in
  inputs, in fields and in the request's user. An id of the wrong form, or out of range,
  is `invalid_input`, not `not_found`.
- A `many<...>` removes repetitions, keeping the first of each.
- A struct has exactly its fields: a key it does not have is `invalid_input`; a missing
  optional field is missing.

## Expressions

- `==`, `!=` and `in` compare values; two references are equal when they point to the
  same record; two lists when their elements are equal in order; two missing values are
  equal. Texts as in [Text](#text).
- `&&` and `||` evaluate their right side only when needed, and `? :` only its branch.
- Reading a field of a missing value, `one` finding more than one record, or a text
  method on a missing value are unexpected errors (`internal`): the compiler's checks
  (E0221, E0215) keep them out of a valid specification.
- **An expression that can fail is evaluated only when it is needed.** In a read, the
  `where` is evaluated for each record, from left to right: `item.state == "bought" &&
  item.bought_at < now - days(7)` with a `now` in year 1 fails only if some record is
  bought, and a read with no records does not fail. A backend that computes such a value
  once, before the read (to pass it to a database query, for example), must fail only
  when the interpreter would: when some record reaches it.

### The line of an expression

In the IR some expression nodes have their own `at`, the line of the expression they are
in: `me.<field>` (`forbidden` if the caller has no record, D39), a value with fields
written in the expression (`invalid_input` if it does not fit its type, D48), `days`,
`hours`, `minutes`, and `+` or `-` on a `Timestamp` or a `Duration` (`invalid_input`
out of range). An error from one of these nodes carries the node's `at`: in a scheduled
task's `where`, the line of that `where`.

## Reads and order

- `all` with `where` keeps the records for which the condition is true. Without
  `order_by` it promises no order: `sic verify` compares its answer as a set.
- `order_by` compares key by key. Missing values come **last**, whether the key is
  ascending or `desc`: `desc` reverses only the order of the present values (D53). A
  database whose default differs (Postgres puts `NULL`s first in a `DESC` order) needs it
  said explicitly (`NULLS LAST`).
- On equal keys, the record created first comes first.
- A page (`page<E>`) takes the records after `input.after` in the order of the read (the
  `after` record need not match the `where` any more), at most `input.limit` of them;
  `next` is the last one returned when more follow, `null` otherwise.

## Writes and transactions

- Every call (operation, query, scheduled task, `seed`) is a transaction: it works on a
  copy of the data and at the end either everything is written or nothing is. A
  transaction that fails also cancels the events it emitted.
- At the end of a transaction the `unique` keys and the invariants are checked, only
  those whose `reads` (in the IR) include an entity the transaction wrote; a query writes
  nothing and checks none. They are checked entity by entity in the IR's order, first the
  `unique` keys, then the invariants. In a `unique` key two missing values are equal, and
  a text with `case: insensitive` is compared without case. Two records with the same key
  are `conflict` at the line of the `unique`; a record that breaks an invariant is
  `invalid_input` at the line of the invariant.
- A value written into a field (`create`, `update`, a transition's `set`) goes through
  its type and constraints: an error is `invalid_input` (or `not_found` for a record
  that does not exist) at the field's line. A field not given takes its `default`.
- `update` and `apply` on a read work on every record the read finds, read once before
  the first change. In a `crud` update only the inputs that arrive change the record.
- `apply` from a state the transition does not start from is `invalid_transition` at the
  transition's line.
- `delete` follows `on_delete` for every field that points to the record: `cascade`
  deletes, `clear` empties, `restrict` is `restricted` at the line of that field. The
  record also leaves every `many<...>` list.
- Ids: the interpreter numbers all records with one counter, which a failed transaction
  gives back. A backend numbers its records as it likes (D34): unique per entity,
  stable, and random for an `unlinkable` entity (D40).

## The order of the checks

When a request is wrong in several ways, the error is the first one in this order. The
backend must keep it: `sic verify` compares the code and the line.

### A call

1. The line is a JSON object (`NaN` and `Infinity` are not JSON): otherwise
   `invalid_input`. A request is one line, ended by a line feed (`"\n"`) only: `U+2028`
   and `U+2029` may arrive raw inside a string, and are not line ends
   ([`driver.md`](driver.md#the-protocol)).
2. The kind of request: a key the contract does not have, or a name that is not a text,
   is `no_such_call`.
3. The time (`now`): `invalid_input`.
4. The user: `null`, the id of an existing `User` (`3.0` too), or `{"email": e}` with the
   email of a `User` (compared with its case). Anything else, an id that does not exist included, is
   `unauthenticated`. A pinned user and time (`pin`) take the place of those of the
   request.
5. The name: `no_such_call`.
6. The shape of the **whole** input, against its wire types: an object, no unknown keys,
   every required value present, every value of its JSON type, integers in range,
   enumeration values, timestamps well formed. Every error is `invalid_input`.
7. Then each input in the order the operation declares them: an absent value takes its
   `default`; then the type's and the input's constraints (`trim`, `length`, `min`,
   `max`), the `Email` form, the `Date`, and the records it points to (`not_found`),
   inside lists and structs too.
8. The permission: `forbidden`. A request with a wrong input is answered with the input's
   error even without a user.
9. The steps, in order.
10. The `unique` keys and the invariants, at the end of the transaction.
11. After the commit, the reactions (see [Reactions](#reactions)).

### `allowed`

The time, the user and the name as for a call; then the shape of every input that is
present; then, in the input's order, only the inputs the permission reads (`not_found`
for a missing record). With `allow: anyone` the answer is `true`; otherwise, without a
user, it is `false`, and a `me.<field>` the caller does not have is `false` too. Nothing
changes.

### `seed`

The time; the entity (`no_such_call`); `values` an object, no unknown fields, the shape
of every field; the state (a text, a state of the entity); then, in a transaction, the
fields in their order with defaults, constraints and records (at each field's line);
the `unique` keys and the invariants. No user: a seed is not a call of the
specification.

### `schedule`

The time, then the name (`no_such_call`). The task runs as a transaction at that time,
then its reactions.

### `logic`

The name (`no_such_call`); the input an object; its records are whole records with their
id, checked like inputs (shape, constraints), without looking for them in the data: the
driver's records are never read or written. Then `requires` (`invalid_input` at the line
of the condition), the logic, and its output: whole records, each one a record of the
input, unchanged.

### `together`

A list of `call` requests, otherwise `invalid_input`. Each call goes through its own
checks.

## Errors and their line

Every error the specification can give has a code and a line (`at`), and the backend
gives the same pair as the interpreter. `detail` is free text: nobody compares it.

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

An **unexpected error** (an exception, a database that goes away) is `internal`. Its
`at` is the line of the step that was running when the backend can tell it, otherwise
the line of the operation's declaration. A `logic` whose code fails is `internal` at the
line of the `logic`; a result that breaks a guarantee is `internal` at the line of the
guarantee. `sic fix` relies on these two: an incident at the line of a `logic` or of
one of its guarantees is the logic's code ([`autofix.md`](autofix.md)). `sic verify`
expects no `internal` answer at all.

`retry` has no line: the store gave the call up for another one and nothing was written
([`driver.md`](driver.md#errors)).

## Reactions

The reactions of a call run after its commit, in the order of the events, each in its
own transaction, with the operation's `now`. An event emitted by a reaction starts its
own reactions after it. A reaction that fails, for any reason, does not change the
answer of the operation, which has already been written: an error of the specification
is simply the reaction not happening, an unexpected error is an incident if the project
keeps them. When to start them (before answering, after, on a queue) is the project's
choice; under `sic` they have run when the call answers, so that the data compared after
every request includes them.

## Integrations

Under `sic` the integrations are not wired: every call fails and `on_failure` decides,
as in the interpreter: `absent` gives a missing value, `{ error: name }` ends the call
with that error at the integration's line (`{ return: expr }` is not run by the
interpreter yet, [`ir.md`](ir.md#known-limits)). In production the project's binding calls the
real service; a call that fails, that takes longer than the project waits, or whose
result does not fit the action's output type, is a failure, and `on_failure` decides in
the same way.

## Free logic

A `logic` is code the AI writes in the backend, from its `requires` and its
`guarantees`. The runtime checks its input against the logic's types, then `requires`
(`invalid_input` at the condition's line), then runs it. Whether to check the guarantees
on every result in production is the backend's choice; the examples do, and a broken
guarantee is then `internal` at its line. `sic verify` checks the logic on its own,
through the driver's `logic` request, on cases made from the IR, and every result must
meet every guarantee.

## Scheduled tasks

The specification says when (`cron` in the IR, in the manifest's time zone); the
project's scheduler says how, in `native/`. The runtime runs a task by name, at a time,
in a transaction, and then its reactions.

## Calls at the same time

A backend may run calls at the same time, each in its own transaction. The result must
be that of some order of the calls one after the other: answers and data. A call that
the store gives up for another one answers `retry` and writes nothing. `sic verify`
sends batches of calls with `together` and checks that some serial order of the calls
not retried explains the answers and the data; a backend that runs them one at a time
passes.

## How `sic verify` checks it

Every point of this page is exercised through the driver
([`verify.md`](verify.md)): the specification's examples, the logic's cases, the
language's semantics (a fixed list of requests that `sic` builds from the IR on these
rules: the trim set, lengths in code points, case-insensitive comparison and order, the
order of texts, the timestamps accepted and refused, the edges of `Integer` and
`Duration`, ids written as floats, the order of the checks), and the random sessions,
which aim at the specification's edges (times on and around a comparison with `now`,
integer sums at the ends of the range, texts that collide by case, records that share an
ordering key).
