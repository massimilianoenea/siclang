# SicLang block syntax — v0.1

This page is the reference of the language: how to write every declaration of a
specification. It is for the AI that writes specifications and for whoever reviews them.
You do not need to read it to follow the rest of the documentation: [SicLang in
brief](index.md) comes first.

Reviewed with the owner on December 6, 2026 (D43–D48). The complete example, which uses every construct, is in
[`examples/shopping-list`](https://github.com/massimilianoenea/siclang/tree/main/examples/shopping-list). The shape of every declaration is
fixed by [`sic.schema.json`](https://github.com/massimilianoenea/siclang/blob/main/docs/sic.schema.json); the validator is
[`tools/validate_spec.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/validate_spec.py).

## Principles

1. **A known format, our own rules.** The structure is constrained YAML 1.2, validated by a
   JSON schema; rules and conditions are
   [CEL](https://cel.dev) expressions. There is no grammar to learn from scratch: anyone who
   knows YAML reads the structure, anyone who has seen an `if` reads the expressions.
   Existing editors, LLMs and validators work from day one.
2. **Nothing implicit that changes behavior.** Every operation declares who can
   run it (`allow`), standard operations must be declared (`crud`), cascading deletion
   must be declared. What is not written does not exist.
3. **Every ambiguity is a compile error.** If the compiler would have to guess,
   it stops and asks (see [Compiler checks](#compiler-checks)).
4. **Every operation is a transaction.** Either it succeeds entirely, or it changes nothing.
5. **The context is explicit.** The current user (`me`) and the current time (`now`) are
   inputs of the operation, not hidden reads: in examples they are fixed with `I am` and
   `it is`.

## Files and blocks

A specification is a set of Markdown files in `spec/`, written and read by agents (D59).
The compiler reads only the blocks fenced with ` ```yaml sic ` (declarations) and
` ```gherkin sic ` (examples and fixtures). Prose outside them is
optional: a line where the YAML cannot carry the intent of a rule, in the language declared
in the manifest (`docs_language`), never a restatement of the YAML.

Inside a block, `---` separates multiple declarations. **The first key of every
declaration gives its kind and its name**: `entity: Item`, `operation: AddItem`.

Every file belongs to a module, declared in its first block. A module sees the
declarations of another only if it lists it in `uses`, and imports are not transitive:
`Ordering` uses `is_member` from `Households`, so it lists `Households` even though
`Lists` already imports it. Fields reached by navigation (`input.list.household`) do not count
as imports.

````markdown
```yaml sic
module: Lists
uses: [Households]
```
````

## Allowed YAML

YAML 1.2, with some restrictions that the validator checks:

| Rule | Why |
| --- | --- |
| No anchors, aliases or explicit tags (`&a`, `*a`, `!tag`) | Every declaration reads on its own, without jumps |
| No duplicate keys | In YAML the last one would silently win |
| Times and instants always quoted: `at: "03:00"`, `now: "2026-12-09T03:00:00Z"` | YAML 1.1 reads `03:00` as the number 180 |
| Never `yes`, `no`, `on`, `off` without quotes | YAML 1.1 reads them as booleans; this is why the reaction to events uses `on_event` |
| Expressions that start with `!` in quotes: `"!(x in y)"` | `!` at the start of a value opens a tag |
| Long expressions, or ones with `? :`, on multiple lines with `>-` | Inside `>-` no character is special |
| Short lists and maps in flow style (`{ type: Quantity, default: 1 }`), long ones in block style | Readability |

`sic check` rejects the forms that would change the meaning (E0001, E0002); the other
rows of the table are style, for whoever reviews and for tools that still read
YAML 1.1. SicLang has no formatter (D46): a project that wants a fixed style uses
a tool of its own.

## Names

| Element | Form | Examples |
| --- | --- | --- |
| Types, entities, operations, queries, events, modules | PascalCase | `ShoppingList`, `AddItem` |
| Fields, states, rules, errors, variables, fixtures | snake_case | `bought_at`, `to_buy` |
| Examples | a sentence in English | `only members can add items` |

## Types

Base types: `Text`, `Integer`, `Decimal`, `Boolean`, `Date`, `Timestamp`, `Duration`,
`Email`.

- An `Integer` goes from -(2^53 - 1) to 2^53 - 1, the numbers that JSON and JavaScript
  keep exact. A computation that goes outside that range and ends up in a field makes
  the operation fail with `invalid_input`, like a value outside `min` or `max`.
- A `Timestamp` goes from year 1 to year 9999 (UTC), and a `Duration` is no longer than
  that interval. `days(n)`, `hours(n)`, `minutes(n)`, or a `+`/`-` on instants and
  durations that go outside it, make the operation fail with `invalid_input` at the line
  of the expression, in the interpreter and in every backend, even inside a read
  ([`runtime.md`](runtime.md)).
- `User` is a predefined entity provided by authentication, with a unique `email`. The
  specification reads it and creates it in examples (`given`), but an operation does not
  create it (E0216). The rows of `User` are written by project code, when the login
  recognizes a new person or when an administrator registers one, with the service's
  `seed` ([`driver.md`](driver.md)).
- What the application knows about a person beyond the email (a role, a name) usually
  lives in an entity of the specification that points to their `User`. If that entity
  declares `me: <field>`, expressions read the caller's record as fields of `me` (see
  [`me` and the caller's record](#me-and-the-callers-record)).
- The deletion of a `User` is handled by authentication, which also removes it from
  `many<User>` sets.

| Form | Meaning |
| --- | --- |
| `T?` | optional: may be missing |
| `list<T>` | ordered list |
| `many<E>` | set of references to entities |
| `page<E>` | a page of records, only as the output of a `query` (see [Paged queries](#paged-queries)) |

A field is written with its type only (`name: ItemName`) or with a type and constraints:

| Constraint | Example |
| --- | --- |
| `length` | `length: 1..80` |
| `min`, `max` | `min: 1` |
| `trim` | `trim: true` |
| `case` | `case: insensitive` (or `sensitive`) |
| `default` | `default: 1` |
| `on_delete` | `on_delete: cascade` (or `restrict`, `clear`), on references |

A named type restricts a base type, groups fields or lists values:

```yaml sic
type: ItemName
base: Text
length: 1..80
trim: true
case: insensitive
---
type: ShelfLocation
fields:
  aisle: { type: Integer, min: 1 }
  shelf: { type: Integer, min: 1 }
---
type: Unit
values: [pieces, kg, liters]
```

## Declarations

| First key | What it declares |
| --- | --- |
| `module` | the module of the file and the modules it uses |
| `type` | a named type |
| `entity` | stored data, with states, transitions, `unique` constraints and invariants |
| `crud` | the standard operations on an entity and who can perform them |
| `rule` | a named condition, reusable in `allow` and elsewhere |
| `operation` | an action that changes data |
| `query` | a read |
| `event` | a fact that happened |
| `reaction` | what to do when an event happens |
| `schedule` | a scheduled task |
| `logic` | free logic, described by guarantees |
| `integration` | an external service, and what happens when it does not respond |
| `fixture` | reusable test data, a Gherkin `@fixture` Scenario |
| `example` | a test case: data, action, expected result, a Gherkin Scenario |

### `entity`

```yaml sic
entity: Item
fields:
  list: { type: ShoppingList, on_delete: cascade }
  name: ItemName
  quantity: { type: Quantity, default: 1 }
  location: ShelfLocation?
  bought_at: Timestamp?
states:
  values: [to_buy, bought]
  initial: to_buy
  transitions:
    buy:
      from: to_buy
      to: bought
      set: { bought_at: now }
    unbuy:
      from: bought
      to: to_buy
      clear: [bought_at]
unique:
  - fields: [list, name]
    where: item.state == "to_buy"
```

- `states` adds the `state` field, which changes only through transitions.
  Applying a transition from an unexpected state gives the error `invalid_transition`.
- `from` accepts a state or a list of states. `set` assigns, `clear` empties an optional
  field: to empty a field you never assign `null`.
- `unique` can have a condition: here it applies only among the items still to buy.
- `invariants` (optional) lists named conditions that are always true for every record.
- `me: <field>` (optional) makes the entity a user's record: see below.
- `unlinkable: true` (optional) says that records are linked neither to whoever creates them nor
  to the order in which they were created: see [Unlinkable records](#unlinkable-records).

#### `me` and the caller's record

```yaml
entity: Person
fields:
  user: { type: User, on_delete: cascade }
  role: Role
unique:
  - fields: [user]
me: user
```

With `me: user`, `me.role` is the role of the caller's `Person`, wherever `me` is read: in
`allow` (`allow: me.role == "admin"`), in rules, in steps and in reads. `me.email` stays the
email of their `User`.

- The field named by `me` is a non-optional `User` with a `unique` constraint of its own. Only
  one entity in the project declares `me` (E0217).
- If the caller has no such record, the operation responds `forbidden`, at the line of the
  expression that read it, and `allowed` answers no. Examples test it like any other
  permission.

#### Unlinkable records

```yaml
entity: Suggestion
fields:
  body: Text
unlinkable: true
```

An `unlinkable` entity promises two things:

- The ids of its records do not reveal the order in which they were created. Every backend
  chooses how (the examples pick them at random); the specification names no id type.
  `sic verify` checks the ids ([`verify.md`](verify.md)).
- The operations that create it do not pass the caller to the incident, which carries neither
  the user nor the records ([`autofix.md`](autofix.md)).

What the specification writes stays its own: a field with the author, or a sequence number,
links the record as much as an id does. The physical order of rows in the database and what the
project's logs and telemetry write are up to the project.

### `crud`

```yaml sic
crud: ShoppingList
actions: [create, read, update, delete]
allow: is_member(record.household)
```

`record` is the record being acted on (for `create`, the one being created).

### `rule`

```yaml sic
rule: is_member
params:
  household: Household
expr: me in household.members
```

### `operation` and `query`

```yaml sic
operation: AddItem
input:
  list: ShoppingList
  name: ItemName
  quantity: { type: Quantity, default: 1 }
output: Item
allow: is_member(input.list.household)
steps:
  - let: existing
    one: Item
    where: >-
      item.list == input.list
      && item.name == input.name
      && item.state == "to_buy"
  - if: existing != null
    then:
      - update: existing
        set:
          quantity: existing.quantity + input.quantity
      - return: existing
    else:
      - create: Item
        as: added
        set:
          list: input.list
          name: input.name
          quantity: input.quantity
      - emit: ItemAdded
        with: { item: added }
      - return: added
```

`allow` is `anyone`, `authenticated` or an expression. If it is false, the error is
`forbidden`. A `query` has the same shape, but its steps cannot write.

The possible steps, recognized by their first key:

| Step | Form | Effect |
| --- | --- | --- |
| `let` | `let: x` + `value: expr` or a read | defines a variable |
| `require` | `require: expr` + `else: error` | stops with the error if the condition is false |
| `if` | `if: expr` + `then: [steps]` + `else: [steps]` | conditional branch |
| `create` | `create: Entity` + `as: x` + `set: {...}` | creates a record |
| `update` | `update: expr` or an `all` read, + `set: {...}` and/or `clear: [...]` | changes a record or a set |
| `apply` | `apply: transition` + `to: expr` or an `all` read | applies a state transition to a record or a set |
| `delete` | `delete: expr` or a read | deletes a record or a set |
| `emit` | `emit: Event` + `with: {...}` | publishes an event |
| `return` | `return: expr` or a read | returns the result |

### Reads

Reads of entities are written as YAML structure, not as an expression:

```yaml
- let: to_buy
  all: Item                 # one, all, count, exists
  where: item.list == input.list && item.state == "to_buy"
  order_by: [item.name]     # { desc: item.name } for descending order
```

Inside `where` and `order_by` the record is bound to a variable named after
the entity in snake_case (`Item` → `item`, `ShoppingList` → `shopping_list`); `as`
chooses another one. This way every name in the expression has only one possible origin.

| Read | Result |
| --- | --- |
| `one` | a record, or `null` if there is none; requires a `unique` that guarantees at most one result |
| `all` | a list if there is `order_by`, otherwise a set |
| `count` | number of records |
| `exists` | true if there is at least one record |

`update`, `apply` and `delete` also work on a set: in place of the record you
write an `all` read. The records are read once, before the first change.
Inside `set` the current record has the name of the read, as in `where`:

```yaml
- update:
    all: Booking
    where: booking.room == input.from_room && booking.state == "requested"
  set:
    room: input.to_room
    title: booking.title + " (spostata)"
- apply: expire
  to:
    all: Booking
    where: booking.state == "requested" && booking.starts_at <= now
```

If even one record cannot make the transition, the operation stops with
`invalid_transition` and changes nothing: this is why the `where` usually selects the
starting state.

Every access to the records of an entity is a read written this way. There is no reverse
navigation inside expressions (`list.items`): "the items of the list" is `all: Item` with
`where: item.list == input.list` (D44). The language puts no cap on reads: a
domain limit is a rule, `require` with `count`, and how many records a service
can handle is up to the project (D45).

### Paged queries

A query that can return many records gives them one page at a time:

```yaml sic
query: MyLists
output: page<ShoppingList>
page: 20                    # optional, 50 if missing
allow: authenticated
steps:
  - return:
      all: ShoppingList
      where: is_member(shopping_list.household)
      order_by: [shopping_list.name]
```

A `page<E>` query has two extra inputs, which are not declared:

| Input | Type | Meaning |
| --- | --- | --- |
| `after` | `E?` | the last record of the previous page; if missing, the first page |
| `limit` | `Integer`, from 1 to `page`, `page` if missing | the maximum number of records |

The result has two fields: `items`, the list of the page's records, and `next`, its
last record if more follow, otherwise `null`. For the next page you send
`after: next`. Over HTTP it is `{"items": [...], "next": id or null}`.

The query ends by returning an `all` read of `E` with `order_by`, and returns nothing else
(E0263). The page is cut from that read, in its order (on equal keys, creation order applies).
The cursor is the record itself, not its position:

- if other records are added or removed in the meantime, the next page neither skips nor repeats
  anything, because it restarts from the keys of `after`;
- `after` may no longer satisfy the `where` (an item just bought): only where it falls in the
  order counts;
- if `after` has been deleted, the query responds `not_found`, as for every reference: start
  again from the first page.

In examples, `after` is the name of a test record:

```yaml
when:
  call: MyLists
  with: { after: groceries, limit: 1 }
then:
  - expect: output.items == [party]
  - expect: output.next == party
```

### `event`, `reaction`, `schedule`

```yaml sic
event: ItemAdded
fields:
  item: Item
---
reaction: LocateNewItem
on_event: ItemAdded
steps:
  - update: event.item
    set:
      location: ProductLocator.locate(event.item.name)
---
schedule: ArchiveBought
every: day                  # minute, 15 minutes, hour, 6 hours, day, week
at: "03:00"                 # only for days and weeks, in the manifest's time zone
steps:
  - delete:
      all: Item
      where: >-
        item.state == "bought"
        && has(item.bought_at)
        && item.bought_at < now - days(7)
```

`every` is every N minutes (N divides 60), every N hours (N divides 24), every day or every
week (on Monday); `at` is the time for days and weeks, in the time zone the manifest gives
(`timezone: Europe/Rome`, UTC without it). These are the intervals that a cron expression states
exactly: the specification says *when*, and the project chooses the scheduler
([`native.md`](native.md#the-serve-and-session-hooks)).

### `logic`

Free logic is not written in the specification: it is described with guarantees. The AI
writes its code in the project's backend, and `sic verify` checks it through the driver's
`logic` request, on cases made from the IR, against the guarantees
([`verify.md`](verify.md)). `requires` lists the conditions the input must meet;
`guarantees` those the output always meets.

```yaml sic
logic: OrderForShopping
input:
  items: list<Item>
output: list<Item>
requires:
  distinct_names: all_distinct(input.items.map(i, i.name))
guarantees:
  same_items: same_elements(output, input.items)
  unknown_last: >-
    consecutive(output).all(p, has(p.a.location) || !has(p.b.location))
  tie_break: >-
    consecutive(output).all(p,
      p.a.location != p.b.location || p.a.name <= p.b.name)
```

The complete example, with the serpentine route, is in
[`ordering.md`](https://github.com/massimilianoenea/siclang/blob/main/examples/shopping-list/spec/ordering.md).

### `integration`

```yaml sic
integration: ProductLocator
actions:
  locate:
    input:
      name: ItemName
    output: ShelfLocation?
on_failure: absent          # or { return: expr } or { error: name }
```

Actions are called like functions, with the arguments in the order of `input`:
`ProductLocator.locate(event.item.name)`. Project code connects the real service,
in `native/` ([`native.md`](native.md)): how long to wait for it before
considering it failed is also its choice.

### Examples and fixtures

Examples and fixtures are written in ` ```gherkin sic ` blocks, in Gherkin ([D61](decisions.md)):
one `Feature` per block, a `Scenario` for each example, a `Scenario` tagged `@fixture` for
each fixture, the records a fixture gives to the examples that name it. The steps are a
fixed set, and the compiler says which one a line should have been (E0008); an example or
a fixture in a `yaml sic` block is E0007.

```gherkin sic
Feature: Lists

  @fixture
  Scenario: home_list
    Given this User exists:
      | as   | email            |
      | anna | anna@example.com |
    And this Household exists:
      | as   | name | members |
      | home | Home | [anna]  |
    And this ShoppingList exists:
      | as        | name      | household |
      | groceries | Groceries | home      |

  Scenario: adding an item already on the list increases its quantity
    Given the fixture home_list
    And this Item exists:
      | as   | list      | name | quantity |
      | milk | groceries | milk | 1        |
    And I am anna
    When I call AddItem with { list: groceries, name: Milk, quantity: 2 }
    Then milk.quantity == 3
    And there is 1 Item where item.list == groceries

  Scenario: adding an item already on the list with quantity 5 makes it 6
    Given the scenario "adding an item already on the list increases its quantity"
    When it is called with { quantity: 5 }
    Then milk.quantity == 6
```

| Step | What it says |
| --- | --- |
| `Given the fixture <name>` | the fixture's records |
| `Given these <Type> exist:` / `this <Type> exists:` | records, one per row of the table that follows; the column `as` names each one, the others are fields (YAML flow values), an empty cell leaves the field unset |
| `Given I am <name>` | the caller, `me` |
| `Given it is <instant>` | the time, `now` |
| `Given the scenario "<example>"` | starts as a copy of another example |
| `When I call <Name> [with { ... }]` | calls an operation, a query or a logic, with its inputs |
| `When the schedule <Name> runs` | runs a scheduled task |
| `When it is called with { ... }` | in a copy, changes only the inputs it names |
| `Then it fails with <error>` | the expected error |
| `Then there are <n> <Type> [as x] [where <expr>]` | how many records hold; `there is 1` |
| `Then a <Type> exists ...` / `no <Type> exists ...` | one record holds, or none does |
| `Then <expression>` | any other line: a CEL expression that must be true |

- A fixture has only `Given` steps that make records, and a snake_case name.
- `And` and `But` continue the step before. No `Background`, `Rule` or `Scenario
  Outline`: each example says all it needs.
- A copy (`the scenario "..."`) adds its own records after the other's; its `I am`, `it
  is`, `When` and `Then`, when it has them, replace the other's. It still runs on its own
  and fails with its own name and line.

## Values: data or expressions

This is the rule that avoids having to put quotes inside quotes.

- **In the tables of `Given` and in the inputs of `When` values are data**, interpreted according to the type of the
  field: `name: Milk` is the text "Milk", `members: [anna]` is the set containing the
  record created as `anna`, `location: { aisle: 1, shelf: 5 }` is a `ShelfLocation`,
  `by: 90 minutes` is a `Duration` (as in `every`: `minute`, `hour`, `day`, `week`,
  singular or plural, with or without the number).
- **Everywhere else values are CEL expressions**: `quantity: existing.quantity + 1`,
  `where: item.name == "bread"`. A literal text inside an expression goes in
  double quotes, as in every language.
- In expression position, a YAML list is a CEL list whose elements are
  expressions: `members: [me]` is equivalent to `members: "[me]"`. In the same way a YAML
  map is a value of a type with fields whose values are expressions:
  `location: { aisle: 1, shelf: input.shelf }` (see [Values with fields](#values-with-fields)).
- An enum value can be written on its own where the field is that enum:
  `set: { change: confirmed }` instead of `change: '"confirmed"'`. If the same word is
  also a variable, the compiler does not choose and gives E0109: then you write the value
  in quotes.

## Expressions

Expressions are [CEL](https://github.com/google/cel-spec): operators `== != < <= >
>=`, `&& || !`, `+ - * / %`, `in`, `? :`, lists `[a, b]`, macros `all`, `exists`,
`exists_one`, `map`, `filter`, `has()`. CEL has no loops or side effects and
always terminates: an expression can be evaluated in the backend, in the database, in the frontend
and in tests with the same meaning.

Available variables:

| Name | Where | What |
| --- | --- | --- |
| `me` | everywhere | the current user; with `me:` on an entity, also the fields of their record |
| `now` | everywhere | the current instant, the same for the whole operation |
| `input` | operation, query, logic | the parameters |
| `output` | logic, example | the result |
| `record` | crud | the record being acted on |
| `event` | reaction | the event received |
| name of the entity in snake_case, or `as` | reads | the current record |

Of CEL's methods, SicLang uses `size()` (`list.size()`, `text.size()`, the same as
`size(x)`), the three text methods and the macros above. Any other method, such as `matches`, is
E0105: the check rejects it before the interpreter or a backend finds it at runtime.

| Method | True when |
| --- | --- |
| `t.startsWith(s)` | the text `t` begins with `s` |
| `t.endsWith(s)` | the text `t` ends with `s` |
| `t.contains(s)` | `s` appears inside `t` |

On a text with `case: insensitive` they ignore case, like `==`. "Only
company emails get in" is written `input.user.email.endsWith("@company.com")`, and an
example tests it. Regular expressions stay out: every language and database reads
them differently (D37).

An element of a list is read by index, counted from zero: `latest[0].body` after
an `all` read. The index is an `Integer`.

Dates (`Date`) and instants (`Timestamp`) are different types: comparing them is E0210, like
comparing a number with a text. In a comparison, a text written as a date
(`"2026-12-05"`) counts as a `Date` and one written as an instant
(`"2026-12-05T09:00:00Z"`) as a `Timestamp`. An instant is written in UTC, to the minute,
the second or the millisecond (`2026-12-05T09:00:00.001Z`, at most three digits), like the
runtime's precision. `date(t)` gives the day of the instant `t` in the
manifest's time zone (`timezone`, UTC without it): `require: input.day >= date(now)` forbids
past days, and an example with `now: 2026-12-04T23:30:00Z` in Rome is already December 5.
`date("2026-12-05")` writes a date (D38). In test data a date can be written with
or without quotes: `day: 2026-12-05` is the text `"2026-12-05"`. A `Date` input that is not
a real day written `YYYY-MM-DD` is `invalid_input`.

Functions added by SicLang:

| Function | Meaning |
| --- | --- |
| `same_elements(a, b)` | the same items, with the same repetitions, in any order |
| `all_distinct(list)` | no repeated item |
| `consecutive(list)` | the pairs of adjacent elements, with fields `a` and `b` |
| `days(n)`, `hours(n)`, `minutes(n)` | durations |
| `date(t)`, `date("YYYY-MM-DD")` | the day of an instant in the project's time zone; a written date |

Rules (`rule`), logics and integration actions are called like functions.

### Values with fields

A value of a type with fields (`ShelfLocation`) is written as a map: in YAML
`{ aisle: 1, shelf: input.shelf }`, or in CEL `{"aisle": 1, "shelf": input.shelf}`, with the
field names in quotes (in CEL `{aisle: 1}` would read the variable `aisle`). A
map takes the type the context expects: a field in `set`, a field of an event in
`with`, the returned value, the argument of a rule, the other side of `==` or `!=`
(`item.location == {"aisle": 1, "shelf": 4}`). The check requires every field without `?`
(E0208), no field the type does not have (E0103) and every value of its type (E0210); a
map where a type with fields is not expected is E0210. The constraints of the fields (`min: 1`) are
checked when the value is built: outside the constraints it is `invalid_input` at the line
of the expression (D48).

### Optional values

- An optional field is read only after checking that it is present with
  `has(item.location)`. Comparing it as a whole with `==` or `!=`, instead, is always allowed:
  two missing values are equal.
- `one` returns `null` if it finds nothing: you check it with `existing != null`.
- To empty a field you use `clear`, never an assignment to `null`.

### How types relate

A value goes where a type is expected (a field in `set` or `create`, an input, the
argument of a rule or a `logic`, a field of an event, the returned value, a side of `==`)
when the compiler can tell it is of that type, or when the value can be of that type
and is then checked (D50). The check fails with `invalid_input` at the line of the step,
or with `invalid_output` for a value returned or emitted (D51). Where a type is expected,
a value of:

| Value | Where it goes | Where it is E0210 (E0221 for `T?`) |
| --- | --- | --- |
| a named type (`ItemName` over `Text`) | its base type and every type over the same base, both ways; the constraints are checked on the value (`invalid_input`) | a type over another base |
| `Integer` | `Decimal`, and a `Decimal` goes where an `Integer` goes if it has no fraction | `Text`, `Boolean` |
| `Date` | `Date` | `Timestamp` (and back) |
| `T` | `T?` | |
| `T?` | `T` after `has()` or `!= null` | `T` without a guard (E0221) |
| `null` | `T?` (in `set` it empties the field: write it with `clear`) | `T` |
| an entity, a type with fields, an enumeration | the same name | another name, even with the same fields or values |
| a map | the type with fields its place expects (D48) | anything else |
| `Text` | an enumeration, checked on the value; a text literal that is not a value is E0241 | |
| an enumeration | the same enumeration, and `Text` as its value's text | another enumeration |
| `list<A>` | `list<B>` and `many<B>` when `A` goes where `B` goes (a `many` drops repetitions) | `list<B>` when `A` does not go where `B` goes |

Inside an expression:

- `==`, `!=`, the orders and `in` compare values of one type: an `Integer` with a `Decimal`,
  an enumeration with a `Text`, a `Date` or a `Timestamp` with a text written as one.
  Two different entities, two different enumerations, a number with a text are E0210.
- `+ - * / %` work on numbers (an `Integer` with a `Decimal` gives a `Decimal`, an
  `Integer` divided by an `Integer` stays an `Integer`); `+` also joins two texts and two
  lists of the same elements; `Timestamp ± Duration`, `Timestamp - Timestamp` and
  `Duration ± Duration` as above. `Text + Integer`, `Date + Duration` are E0210.
- `!`, `&&`, `||`, the condition of `? :` and the expression of `all`, `exists`,
  `exists_one` and `filter` are `Boolean`. The two branches of `? :` are of one type (a
  `null` branch makes it optional), and so are the elements of a list.
- `case: insensitive` belongs to the type, not to the value: an `ItemName` written into
  a `Text` field is compared with its case, and a `Text` passed to a parameter of type
  `ItemName` is compared without it. The argument of a rule is not checked against the
  constraints of its parameter.

The value an operation returns and the fields of an event it emits are checked against
their type like an input: a `Decimal` with a fraction returned as an `Integer`, a text
that is not a value of the enumeration, a text outside the constraints of its named type
end the operation with `invalid_output` at the line of the `return` or of the event's
field, and nothing is written (D51).

`tests/check_variance.py` keeps these rules. It runs every relation through the compiler.
For the accepted relations whose meaning depends on the value, it also runs them through
the interpreter and through the driver's JSON lines, as seeds, inputs and answers. A
change that refuses an accepted relation, accepts a refused one or changes what a value
means in the driver's JSON fails the checks. A project's backend meets these rules
through its own examples and `sic verify`.

## Compiler checks

`tools/sic.py check` performs all the checks below. First it checks the shape
(YAML, schema, CEL parsing, Gherkin, from E0001 to E0008), then the meaning: it resolves every name across modules and infers
the type of every expression. Finally it tests the `logic` declarations on the reference interpreter
(E0412, E0413). `tests/check_mutations.py` breaks the example one error at a time and
verifies that each one is reported with its code.

| Code | When it fires |
| --- | --- |
| E0001 | Invalid YAML; or a key without a value inside `{ ... }`, usually a comma in an unquoted value (`{ name: Rossi, Mario }`) |
| E0002 | YAML aliases, anchors or explicit tags |
| E0003 | A block that is not a map, or whose first key is not a declaration kind |
| E0004 | The declaration does not match the schema (missing keys, extra keys, keys of the wrong type): an operation or a query without `allow`, for example. A mapping that may take several forms (a step of `given`) and names none of them gets the forms it may take |
| E0005 | A CEL expression that cannot be parsed |
| E0006 | A file that does not start with its single `module` |
| E0007 | An example or a fixture in a `yaml sic` block: they are written in a `gherkin sic` block |
| E0008 | A `gherkin sic` block that does not parse, or a step that is none of the steps (the error lists them) |
| E0009 | A `sic` block never closed, or a block that opens inside another: close it with a line ```` ``` ```` |
| E0101 | Unknown name: type, entity, rule, logic, event, fixture, action, module in `uses` |
| E0102 | Name declared in a module that does not appear in `uses` (imports are not transitive) |
| E0103 | Unknown field; `me.<field>` without an entity that declares `me` |
| E0104 | Unknown variable or test record; example without `I am` where one is needed |
| E0105 | Unknown function or method |
| E0106 | Wrong number of arguments |
| E0107 | Name already used in the same context, or declaration already declared |
| E0109 | A word that is both a name and a value of the field's enum |
| E0112 | An example copying (`the scenario "..."`) a name that is no example, or copies that go round in a loop; `it is called with` outside a copy, or on a copy of an example that makes no call |
| E0207 | A reference points to a deletable entity without `on_delete` |
| E0208 | Required field not assigned in a creation, an event, a call or a value with fields |
| E0209 | `clear` on a non-optional field |
| E0210 | Wrong type; a comparison between different types (a `Date` with a `Timestamp`); a text method on a non-text; `date()` on anything other than an instant or a date written `YYYY-MM-DD`; a map where the context does not expect a type with fields; an operator, a condition, a branch of `? :` or an element of a list of the wrong type (see [How types relate](#how-types-relate)) |
| E0215 | `one` used where no `unique` constraint guarantees a single result |
| E0216 | `create: User` in an operation: users come from the project's login (in examples they are created) |
| E0217 | `me:` on a field that is not a required `User`, without its `unique`, or in more than one entity |
| E0221 | Value that may be missing used without `has()` or `!= null` |
| E0231 | Text in a `unique` constraint without `case` |
| E0241 | Unknown state, value or transition |
| E0242 | `state` assigned outside a transition |
| E0251 | An example expects an error that the operation cannot give |
| E0261 | A query that changes data |
| E0262 | `page<E>` on something that is not an entity, or `page` without the `page<E>` output |
| E0263 | A `page<E>` query that does not end by returning an `all` read of `E` with `order_by`, or that returns something else before |
| E0271 | A scheduled task with an interval that cron does not state exactly (every 7 minutes, 5 hours, 2 days), `at` on minutes or hours, or a time that does not exist (`25:00`) |
| E0270 | `project.yaml` is missing, is not YAML or does not match its schema (`docs/project.schema.json`): an unknown key, a `language` that is not `0.1`, a backend command that cannot be split into words |
| E0272 | `timezone` in the manifest is not a time zone of the IANA database |
| E0412 | The guarantees of a `logic` admit more than one correct result |
| E0413 | The guarantees of a `logic` admit no result, for a valid input |
| W0108 | Optional field never assigned by any operation, reaction or transition |
| W0110 | An operation or a query that no example calls |
| W0111 | An error declared with `require ... else` that no example of that operation expects |
| W0414 | A `logic` that the interpreter cannot test (`same_elements(output, ...)` is missing) |

How E0215 works: the `where` of a `one` must contain an equality on every field
of a `unique` constraint and, if the constraint has a condition, the same condition.

How E0221 works: the check follows the conditions. After `require: x != null`, inside
`if: x != null`, to the right of `has(x.f) &&` or of `!has(x.f) ||` the value is present.

How E0412 and E0413 work: for every `logic` the compiler generates 300 small inputs
(with a fixed seed, so the result is always the same) and discards those that do not
meet `requires`. For each one it tries all the permutations of the list named by
`same_elements(output, ...)` and counts those that satisfy all the guarantees. If there are
more than one, it asks for a tie-break (E0412); if there are none, the guarantees contradict each other
(E0413). The message shows the counterexample with the fields the guarantees read:

```text
spec/ordering.md:45: error: E0412 the guarantees of OrderForShopping admit 2 results
for items = [f (location: none), b (location: none)]: [f, b] or [b, f].
Add a guarantee that picks one (a tie-break)
```

## Runtime errors

Besides the errors declared with `require ... else`, every operation can end with an
error that comes from the data model. The complete set for every operation is in the IR
(`errors`), so every backend exposes the same codes, each with its line
([`runtime.md`](runtime.md#errors-and-their-line)).

| Error | When |
| --- | --- |
| `forbidden` | `allow` is false, or a user is needed and there is none |
| `invalid_input` | an input does not match its type or its constraints, a value written into a field does not fit it, a record breaks an invariant at the end of the operation, or a `logic` receives an input outside `requires` |
| `invalid_output` | the value returned, or a field of an event emitted, does not match its type or its constraints |
| `not_found` | an input points to a record that does not exist |
| `invalid_transition` | `apply` from a state the transition does not expect |
| `conflict` | at the end of the operation two records violate a `unique` constraint |
| `restricted` | a record is deleted that another one points to with `on_delete: restrict` |

An error cancels the whole operation. Reactions start afterward, each on its own:
if a reaction fails, the operation stays valid.

The specification gives every error a code and the line of the rule, not a text. The words
a person reads are written by the project's user interface, in its languages; the screens
gate checks that the error is shown ([`screens.md`](screens.md)), not how it is
worded (D43).

## Language versions

`language` in the manifest says which version the specification is written in, and a `sic` reads only
its own: another version is E0270. When a version changes a form in an
incompatible way, the old form will give an error of its own that shows the new one; the AI rewrites
the specification starting from the errors, and `language` in the manifest changes only when the
check, the examples and the gates pass (D47, [#30](https://github.com/massimilianoenea/siclang/issues/30)). From 1.0 on, a minor version
only adds.
