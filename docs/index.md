# SicLang

*Spec Is Code*: what the specification says is what runs, *sic*, exactly as written.

SicLang is a specification language. It says **what** an application does (entities,
operations, rules, permissions, errors, examples) and **proves** that what was built does
it. It leaves **how** entirely open: no library, server, database, login or architecture
is imposed. The AI writes the specification and a developer reviews it; `sic`, the
toolchain, checks it and verifies that the backend does exactly what the specification
says. The specification depends on no programming language: the AI writes the backend in
the language the project chooses (the examples have one in TypeScript and one in
Python), and `sic` verifies it the same way, through a driver that runs every example
and thousands of random requests against the reference interpreter.

SicLang is not a framework or a library, and it generates no code. It contains four
things: the language, the checks, the language's semantics as the reference interpreter
defines them, and the contracts that make verification possible. Everything else (the
backend, transport, login, user interface, integrations) is project code, written by the
AI with the libraries chosen for that project, and the gates check it.

## What a specification looks like

A specification is Markdown: free prose, in any language, and `yaml sic` blocks in
constrained YAML, with rules and conditions in [CEL](https://cel.dev).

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
    where: item.list == input.list && item.name == input.name && item.state == "to_buy"
  - if: existing != null
    then:
      - update: existing
        set: { quantity: existing.quantity + input.quantity }
      - return: existing
    else:
      - create: Item
        as: added
        set: { list: input.list, name: input.name, quantity: input.quantity }
      - return: added
---
example: adding an item already on the list increases its quantity
given:
  - fixture: home_list
  - create: Item
    as: milk
    set: { list: groceries, name: milk, quantity: 1 }
actor: anna
when:
  call: AddItem
  with: { list: groceries, name: Milk, quantity: 2 }
then:
  - expect: milk.quantity == 3
```

Every ambiguity is a compile error, every operation is a transaction, and every runtime
error leads to the line of the rule that raised it.

## Try it

You need [uv](https://docs.astral.sh/uv/); the shopping list's backend needs Node 24 or
newer and npm, the meeting rooms' only Python 3. `sic` is not on PyPI yet: use it from a
checkout of [the repository](https://github.com/massimilianoenea/siclang). It runs on
macOS and Linux.

```bash
git clone https://github.com/massimilianoenea/siclang && cd siclang
alias sic='uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py'
sic check examples/shopping-list
sic test examples/shopping-list
sic verify examples/shopping-list
```

`check` checks the specification; `test` runs its examples on the reference interpreter;
`verify` builds the project's backend (`examples/shopping-list/native/typescript`) and
puts it, through each of its drivers, through the same tests: the examples, the cases of
its free logic, and sessions of random requests compared with the interpreter.

## The documentation

| Page | What is there |
| --- | --- |
| [Syntax](syntax.md) | The language reference, v0.1 |
| [IR](ir.md) | The intermediate representation and the reference interpreter |
| [Runtime](runtime.md) | The language's semantics, precisely, for whoever writes a backend |
| [Driver](driver.md) | The `sic-driver@0.1` contract through which `sic` tests the backend |
| [Verify](verify.md) | How `sic verify` proves that the backend does what the specification says |
| [Project code](native.md) | The backend and everything else the project writes in `native/` |
| [Screens](screens.md) | The user interface, its contract and the screens gate |
| [Auto-fix](autofix.md) | From an incident in production to a tested fix |
| [Distribution](distribution.md) | Installing `sic` |
| [Plan](plan.md) | Vision, rule, completed phases and open milestones |
| [Decisions](decisions.md) | The decision log (D1, D2, …) |

Work is tracked on the [roadmap board](https://github.com/users/massimilianoenea/projects/3).
`sic` and the rest of the repository are under
[Apache-2.0](https://github.com/massimilianoenea/siclang/blob/main/LICENSE); what a
project writes, its backend included, belongs to the project.
