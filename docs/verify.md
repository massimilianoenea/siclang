# The verification gate — `sic verify` (draft)

`sic verify` checks that every target of a project does what the specification says,
with the same tests for all of them, whatever the language. It knows nothing about the
project: it derives everything it tests from the IR.

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py verify examples/shopping-list
```

```text
OK   typescript: build and tsc --strict
OK   rust: build
OK   typescript: the spec's examples on memory (8 examples)
OK   typescript: the spec's examples on postgres (8 examples)
OK   rust: the spec's examples on memory (8 examples)
OK   rust: the spec's examples on postgres (8 examples)
OK   typescript/memory: random sessions
OK   typescript/postgres: random sessions
OK   rust/memory: random sessions
OK   rust/postgres: random sessions
3 sessions, seed 0: 949 requests (579 answered with an error, 289 naming the rule), 3796 answers and as many dumps compared, 0 failing
```

With `SIC_DATABASE_URL` it also tests Postgres, if the manifest uses it. The options:
`--target` (one or more; by default all the packs), `--sessions` (3), `--steps` (300
requests per session, after the initial records), `--seed` (0: same seed, same
requests) and `--shrink-seconds` (120, the maximum time to shrink a failure).

## What it tests

1. **The build.** Each target is generated in `<project>/.sic/verify/<target>`, with
   its driver ([`driver.md`](driver.md)) and the project code, and compiled:
   `tsc --strict` for TypeScript, `cargo build` for Rust. The compiler must be on the
   `PATH` (Node.js, or a Rust toolchain with `cargo`): if it is missing, `sic verify`
   says so. If the build does not pass, it shows the compiler's errors, each one in full
   (the first twelve), and the folder where to run it again to see them all.
2. **The specification's examples**, compiled into each target's tests (`node --test`,
   `cargo test`), in memory and on Postgres.
3. **Random sessions**, through the driver. The same requests go to every target and to
   the reference interpreter. After each request the response and all the data (`dump`)
   are compared: this is the differential test. And on every response, from every target
   and from the interpreter, the properties that come from the specification's rules are
   checked: this is the property-based test.

Ids are opaque ([`driver.md`](driver.md)): each target numbers its records as it likes
(a single counter, one per entity, a Postgres sequence that skips numbers). For each
target the gate keeps a one-to-one mapping, per entity, between the interpreter's ids
and the target's: after each request it pairs the records the two created, by content
(references included) and then by id order, sends the requests to the target with its
own ids, and compares responses and data with the interpreter's.
`tests/check_ids.py` tests this with a pack that numbers each entity on its own (it
passes) and with the same pack linking a record to the wrong one (it does not pass).

A query that returns an `all` read without `order_by` gives a set
([`syntax.md`](syntax.md)): its response is compared without looking at the order,
because the order of a target's records follows its ids. For an `unlinkable` entity
(D40) the gate also checks the ids: when there are at least 8 paired records, the
target's ids must not follow the order in which the records were created, which is the
order of the interpreter's ids. By chance this would happen less than once in 40,000.
`tests/check_ids.py` tests this with an `unlinkable` entity on the shopping list: with
random ids it passes, with the same pack giving them in order it does not pass.

The gate asks for neither telemetry nor a transport: how to reach the service and what
to observe of it are the project's choices ([`native.md`](native.md),
[`observability.md`](observability.md)), and the `verify` drivers run without them.

An error response is also compared on its rule: the code and the line of the rule
(`at`, in every driver response) must be the interpreter's.

Going through the driver makes the gate independent of the language and of the
transport: a new target that implements `sic-driver@0.1` is verified with the same
tests, without writing new ones.

## The properties

They hold for any request, valid or not:

| Property | Where it comes from |
| --- | --- |
| an operation fails only with an error it declares (`errors` in the IR) or with one of the driver's (`invalid_input`, `unauthenticated`, `no_such_call`) | the `require`s, the inputs, the constraints |
| an error from the operation's rules names its rule (`at`) | the IR: every rule has its line |
| no response is `internal` | |
| a failed request and a query change no data | transactions |
| the data always respects types, constraints, `unique` keys and `invariants`, and points only to records that exist | the entities |
| a state changes only through a declared transition | `states.transitions` |

The properties are checked on the interpreter too: if it is the interpreter that
violates one, the problem is in the semantics or in the specification, and the gate
says so.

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
  objects, lines that are not JSON, records
  that do not exist, malformed users and times. They are not left to chance: every field
  of every operation and of every entity is in turn removed and filled with an almost
  valid value, and every almost valid value of a type comes out before any repeats, so
  every session tests them all;
- **records written directly**, valid and broken, **scheduled tasks** and **names that
  do not exist**.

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

Added to the specification, it becomes a test in every target: every incident becomes
an example. `sic fix` ([`autofix.md`](autofix.md)) uses the same shrinking and the same
printing for production incidents.

## What it found

On the first run, on projects that already passed all the tests of phase 1:

- `CreateShoppingList` can fail with `not_found` (a household that does not exist), but
  the IR did not declare it: now every operation with an input that points to records
  declares it, even inside lists and structs;
- with the second test project, [`examples/meeting-rooms`](https://github.com/massimilianoenea/siclang/tree/main/examples/meeting-rooms),
  the check did not accept the `crud` operations in examples, `DeleteX` did not declare
  `restricted`, and the generators got wrong constructs that the shopping list does not
  use;
- the `crud` operation `UpdateRoom` put rooms back in service: an absent field took its
  `default` instead of staying as it was;
- the Rust SQL schema created the tables in alphabetical order, with the foreign keys
  inside `CREATE TABLE`: on Postgres `Booking` pointed to `Room` before it existed;
- `AddItem` on an item already on the list adds up the quantities: with a quantity of
  2^53 - 1 the total went out of the integer range and ended up in the data, in the
  interpreter and in both targets. Now `Integer` has that range in every
  implementation, not only in the contract.

## How good the gate is

To measure it, the runtimes, the generators and the reference interpreter are broken by
hand, one piece at a time, and we watch whether the gate notices. Of 20 alterations
(integers with a decimal point accepted, times with hour 24 or minute 60, required
fields left empty, wrong error codes, empty bodies, nonexistent states in the seeds,
case-insensitive text comparisons, missing values in orderings, ids with a decimal
point in the interpreter) `sic verify examples/meeting-rooms --sessions 2` catches 18.
The other 2 do not change the behavior: a later check rejects the same value.
The same for phase 3: a transition reported at the entity's line instead of its own, in
TypeScript, is caught by the rule comparison (shrunk to 21 requests).

## Limits

- Unexpected errors do not come out of the random sessions (no response is `internal`):
  `tests/check_telemetry.py` tests them, injecting one into each target.
- Free logic (`logic`) is not called from outside: the `sic lock` gate tests it.
- Integrations always fail in the interpreter, and so do the targets' drivers, which do
  not connect them: the gate tests only the fallback (`on_failure`).
- Shrinking restarts the drivers at every attempt: with Postgres it can take a minute.
