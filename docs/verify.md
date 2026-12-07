# The verification gate — `sic verify` (draft)

`sic verify` is the gate that checks that a project's backend does what the specification
says. This page lists what it runs, what it checks on every answer, how a failure is
reported and what it cannot do. It is for whoever writes a backend and whoever wants to know
what "verified" means.

The backend is project code, in any language ([`native.md`](native.md)). `sic` never reads
it: it talks to it through the drivers the manifest declares ([`driver.md`](driver.md)). It
sends the drivers and the reference interpreter the same requests and compares answers and
data. It knows nothing of the project: it derives everything from the IR.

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

| Option | What | Default |
| --- | --- | --- |
| `--driver` | one or more drivers to check | every driver of the manifest |
| `--cases` | cases for each `logic` | 40 |
| `--sessions` | random sessions | 3 |
| `--steps` | requests per session, after the initial records | 300 |
| `--seed` | same seed, same requests | 0 |
| `--shrink-seconds` | most time spent shrinking a failure | 120 |

A project without `backend:` in its manifest has nothing to verify: `sic test` runs its
examples on the interpreter. The exit code is 1 if anything failed.

## What it tests

```mermaid
flowchart LR
    B["build<br/>(once)"] --> E
    subgraph D ["for each driver, on its own store"]
        direction LR
        E["1. the spec's<br/>examples"] --> L["2. the logic's<br/>cases"]
        L --> M["3. the language's<br/>semantics"]
        M --> R["4. random<br/>sessions"]
    end
```

**The build.** If the manifest declares one, `sic` writes the IR (`<project>/.sic/ir.json`,
passed as `SIC_IR`) and runs the build once in the project's folder. If it fails, `sic verify`
shows the end of its output and stops.

Then, for each driver, on a store of its own:

1. **The specification's examples.** Each example runs on a fresh driver. The records of
   `given` become `seed` requests, then comes the `call`, `schedule` or `logic` of `when`.
   Every answer and, after every request, all the data (`dump`) must be the interpreter's.
   The example's `then` is checked on the interpreter, so the backend must end in the same
   state. Nobody translates examples into backend tests.
2. **The logic's cases.** For each `logic`, `sic` makes cases from the IR (records and
   inputs that meet `requires` and the constraints, long lists, texts in upper and lower
   case) and sends them with the driver's `logic` request. Every answer must meet every
   guarantee. A failure prints the case and, when the guarantees admit only one result,
   that result.
3. **The language's semantics.** A fixed list of requests built from the IR on the rules of
   [`runtime.md`](runtime.md), on a fresh driver, each compared with the interpreter like
   any request. It is deterministic. It pins down what a hand-written runtime most easily
   gets subtly wrong:
   - white space removed by `trim`, lengths in code points, case-insensitive comparison and
     order of texts;
   - timestamps accepted and refused;
   - the edges of `Integer` and `Duration`;
   - ids written as integral floats (`3.0`);
   - the order of the checks (requests wrong in two ways at once).

   After a case whose data differ the phase stops, since the next ones would compare
   different data. It prints `OK   <driver>: the language's semantics (N cases)`.
4. **Random sessions.** The same random requests go to the driver and the interpreter,
   aimed at the specification's edges ([the requests](#the-requests)). After each request
   the answer and all the data are compared: the differential test. On every answer, from
   the backend and the interpreter, the properties that come from the specification's rules
   are checked: the property-based test. Now and then a few calls go together
   (`together`), and answers and data must be those of some serial order of them.

A line per driver and phase, then a summary of the sessions.

**Ids.** Ids are opaque ([`driver.md`](driver.md)): each backend numbers its records as it
likes. For each driver the gate keeps a one-to-one mapping, per entity, between the
interpreter's ids and the backend's. After each request it pairs the records the two
created, by content (references included) and then by id order, sends the backend its own
ids, and compares answers and data. `tests/check_ids.py` tests this with a backend that
numbers its records another way (it passes) and with one that links a record to the wrong
one (it does not pass).

**Order.** A query that returns an `all` read without `order_by` gives a set
([`syntax.md`](syntax.md)): the answer is compared without looking at the order. For an
`unlinkable` entity (D40) the gate also checks the ids: with at least 8 paired records, the
backend's ids must not follow the order in which the records were created. By chance that
would happen less than once in 40,000.

**Errors.** An error answer is also compared on its rule: code and line (`at`) must be the
interpreter's ([`runtime.md`](runtime.md#errors-and-their-line)).

**What the gate does not ask.** It asks for no transport and no login: how to reach the
backend and who the user is are the project's choices. Going through the driver makes the
gate independent of the language: a backend in any language that implements
`sic-driver@0.1` is verified with the same tests.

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

The properties are checked on the interpreter too. If the interpreter violates one, the
problem is in the semantics or the specification, and the gate says so once, for every
driver.

## The requests

The project's IR generates them:

- **the initial records**: a few per entity, first those the others point to, all valid;
- **operations and queries**, with inputs taken from the types and constraints, pushed toward
  the edges (`min - 1`, `max + 1`, maximum length plus one, uppercase, spaces) and toward
  collisions (few texts, taken from the examples; few emails; records that exist). The
  request's user is often one the input's records lead to (the members of a list's
  household, a booking's organizer), so permissions pass often enough to get deep;
- **broken requests**: missing, extra or wrongly typed fields, values just outside the type
  (`2.5` for an integer, `2026-02-30`), inputs that are not objects, lines that are not
  JSON, records that do not exist, malformed users and times. They are not left to chance:
  every field of every operation and entity is in turn removed and filled with an almost
  valid value, and every almost valid value of a type comes out before any repeats, so every
  session tries them all;
- **records written directly** (valid and broken), **scheduled tasks**, **names that do not
  exist** and **calls together**;
- **data at the specification's edges**, read from the IR's expressions, types and
  constraints ([`tools/sic_edges.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_edges.py)):
  - a `Timestamp` compared with `now` or `now ± span` (`item.bought_at < now - days(7)`): a
    request runs exactly on the edge for a record, or 1 ms either side, after writing a
    record on the edge if none is there;
  - two times are often one constant span apart, or 1 ms more or less;
  - the `Integer` operands of `+` or `-` often take ±(2^53 - 1), so a result out of range
    gets written;
  - a `case: insensitive` field or input often takes another case of a text already in the
    data, under the same parent first;
  - the fields an `order_by` or a logic's guarantees sort by often take a value a record
    already has, so the tie-break decides;
  - an input compared with a field (`room.price_per_hour <= input.max_price`) often takes a
    value of that field in the data;
  - ids are now and then written as integral floats.

## When something goes wrong

The gate shrinks the sequence to the shortest one that still fails the same way (delta
debugging: it removes pieces of requests and retries on fresh drivers) and prints it. The
requests name records by their ids, and ids follow the order records are made in: when a
request that made records is removed, the ones that stay are moved to the records their own
run makes, so a record the failure does not need never stays only to keep an id. If the
sequence is initial records plus one request, it also prints it as a specification example,
with the interpreter's result:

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
printing for production incidents.

## What it found

On its first runs it found gaps in the specification and in the IR: errors an operation could
give without declaring them, an `Integer` that overflowed in a sum, and `crud` details. On
the hand-written backends (December 6, 2026) it found every defect of a first version, all of
them edges of the protocol and of the error model: which line an input error carries, the
order of the checks, the form of an email, ids out of range. [`runtime.md`](runtime.md) now
states them.

## How good the gate is

`tests/check_edges.py` makes 20 backends, each the interpreter made wrong in one way on one of
the two examples: a comparison with `now` off by one on its edge, an `Integer` sum without its
range check, case-insensitive texts told apart, a `unique` key and an order, a reversed or
dropped tie-break, JavaScript's own trim, length and order of texts, `Date.parse`'s
timestamps, the permission checked before the input. Every one must fail the **default**
`sic verify` (3 sessions of 300 requests, seed 0). Only the random sessions can find the
comparisons with `now`; the others fail in the semantic phase at least.

An earlier measure, before the gate ran examples and the edge data: a hand-written shopping
list backend broken on purpose in 64 ways. The examples alone caught 20, the default random
sessions 53 (all 17 of permissions and checks), examples and sessions 56, and more sessions
on more seeds 63. What was missed needed data chance rarely makes. The one alteration nothing
caught (`<=` for `<` in a scheduled task's time condition) is now in `tests/check_edges.py`
and caught by the default gate.

## Limits

- Unexpected errors do not come out of the random sessions (no answer is `internal`), and
  the gate cannot inject one into project code. `tests/check_autofix.py` breaks the examples'
  backends on purpose and follows the incident to `sic fix`.
- Integrations always fail in the interpreter and the drivers, which do not wire them: the
  gate tests only the fallback (`on_failure`). The project's own tests cover the binding.
- The gate verifies the stores the drivers run on: a store used in production should have a
  driver in the manifest. What drivers do not run (transport, login, scheduler, startup) is
  covered by the project's tests and, for the transport, the screens gate
  ([`screens.md`](screens.md)).
- `together` checks small batches of calls for a serial order. It is not a load test.
- A rule that random data rarely reaches and the edges do not name (a rare combination of
  states, a value no constraint or comparison points to) needs an example.
