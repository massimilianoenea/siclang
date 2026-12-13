# The verification gate — `sic verify` (draft)

`sic verify` is the gate that checks that a project's backend does what the specification
says. It runs the whole gate in one command: first what needs no backend (`sic check`, the
examples on the reference interpreter, the mutants no phase catches), then the backend; it
stops at the first phase that fails. This page lists what it runs, what it checks on every answer, how a failure is
reported and what it cannot do. It is for whoever writes a backend and whoever wants to know
what "verified" means.

The backend is project code, in any language ([`native.md`](native.md)). `sic` never reads
it: it talks to it through the drivers the manifest declares ([`driver.md`](driver.md)). It
sends the drivers and the reference interpreter the same requests and compares answers and
data. It knows nothing of the project: it derives everything from the IR.

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official python tools/sic.py verify examples/shopping-list
```

```text
OK   sic check: 41 declarations, 0 warnings
OK   the spec's examples on the interpreter (15 examples)
WARN mutants: 4 of 86 survive, each a rule the gate cannot tell apart from this change: give it an example on its edge, or leave it if no request can see it
     spec/households.md:59  InviteMember: unknown_user checked after already_member
     spec/lists.md:130  AddItem: the step emit dropped
     spec/ordering.md:79  ShoppingRoute: order by `item.name` descending
     spec/ordering.md:30  LocateNewItem: the step update dropped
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
| `--mutants` | measure the gate on the specification instead ([How good the gate is](#how-good-the-gate-is)) | |
| `--jobs` | with `--mutants`, processes at once | one per CPU |

A project without `backend:` in its manifest stops after the phases that need no backend,
with exit code 2. The exit code is 1 if anything failed.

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

A line per driver and phase, then a summary of the sessions. A failing phase prints what
differs as briefly as it can still be acted on: of a record, only the fields that differ
(`Loan#9.returned_at: the interpreter null, it absent`); failures with the same cause,
once ids and lines are set aside, once, followed by the examples or cases that share it;
at most three causes, then how many more.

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
interpreter's ([`runtime.md`](runtime.md#errors-and-their-line)). Except on the gate's own
requests (D58): a request wrong before the application's logic is reached (the request line,
the time, a user that is not a `User`, an unknown name, a `seed`'s values and state) must
fail, with any error, since no user of the application can send it. A `seed`'s transaction
(the fields' constraints, keys and invariants) is compared like any other.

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
  household, a booking's organizer), so permissions pass often enough to get deep. A few
  valid calls of every operation are sent again right after with no user, so that every
  permission is seen refusing;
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
  - two inputs compared with each other, maybe one span apart (`input.ends_at >
    input.starts_at`, `input.ends_at <= input.starts_at + hours(8)`), and an input compared
    with a constant (`input.by > minutes(0)`): a valid call is often sent again right after
    with them exactly on the edge, or 1 (1 ms) either side. The call as drawn is played too,
    so the checks after the edge are still reached;
  - ids are now and then written as integral floats.

## When something goes wrong

The gate shrinks the sequence to the shortest one that still fails the same way (delta
debugging: it removes pieces of requests and retries on fresh drivers) and prints it. The
requests name records by their ids, and ids follow the order records are made in: when a
request that made records is removed, the ones that stay are moved to the records their own
run makes, so a record the failure does not need never stays only to keep an id. If the
sequence is initial records plus one request, it also prints it as a specification example,
with the interpreter's result:

```gherkin
Feature: found by sic verify

  Scenario: found by sic verify (seed 0)
    Given this User exists:
      | as     | email            |
      | user_1 | anna@example.com |
    And this Household exists:
      | as          | name | members  |
      | household_2 | Home | [user_1] |
    And I am user_1
    And it is 2026-01-03T10:00:00.000Z
    When I call CreateShoppingList with { name: Groceries, household: household_2 }
    Then there is 1 ShoppingList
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

`sic verify --mutants` measures it on a project's own specification, with no backend:

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official python tools/sic.py verify examples/meeting-rooms --mutants
```

```text
139 mutants of the specification; each phase of the gate runs on each, 3 sessions of 300 steps, seed 0
  the spec's examples        catch 59/139 (42%)
  the language's semantics   catch 58/139 (42%)
  random sessions            catch 110/139 (79%)
  the gate                   catches 133/139 (96%)
  by operator: bound 14/14, invariant 2/2, edge 14/15, number 4/6, transition 2/2, unique 1/1, flip 31/31, allow 15/15, drop 20/20, error 8/8, line 9/9, move 3/4, order 10/12

6 mutant(s) no phase catches: a rule the gate cannot tell apart from this change. Give it an example on its edge, or it is equivalent (no request can see it):
  spec/bookings.md:38  `booking.ends_at <= booking.starts_at + hours(8)` with 9 for 8
  ...
```

A mutant is the specification with one small change, made on the IR by fixed operators:

| Operator | The change |
| --- | --- |
| `edge` | a comparison on its other side of the edge: `<` for `<=`, `>=` for `>` |
| `flip` | `==` for `!=`, `&&` for `\|\|`, and back |
| `number` | an `Integer` written in an expression, one more |
| `drop` | a `require`, `update`, `delete`, `apply` or `emit` step taken out |
| `move` | a `require` checked after the one that follows it |
| `error` | a `require` that answers another error of the same operation |
| `line` | an error that names the line below its own |
| `allow` | a permission loosened: anyone signed in for a rule, anyone at all for `authenticated` |
| `bound` | a constraint loosened by one (`min`, `max`, `length`) or dropped (`trim`, `case`), in every place it stands |
| `order` | an `order_by` key reversed, the last tie-break dropped |
| `unique`, `invariant` | a key or an invariant dropped |
| `transition` | a transition no longer from one of its states |

Each mutant stands behind the driver contract in place of a backend, while the oracle keeps
the specification as written; each phase of `sic verify` runs on every mutant on its own.
The same specification, seed, sessions and steps give the same report. `--jobs` sets how many
processes run at once (one per CPU by default); `--sessions`, `--steps` and `--seed` are
those of `sic verify`.

A mutant no phase catches is a rule the gate cannot tell apart from a slightly different one.
Either it needs an example on its edge (exactly at the limit, two records that touch), or the
change is equivalent: no request can see it (a check that can only fail after another one
already failed, an order that a `logic` then decides alone). The project's backend is never
read or run: the number depends on the specification and on the gate, not on the language the
backend is written in. To mutate the backend's own code, established tools (mutmut, Stryker,
PIT...) can run `sic verify` as their test command.

On the two examples (December 7, 2026, seed 0):

| | Mutants | Default gate (3 sessions) | 20 sessions | Left at 20 sessions |
| --- | --- | --- | --- | --- |
| shopping list | 86 | 82 (95%) | 82 (95%) | 4, all equivalent |
| meeting rooms | 139 | 133 (96%) | 138 (99%) | 1, a tie-break of `RoomBookings` random data reach rarely |

The examples and the semantics cases each catch about 40%; the random sessions do most of the
work. One seed is one draw: over seeds 0 to 4 the default gate catches on average 78 of the
shopping list's 86 mutants (390 of 415 runs) and 133 of meeting rooms' 139 (665 of 690).
Calls with no user and calls with inputs on the edge of their comparisons (see the requests)
raised that from 386 and 653: every loosened permission is now caught on every seed. The first measure found four real gaps in the meeting rooms' specification (two
bookings that touch, an extension to exactly eight hours, the agenda's tie-break and its
start): each now has an example. The shopping list's four are equivalent: an unknown user
cannot already be a member, so the order of those two checks cannot be seen; the location of
a new item comes from an integration, which always fails in the gate (see the limits), so
dropping its event or its update changes nothing the gate can see; and `ShoppingRoute` sorts
the items its `logic` then orders alone.

`tests/check_edges.py` adds 20 backends, each the interpreter made wrong in one way in the
runtime rather than in the specification (JavaScript's trim, length and order of texts,
`Date.parse`'s timestamps, an `Integer` sum without its range check, the permission checked
before the input...): every one must fail the default `sic verify`.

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
