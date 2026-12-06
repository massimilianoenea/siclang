# Intermediate representation and reference interpreter — v0.1 (draft)

This page describes the IR and the reference interpreter. It is for whoever writes a backend or
a tool that reads the IR.

The IR is what `sic` and the project's backend read instead of the Markdown: a single JSON
document, produced by the compiler after the specification has passed all checks. The
reference interpreter runs the IR in memory. It is the semantics of the language written as
code, and the oracle of the tests: every backend must behave like it on every example
([`runtime.md`](runtime.md)).

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py ir examples/shopping-list
```

The file ends up in `<project>/.sic/ir.json` and is not committed. `sic` writes it again on
every run and passes its path to the backend as `SIC_IR`. In production the deploy runs `sic ir`
before starting the backend ([`driver.md`](driver.md#in-production)).

## What changes compared to the specification

| | Specification | IR |
| --- | --- | --- |
| Types | `ShelfLocation?`, `many<User>` | `{"kind": "struct", "name": "ShelfLocation", "optional": true}` |
| Expressions | CEL text | text, syntax tree and the type of every node |
| `crud` | one line | four operations with their steps |
| Fixtures | referenced by name | copied into every example |
| Steps | recognized by their first key | an object with `op` and fixed fields |
| Origin | position in the file | `at` on declarations, steps and checks: `spec/lists.md:128` |
| Errors | scattered across the steps | `errors`: the complete list for every operation |

## Shape

```json
{
  "ir": "sic-ir/0.1",
  "project": { "name": "shopping-list", "language": 0.1, "docs_language": "en", "timezone": "Europe/Rome" },
  "modules":      { "Lists": { "uses": ["Households"], "at": "..." } },
  "types":        { "ItemName": { "kind": "alias", "base": {...}, "constraints": {...} } },
  "entities":     { "User": { "builtin": true, ... }, "Item": { "fields", "states", "unique", "row", "me"?, "unlinkable"? } },
  "events":       { "ItemAdded": { "fields": {...} } },
  "rules":        { "is_member": { "params": {...}, "expr": E } },
  "operations":   { "AddItem": { "kind", "input", "output", "allow", "permission", "steps", "errors", "unlinkable"? } },
  "reactions":    { "LocateNewItem": { "on_event", "steps" } },
  "schedules":    { "ArchiveBought": { "every": { "n": 1, "unit": "day" }, "time": "03:00", "cron": "0 3 * * *", "steps" } },
  "logic":        { "OrderForShopping": { "input", "output", "requires": {...}, "guarantees": {...} } },
  "integrations": { "ProductLocator": { "actions", "on_failure" } },
  "examples":     [ { "name", "given", "actor", "now", "when", "then" } ]
}
```

- Every declaration has `module` and `at`.
- A field is `{"type": T, "at"}` plus, when present, `constraints` (`length` as `{"min", "max"}`,
  `min`, `max`, `trim`, `case`), `default` and `on_delete`. The inputs of operations, queries
  and `logic` have the same shape.
- A type reference (`T`) has a `kind` among `scalar`, `alias`, `struct`, `enum`, `entity`,
  `list`, plus `name`, `of` for lists, `many` and `optional`.
- An entity has `me` (the name of the field) and `unlinkable` when the specification writes
  them. An operation has `unlinkable: true` when it creates records of an `unlinkable` entity
  (D40).

**`at`** is on every rule that can reject a request, so that the error names it
([`runtime.md`](runtime.md#errors-and-their-line)): fields and inputs, `allow`, every key of
`unique`, every `invariant` and every `requires` of a `logic`, every transition, every step. The
interpreter puts it in the error (`SpecError.at`), and the backend does the same, reading it
from here. Every guarantee of a `logic` also has its own line: a backend that checks them on
every result gives a broken guarantee as an `internal` error with that line
([`autofix.md`](autofix.md)).

**`reads`.** Every `unique` and every `invariant` has `reads`: the entities its expression reads
(its own included), sorted. At the end of a transaction, only those that read an entity the
transaction wrote are checked: the others still hold. When the expression reads something that
cannot be determined (a `logic`, for example), `reads` lists all entities.

### Expressions

Every expression (`E`) is `{"src", "type", "ast"}`. The nodes of the tree are:

| `k` | Fields | Example |
| --- | --- | --- |
| `lit` | `value` | `"to_buy"`, `7`, `null` |
| `var` | `name` | `input`, `now`, `item` |
| `field` | `of`, `name` | `item.list` |
| `binary` | `op`, `left`, `right` | `&&`, `==`, `in`, `+` |
| `not`, `neg` | `of` | `!has(...)` |
| `cond` | `if`, `then`, `else` | `a ? b : c` |
| `list` | `items` | `[me]` |
| `index` | `of`, `key` | `latest[0]` |
| `struct` | `fields`, `at` | `{"aisle": 1, "shelf": input.shelf}`: a value of the type with fields given by its `type` |
| `call` | `fn`, `args` | SicLang functions: `has`, `days`, `consecutive`, ... |
| `rule` | `name`, `args` | `is_member(input.list.household)` |
| `logic` | `name`, `args` | `OrderForShopping(to_buy)` |
| `integration` | `integration`, `action`, `args` | `ProductLocator.locate(...)` |
| `macro` | `name`, `of`, `var`, `body` | `.all(p, ...)`, `.map(i, i.name)` |
| `method` | `name`, `of`, `args` | `.size()`, `.startsWith(s)`, `.endsWith(s)`, `.contains(s)` |
| `me` | `name`, `entity`, `read`, `at` | `me.role`: the field of the caller's record |

- **Nodes with an `at`.** Besides `me` and `struct`, the nodes that can fail at runtime carry
  their own `at`, the line of the expression they are in: a `call` to `days`, `hours` or
  `minutes`, and a `binary` `+` or `-` whose type is `Timestamp` or `Duration` (`invalid_input`
  out of range).
- **`date`.** `date(t)` is a `call` with `fn: "date"`. `date("2026-12-05")` becomes the `lit` of
  the date.
- **`me`.** A `me` node carries the read of the caller's record (`one: Person where person.user
  == me`), which the backend runs like the others. If it finds nothing, the error is
  `forbidden` at the expression's `at` line (D39).
- **`struct`.** A `struct` node has as its `type` the type with fields that the context expects
  (D48). The optional fields it does not write are missing. The backend builds it and checks it
  as a value of that type: a value outside the constraints is `invalid_input` at the `at` line.
- **Types.** Every node has its own `type`. For records (`input`, `event`) the type is just
  `{"kind": "record"}`: the fields are in the declaration, and every field read has its own type.
  The type of an expression is the base one (`ItemName` becomes `Text`). The constraints of an
  alias apply when a value enters a field or an input declared with that alias, and, where
  `check` says so, when it is returned or emitted (`invalid_output`).

### Steps

| `op` | Fields |
| --- | --- |
| `let` | `name` + `value: E` or `read` |
| `require` | `cond`, `error` |
| `if` | `cond`, `then`, `else` |
| `create` | `entity`, `bind`, `set: {field: E}` |
| `update` | `target` or `read`, `set`, `clear`, and `only_present` in `crud` operations |
| `apply` | `transition`, `entity`, `target` or `read` |
| `delete` | `target` or `read` |
| `emit` | `event`, `with`, `check`: the fields whose value the event's type must check (D51) |
| `return` | `value` or `read`; `check`: true when the output's type must check the value (D51) |

A read (`read`) is `{"mode", "entity", "row", "where", "order_by": [{"expr", "desc"}]}`, with
`mode` among `one`, `all`, `count`, `exists` and, in the checks of examples, `none`. In `update`
and `apply` a read means every record it finds; inside `set` the current record is the variable
`row`.

In example data (`given`, `when.with`) a `Duration` is a number of milliseconds, as in the HTTP
API: `90 minutes` becomes `5400000`. An enum value written on its own in the specification
(`change: confirmed`) is a literal in the tree.

### `crud` becomes four operations

`crud: ShoppingList` with `allow: is_member(record.household)` produces `CreateShoppingList`,
`GetShoppingList`, `UpdateShoppingList` and `DeleteShoppingList`. They have
`origin: {"crud", "action"}` and ordinary steps. `allow` becomes `authenticated` plus a `require`
on the record:

- `Create` checks the record just created;
- `Update` checks before and after the change, so a list cannot be moved into a household one is
  not part of;
- in the inputs of `Update` all fields are optional, and only what arrives is changed.

**`permission`.** Every operation has `permission`, which is what the driver's `allowed` request
evaluates ([`driver.md`](driver.md)). For hand-written operations it is their `allow`. For `crud`
operations it is the rule on the record rewritten on the input: `is_member(input.record.household)`
for `Get`, `Update` and `Delete`, `is_member(input.household)` for `Create`. If the rule of
`Create` uses the whole record and not only its fields, `permission` stays `authenticated`.

**`error_fields`.** Every operation has `error_fields`: for every error declared with
`require ... else`, the inputs that the condition reads, directly or through the `let`s it uses,
in the order of the input. In `InviteMember`, `unknown_user` is about `email`, because the
condition reads `user`, looked up by `input.email`. An error whose condition reads no input (only
`me`, `now` or the data) has none.

**Pages.** A `page<E>` query has `output: {"kind": "page", "of": E}`, `page` (the maximum size
of the page) and, at the end of its `input`, `after` (optional `E`) and `limit` (`Integer` from 1
to `page`, defaulting to `page`). The read of its final `return` has `"page": true`: the backend
cuts the page there, after `input.after` in the order of the read and at most `input.limit`
records, and returns `{items, next}`.

### An excerpt

`MarkBought` in the IR, with the syntax trees omitted:

```json
{
  "kind": "operation",
  "module": "Lists",
  "at": "spec/lists.md:123",
  "input": { "item": { "type": { "kind": "entity", "name": "Item" } } },
  "output": null,
  "allow": { "kind": "expr", "expr": { "src": "is_member(input.item.list.household)", "type": { "kind": "scalar", "name": "Boolean" }, "ast": "…" } },
  "steps": [
    { "op": "apply", "at": "spec/lists.md:128", "transition": "buy", "entity": "Item",
      "target": { "src": "input.item", "type": { "kind": "entity", "name": "Item" }, "ast": "…" } }
  ],
  "errors": ["conflict", "forbidden", "invalid_input", "invalid_transition", "not_found"]
}
```

## The reference interpreter

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py test examples/shopping-list
```

It is slow and simple on purpose. These are the choices every backend must respect (all of them,
precisely, in [`runtime.md`](runtime.md)):

- **Records.** Every entity is an in-memory table. A reference to a record is the pair of entity
  and id; two references are equal if they point to the same record. Reading a field reads the
  current value, so `milk.quantity` in a `then` sees the change.
- **Incoming values.** When a value enters a field or an input, the type and the constraints
  apply: `trim`, `length`, `min`, `max`. With `case: insensitive` the text stays as written but
  is compared and sorted ignoring case: `Milk == milk`. `many<...>` removes duplicates.
- **Transactions.** An operation works on a copy of the data. At the end it checks the `unique`
  constraints and the `invariants` that read an entity written by the operation (`reads`); a
  query checks none. If there is an error, the copy is thrown away and the emitted events are
  canceled.
- **Reactions.** They start after the operation, in order of emission, each in its own
  transaction. A failed reaction does not change the outcome of the operation.
- **Ordering.** An `order_by` key puts missing values last, ascending or `desc`: `desc` reverses
  only the order of the present values (D53). On equal keys, creation order applies. An `all`
  read without `order_by` promises no order: the interpreter uses creation order.
- **Deletion.** It follows `on_delete`: `cascade` deletes whatever points to the record, `clear`
  empties the reference, `restrict` gives `restricted`. The record also disappears from
  `many<...>` lists.
- **Time.** `now` is fixed for the whole operation. In examples without `now` it is
  `2026-01-01T00:00:00Z`.
- **Integrations.** The interpreter has none: every call fails and `on_failure` decides. With
  `absent` the result is missing.
- **Free logic.** A `logic` has no implementation: the interpreter finds the result by searching
  for it. It tries the permutations of the list named by `same_elements(output, ...)` and keeps
  those that satisfy all the guarantees. Exactly one must remain. The same search, on generated
  inputs, gives E0412 and E0413 in `check`. The limit is 8 items per list.
- **The driver.** [`tools/sic_reference.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_reference.py)
  puts the interpreter behind the `sic-driver@0.1` contract ([`driver.md`](driver.md)). It is the
  reference `sic verify` ([`verify.md`](verify.md)) compares the backend with. The records an
  operation returns are read inside its transaction, before the reactions.

## Known limits

- `logic` declarations that do not return a permutation of the input cannot be tested yet
  (W0414).
- `on_failure: { return: expr }` is not executed yet.
