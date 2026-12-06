# The verification gate — `sic verify` (draft)

`sic verify` is the gate that checks that a project's backend does what the specification
says. This page lists what it runs, what it checks on every answer, how a failure is
reported and how much the gate can be trusted. It is for whoever writes a backend and
whoever wants to know what "verified" means.

The backend is project code, in any language ([`native.md`](native.md)); `sic` never reads
it. It talks to it only through the drivers the manifest declares
([`driver.md`](driver.md)). It sends the drivers and the reference interpreter the same
requests, and compares the answers and the data. It knows nothing about the project: it
derives everything it tests from the IR.

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py verify examples/shopping-list
```

```text
OK   build: npm ci --prefix native/typescript --no-audit --no-fund
OK   memory: the spec's examples (15 examples)
OK   memory: logic OrderForShopping: 40 cases meet its guarantees
OK   memory: the language's semantics (262 cases)
OK   memory: random sessions
OK   sqlite: the spec's examples (15 examples)
OK   sqlite: logic OrderForShopping: 40 cases meet its guarantees
OK   sqlite: the language's semantics (262 cases)
OK   sqlite: random sessions
3 sessions, seed 0: 1906 requests (998 answered with an error, 484 naming the rule), 1906 answers and as many dumps compared, 0 failing
```

The options: `--driver` (one or more; by default every driver of the manifest),
`--cases` (40: the cases of each `logic`), `--sessions` (3), `--steps` (300 requests per
session, after the initial records), `--seed` (0: same seed, same requests) and
`--shrink-seconds` (120, the maximum time to shrink a failure). A project without
`backend:` in its manifest has nothing to verify: `sic test` runs its examples on the
interpreter.

## What it tests

1. **The build.** If the manifest declares one, `sic` writes the IR
   (`<project>/.sic/ir.json`, passed as `SIC_IR`) and runs the build once, in the
   project's folder. If it fails, `sic verify` shows the end of its output and stops.
2. For each driver, on a store of its own:
   1. **The specification's examples.** `sic` runs every example itself, each on a fresh
      driver: the records of `given` become `seed` requests, then the `call`, the
      `schedule` or the `logic` of `when`. Every answer and, after every request, all
      the data (`dump`) must be the interpreter's: the example's `then` is checked on
      the interpreter, and the backend must end in the same state. Nobody translates the
      examples into the backend's tests.
   2. **The logic's cases.** For each `logic`, `sic` makes cases from the IR (records and
      inputs that meet `requires` and the constraints, long lists, texts in upper and
      lower case) and sends them with the driver's `logic` request: every answer must
      meet every guarantee. A failure prints the case and, when the guarantees admit
      only one result, that result.
   3. **The language's semantics.** A fixed list of requests that `sic` builds from the
      IR on the rules of [`runtime.md`](runtime.md), on a fresh driver, each compared
      with the interpreter like any other request (the answer with its `at`, then all
      the data). It is deterministic: the same IR gives the same requests. It pins down
      what a runtime written by hand most easily gets subtly wrong:
      - the white space `trim` removes (Python's `str.strip()`: `U+001C`–`U+001F` and
        `U+0085` are white space, `U+FEFF` and `U+200B` are not);
      - lengths in code points;
      - case-insensitive comparison as the interpreter does it (its lower case: `ß` is
        not `SS`, a final `Σ`, `İ`);
      - the order of texts by code points (and by their lower case when insensitive,
        with missing values and ties on the first keys);
      - the timestamps accepted (0 to 3 digits of fraction, `Z`) and refused (an offset,
        four digits, lower case, 29 February of a common year, hour 24, second 60,
        year 0);
      - the edges of `Integer` and `Duration` (±(2^53 - 1) accepted, one more refused,
        `5.0` is `5`, a sum out of the range, a span that leaves years 1 to 9999);
      - ids written as integral floats (`3.0`, in inputs, fields and the user);
      - the order of the checks (requests wrong in two ways at once).

      After a case whose data differ the phase stops, since the next ones would compare
      different data. It prints `OK   <driver>: the language's semantics (N cases)`.
   4. **Random sessions.** The same random requests go to the driver and to the
      interpreter, aimed at the specification's edges ([the requests](#the-requests)).
      After each request the answer and all the data are compared: this is the
      differential test. On every answer, from the backend and from the interpreter, the
      properties that come from the specification's rules are checked: this is the
      property-based test. Now and then a few calls go together (`together`), and the
      answers and the data must be those of some serial order of them.
3. A line per driver and phase, and a summary of the sessions. The exit code is 1 if
   anything failed.

Ids are opaque ([`driver.md`](driver.md)): each backend numbers its records as it likes
(a single counter, one per entity, random, texts). For each driver the gate keeps a
one-to-one mapping, per entity, between the interpreter's ids and the backend's: after
each request it pairs the records the two created, by content (references included) and
then by id order, sends the requests to the backend with its own ids, and compares
answers and data with the interpreter's. `tests/check_ids.py` tests this with a backend
that numbers its records another way (it passes) and with one that links a record to
the wrong one (it does not pass).

A query that returns an `all` read without `order_by` gives a set
([`syntax.md`](syntax.md)): its answer is compared without looking at the order. For an
`unlinkable` entity (D40) the gate also checks the ids: when there are at least 8 paired
records, the backend's ids must not follow the order in which the records were created,
which is the order of the interpreter's ids. By chance this would happen less than once
in 40,000.

An error answer is also compared on its rule: the code and the line of the rule (`at`)
must be the interpreter's ([`runtime.md`](runtime.md#errors-and-their-line)).

The gate asks for neither a transport nor a login: how to reach the backend and who the
user is are the project's choices, and the drivers run without them. Going through the
driver makes the gate independent of the language: a backend in any language that
implements `sic-driver@0.1` is verified with the same tests, without writing new ones.

## The properties

They hold for any request, valid or not:

| Property | Where it comes from |
| --- | --- |
| an operation fails only with an error it declares (`errors` in the IR) or with one of the driver's (`invalid_input`, `unauthenticated`, `no_such_call`) | the `require`s, the inputs, the constraints |
| an error from the operation's rules names its rule (`at`) | the IR: every rule has its line |
| no answer is `internal` | |
| a failed request and a query change no data | transactions |
| the data always respects types, constraints, `unique` keys and `invariants`, and points only to records that exist | the entities |
| a state changes only through a declared transition | `states.transitions` |

The properties are checked on the interpreter too: if it is the interpreter that
violates one, the problem is in the semantics or in the specification, and the gate
says so once, for every driver.

## The requests

The project's IR generates them:

- **the initial records**: a few records per entity, first those the others point to,
  all with valid values;
- **the operations and the queries**, with inputs taken from the types and the
  constraints, pushed toward the edges (`min - 1`, `max + 1`, maximum length plus one,
  uppercase, spaces) and toward collisions: few texts, taken from the specification's
  examples, few emails, the records that exist. The user of the request is often one of
  those the input's records lead to (the members of a list's household, the organizer of
  a booking), so permissions pass often enough to get deep;
- **broken requests**: missing fields, extra fields or fields of the wrong type, values
  just outside the type (`2.5` for an integer, `2026-02-30`), inputs that are not
  objects, lines that are not JSON, records that do not exist, malformed users and
  times. They are not left to chance: every field of every operation and of every entity
  is in turn removed and filled with an almost valid value, and every almost valid value
  of a type comes out before any repeats, so every session tests them all;
- **records written directly**, valid and broken, **scheduled tasks**, **names that do
  not exist** and **calls together**;
- **data at the specification's edges**, read from the IR's expressions, types and
  constraints ([`tools/sic_edges.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_edges.py)):
  for a `Timestamp` compared with `now` or with `now ± span` (`item.bought_at < now -
  days(7)`), a request runs exactly at the instant on the edge for a record, or 1 ms
  either side, after writing a record on the edge first when none is there; two times
  are often one constant span apart, or 1 ms more or less; the `Integer` operands of a
  `+` or `-` often take ±(2^53 - 1), so that a result out of the range gets written; a
  `case: insensitive` field or input often takes another case of a text already in the
  data, under the same parent first; the fields an `order_by` or a logic's guarantees
  sort by often take a value a record already has, so that the tie-break decides; an
  input compared with a field (`room.price_per_hour <= input.max_price`) often takes a
  value of that field in the data; ids are now and then written as integral floats.

## When something goes wrong

The gate shrinks the sequence to the shortest one that still fails the same way (delta
debugging: it removes pieces of requests and tries again on fresh drivers) and prints
it. If the sequence is made of initial records plus a single request, it also prints it
as a specification example, with the interpreter's result:

```yaml
example: found by sic verify (seed 0)
given:
  - create: User
    as: user_1
    set: { email: anna@example.com }
  - create: Household
    as: household_2
    set: { name: Home, members: [user_1] }
actor: user_1
now: "2026-01-03T10:00:00.000Z"
when:
  call: CreateShoppingList
  with: { name: Groceries, household: household_2 }
then:
  - count: ShoppingList
    equals: 1
```

Added to the specification, it becomes an example that every run checks: every incident
becomes an example. `sic fix` ([`autofix.md`](autofix.md)) uses the same shrinking and
the same printing for production incidents.

## What it found

On its first runs, when the backends were still generated by packs:

- `CreateShoppingList` can fail with `not_found` (a household that does not exist), but
  the IR did not declare it: now every operation with an input that points to records
  declares it, even inside lists and structs;
- with the second test project, [`examples/meeting-rooms`](https://github.com/massimilianoenea/siclang/tree/main/examples/meeting-rooms),
  the check did not accept the `crud` operations in examples and `DeleteX` did not
  declare `restricted`;
- the `crud` operation `UpdateRoom` put rooms back in service: an absent field took its
  `default` instead of staying as it was;
- `AddItem` on an item already on the list adds up the quantities: with a quantity of
  2^53 - 1 the total went out of the integer range and ended up in the data. Now
  `Integer` has that range everywhere, checked on write.

On backends written by hand (December 6, 2026), the defects of a first version were all
edges of the protocol and of the error model (which line an input error carries, the
order of the checks outside calls, the form of an email, ids out of range): `sic verify`
found every one, and [`runtime.md`](runtime.md) now states them.

## How good the gate is

`tests/check_edges.py` proves the edges and the semantic phase: 20 backends, each the
interpreter made wrong in one way on one of the two examples (a comparison with `now`
off by one on its edge in a scheduled task's `where` and in a `require`, an `Integer`
sum without its range check, case-insensitive texts told apart in a merge, a `unique`
key and an order, a tie-break reversed or dropped, JavaScript's own trim, length and
order of texts, `Date.parse`'s timestamps, each input checked whole in turn, the
permission before the input), and every one must fail the **default** `sic verify` (3
sessions of 300 requests, seed 0). The comparisons with `now` only the random sessions
can find; the others fail in the semantic phase at least.

Before that, a backend written by hand for the shopping list was broken on purpose,
one piece at a time, with 64 alterations (permissions, constraints, error codes,
case-insensitive text, numbers, ordering and pages, missing values, transactions,
reactions and scheduled tasks, side effects, error lines), and we watched whether the
gate noticed. That run was made on an earlier version of the gate, before it ran the
examples itself and before the data at the boundaries:

| What ran | Caught |
| --- | --- |
| the examples alone | 20 of 64 |
| the random sessions, by default | 53 of 64, and all 17 alterations of permissions and checks |
| examples and sessions | 56 of 64 |
| plus 20 sessions on three seeds, and the logic's cases | 61 of 64 |
| plus 20 sessions of 1,000 requests on five more seeds | 63 of 64 |

What the default sessions missed needed data that chance rarely makes: a quantity next
to 2^53 on an item that exists, two names that differ only by case in the same list,
two items in the same even aisle. The one alteration nothing caught, in about 100,000
requests, was `<=` instead of `<` in a scheduled task's time condition: only a
`bought_at` exactly seven days before `now` shows it. These are the cases the edges and
the semantic phase now target: that alteration and the others like it are in
`tests/check_edges.py`, caught by the default gate.
Lines and branches of that backend run under the default gate: about 95% and 88%.

## Limits

- Unexpected errors do not come out of the random sessions (no answer is `internal`),
  and the gate cannot inject one into project code: `tests/check_autofix.py` breaks the
  examples' backends on purpose and follows the incident to `sic fix`.
- Integrations always fail in the interpreter and in the drivers, which do not wire
  them: the gate tests only the fallback (`on_failure`). The project's binding is tested
  by the project's own tests.
- The gate verifies the stores the drivers run on: a store used in production should
  have its driver in the manifest. What the drivers do not run (the transport, the
  login, the scheduler, the startup) is tested by the project's tests and, for the
  transport, by the screens gate ([`screens.md`](screens.md)).
- `together` checks small batches of calls for a serial order; it is not a load test of
  the store's isolation under production traffic.
- A rule that random data rarely reaches and the edges do not name (a rare combination
  of states, a value no constraint or comparison points to) needs an example of the
  specification.
