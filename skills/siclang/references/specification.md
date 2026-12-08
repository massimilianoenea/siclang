# Writing the specification

Everything you need to write a specification is on this page: do not look for other pages
or for example projects. When `sic check` reports a code, its message says what to write.

## The manifest and the files

```yaml
# project.yaml
name: library                # lower case, digits, dashes
language: 0.1
docs_language: en            # the language of the prose
timezone: Europe/Rome        # schedules and date(t) run in it; UTC if missing
toolchain: sic@0.1.0
backend:                     # added with the backend (references/backend.md)
  drivers:
    memory: python3 native/python/driver.py
```

- `spec/*.md`: Markdown. The prose is the documentation; the compiler reads only the blocks
  fenced ```yaml sic. Each file starts with its one `module` block (`module: Lending` +
  `uses: [People]`), and lists in `uses` every module whose names it uses (imports are not
  transitive; fields reached by navigation do not count).
- Inside a block `---` separates declarations. The first key gives the kind and the name.
- Names: PascalCase for types, entities, operations, queries, events, modules; snake_case
  for fields, states, rules, errors, fixtures; an example's name is a sentence.

## Prose first

Write the sentence the person would say, then the block that formalizes it, right below.
Every rule in a block has a sentence above it. Keep the prose true when the block changes.

## YAML traps

- Quote times and instants: `at: "03:00"`, `now: "2026-12-09T03:00:00Z"`.
- Never bare `yes`, `no`, `on`, `off`. No anchors, aliases or tags.
- An expression that starts with `!` goes in quotes: `"!(x in y)"`.
- Long expressions, or ones with `? :`, go on several lines with `>-`.
- A comma in an unquoted flow value splits it (`{ name: Rossi, Mario }` is E0001): quote it.

## Types

Base types: `Text`, `Integer` (±(2^53 − 1)), `Decimal`, `Boolean`, `Date`, `Timestamp`,
`Duration`, `Email`. `T?` optional, `list<T>`, `many<E>` (a set of references),
`page<E>` (only as a query's output). `User` is built in: an entity with a unique `email`,
created by the project's login, never by an operation (E0216); in examples `given` creates it.

A field is `name: Type` or `name: { type: Type, ... }` with `length: 1..80`, `min`, `max`,
`trim: true`, `case: insensitive|sensitive`, `default`, and on references
`on_delete: cascade|restrict|clear` (required on a reference to a deletable entity, E0207).

```yaml sic
type: ItemName          # an alias: a base and constraints
base: Text
length: 1..80
trim: true
case: insensitive
---
type: Shelf             # a type with fields
fields:
  aisle: { type: Integer, min: 1 }
---
type: Kind              # an enumeration
values: [book, tool, game]
```

## Declarations

`module`, `type`, `entity`, `crud`, `rule`, `operation`, `query`, `event`, `reaction`,
`schedule`, `logic`, `integration`, `fixture`, `example`.

```yaml sic
entity: Loan
fields:
  item: { type: Item, on_delete: restrict }
  borrower: { type: User, on_delete: cascade }
  borrowed_at: Timestamp
  due_at: Timestamp
  returned_at: Timestamp?
states:
  values: [open, closed]
  initial: open
  transitions:
    give_back: { from: open, to: closed, set: { returned_at: now } }   # also clear: [field]
unique:
  - fields: [item]
    where: loan.state == "open"        # optional condition
invariants:
  due_after_start: loan.due_at > loan.borrowed_at
---
entity: Person
fields:
  user: { type: User, on_delete: cascade }
  role: Role
unique:
  - fields: [user]
me: user               # me.role is the caller's Person's role; no record: forbidden
---
crud: Item
actions: [create, read, update, delete]
allow: me.role == "librarian"        # `record` is the record acted on
---
rule: is_borrower
params: { loan: Loan }
expr: loan.borrower == me
```

- `state` changes only through transitions; `from` takes a state or a list. A text in a
  `unique` needs `case` (E0231). `unlinkable: true` on an entity: ids reveal no order.
- A record has no `id` field in the specification: compare records directly
  (`loan.item == item`, `loan.borrower == me`) and order by a field (equal keys keep
  creation order). `me` is the caller's record itself: `me.role`, never `me.user`.
- `me:` is on one entity only, on a required `User` field with its own `unique` (E0217).

### Operations and queries

```yaml sic
operation: Borrow
input:
  item: Item
  days: { type: Integer, min: 1, max: 30, default: 14 }
output: Loan
allow: authenticated                 # anyone | authenticated | an expression
steps:
  - let: taken
    exists: Loan
    where: loan.item == input.item && loan.state == "open"
  - require: "!taken"
    else: already_on_loan
  - create: Loan
    as: loan
    set: { item: input.item, borrower: me, borrowed_at: now, due_at: now + days(input.days) }
  - emit: Borrowed
    with: { loan: loan }
  - return: loan
```

| Step | Form |
| --- | --- |
| `let` | `let: x` + `value: expr`, or a read |
| `require` | `require: expr` + `else: error_name` (declares the error) |
| `if` | `if: expr` + `then: [steps]` + `else: [steps]` |
| `create` | `create: Entity` + `as: x` + `set: {...}` |
| `update` | `update: expr` or an `all` read, + `set: {...}` and/or `clear: [...]` |
| `apply` | `apply: transition` + `to: expr` or an `all` read |
| `delete` | `delete: expr` or a read |
| `emit` | `emit: Event` + `with: {...}` |
| `return` | `return: expr` or a read |

- **The order of the steps is behavior**: when a request breaks two `require`s, the first
  one's error is the answer. Put them in the order the person expects.
- Reads: `one: E` (needs a `unique` whose fields the `where` fixes by equality, E0215;
  `null` if none), `all: E` (a set, or a list with `order_by: [x.f]` / `[{ desc: x.f }]`),
  `count: E`, `exists: E`, each with `where:`. The record is the entity in snake_case
  (`Loan` → `loan`), or `as:`. No reverse navigation: "the loans of a person" is a read.
- In `update`/`apply`/`delete` on a read, every record found, read once; inside `set` the
  record has the read's name. One record that cannot make the transition: nothing changes.
- A `query` cannot write (E0261). `output: page<E>` + `page: 20` takes the undeclared
  inputs `after` and `limit` and must end returning an `all` read of `E` with `order_by`
  (E0263); the result is `{items, next}`.
- `allow` false is `forbidden`. A value that may be missing needs `has(x.f)` or
  `x != null` before use (E0221). Empty a field with `clear`, never `null`.

### Events, reactions, schedules, logic, integrations

```yaml sic
event: Borrowed
fields: { loan: Loan }
---
reaction: NotifyOwner
on_event: Borrowed
steps:                       # `event` is the event; runs after the commit, on its own
  - update: event.loan.item
    set: { times_borrowed: event.loan.item.times_borrowed + 1 }
---
schedule: CloseOverdue
every: day                   # N minutes (N divides 60), N hours (divides 24), day, week
at: "03:00"                  # only for day and week, in the manifest's timezone
steps:
  - apply: give_back
    to:
      all: Loan
      where: loan.state == "open" && loan.due_at < now - days(30)
---
logic: Order                 # code you write in the backend, described by guarantees
input: { items: list<Item> }
output: list<Item>
requires:
  distinct: all_distinct(input.items.map(i, i.name))
guarantees:
  same: same_elements(output, input.items)
  by_name: consecutive(output).all(p, p.a.name <= p.b.name)
---
integration: Catalog
actions:
  locate: { input: { name: ItemName }, output: Shelf? }
on_failure: absent           # or { error: name }
```

E0412: the guarantees admit more than one result (add a tie-break); E0413: none.

## Expressions

CEL: `== != < <= > >=`, `&& || !`, `+ - * / %`, `in`, `? :`, `[a, b]`, `x[0]`, macros
`all`, `exists`, `exists_one`, `map`, `filter`, `has()`, `size()`, and the text methods
`startsWith`, `endsWith`, `contains` (no others, no regular expressions: E0105).
Variables: `me`, `now`, `input`, `output` (logic, example), `record` (crud), `event`
(reaction), the read's record. Functions: `days(n)`, `hours(n)`, `minutes(n)`, `date(t)`
(the day in the timezone), `date("2026-12-05")`, `same_elements`, `all_distinct`,
`consecutive` (pairs `a`, `b`); rules, logics and `Integration.action(...)` are called
like functions.

- `Date` and `Timestamp` do not compare (E0210). `Timestamp ± Duration`,
  `Timestamp - Timestamp`, `Duration ± Duration`; `Integer / Integer` stays `Integer`.
- A value with fields: `{ aisle: 1 }` in YAML, `{"aisle": 1}` in CEL, typed by its place.
- An enum value can be written bare where the field is that enum (`set: { kind: book }`).
- `case: insensitive` belongs to the type: comparisons and text methods ignore case.
- Returned values and event fields are checked against their type (`invalid_output`).

## Examples

**In `given` and `when.with` values are data** (`name: Milk` is a text, `members: [anna]`
the record created as `anna`, `by: 90 minutes` a duration); everywhere else they are
expressions (`"bread"` in quotes).

```yaml sic
fixture: office
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Item
    as: drill
    set: { name: Drill, kind: tool }
---
example: an item already on loan cannot be borrowed
given:
  - fixture: office
  - create: Loan
    as: first
    set: { item: drill, borrower: anna, borrowed_at: "2026-03-01T09:00:00Z", due_at: "2026-03-10T09:00:00Z" }
actor: anna
now: "2026-03-02T09:00:00Z"
when:
  call: Borrow
  with: { item: drill }
then: { error: already_on_loan }
---
example: a free item can be borrowed for 30 days at most
given:
  - fixture: office
actor: anna
now: "2026-03-02T09:00:00Z"
when:
  call: Borrow
  with: { item: drill, days: 30 }
then:
  - expect: output.due_at == now + days(30)
  - count: Loan
    where: loan.item == drill
    equals: 1
---
example: 31 days is too long
like: a free item can be borrowed for 30 days at most   # a copy of the other, changed
with: { days: 31 }                                       # only the inputs that change
then: { error: invalid_input }
```

- `given` holds only two kinds of step: `fixture: name`, and `create` with `as` and `set`
  (all three required). There is no `update` or `delete` in `given`: create the record
  already as it must be (a field's value, `state`).
- `actor` fixes `me`, `now` the time (`2026-01-01T00:00:00Z` if unset: set it whenever a
  rule reads time). `when` is `call` + `with`, or `schedule: Name`. `then` is
  `{ error: code }` or checks: `expect`, `count` + `equals`, `exists`, `none`.
- `like`: its own `given` is added after the other's; `actor`, `now`, `when`, `then`
  replace the other's; `with` changes only the inputs it names.
- For each rule: one example where it holds, one where it fails, and the edge (equal to
  the limit). For each permission: the actor allowed and one not allowed.
- An example that fails on `sic test` is the specification disagreeing with itself or
  with you: understand which before changing anything.
- `sic verify <project> --mutants` lists rules the gate cannot tell from a slightly
  different one: each needs an example on its edge.

## Warnings are missing examples

- W0110: an operation or query no example calls.
- W0111: a declared error no example expects.
- W0108: an optional field nothing assigns (a forgotten step, or a field to remove).
