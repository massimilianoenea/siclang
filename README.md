# SicLang

**English** · [Italiano](https://github.com/massimilianoenea/siclang/blob/main/README.it.md) · [Documentation](https://massimilianoenea.github.io/siclang/)

*Spec Is Code*: what the specification says is what runs, *sic*, exactly as written.

SicLang is a specification language for applications written by an AI. A specification
says **what** an application does (entities, operations, rules, permissions, errors,
examples). `sic`, the toolchain, **proves** that what was built does it: the backend,
through a driver that runs every example and thousands of random requests against the
reference interpreter, and the web screens, through a real browser. SicLang leaves
**how** entirely open: no library, server, database, login or architecture is imposed.

SicLang is not a framework or a library, and it generates no code. It contains four
things: the language, the checks, the language's semantics as the reference interpreter
defines them, and the contracts that make verification possible. Everything else (the
backend, transport, login, user interface, integrations) is project code, written by the
AI with the libraries chosen for that project, and the gates check it.

**One source, three views.** In a SicLang project the specification, the documentation and
the tests are the same thing, and the code is proven against it at every change. The
documentation cannot fall behind the code: if the code stops doing what the documentation
says, verification fails.

New here? Start with [SicLang in brief](https://github.com/massimilianoenea/siclang/blob/main/docs/index.md): one page that explains how
everything fits together, with diagrams.

## What a specification looks like

A specification is Markdown: free prose, in any language, ` ```yaml sic ` blocks in
constrained YAML, with rules and conditions in [CEL](https://cel.dev), and the examples
that prove them in ` ```gherkin sic ` blocks.

```yaml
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
```

```gherkin
Scenario: adding an item already on the list increases its quantity
  Given the fixture home_list
  And this Item exists:
    | as   | list      | name | quantity |
    | milk | groceries | milk | 1        |
  And I am anna
  When I call AddItem with { list: groceries, name: Milk, quantity: 2 }
  Then milk.quantity == 3
```

Every ambiguity is a compile error, every operation is a transaction, and every runtime
error leads to the line of the rule that raised it.

## Try it

You need [uv](https://docs.astral.sh/uv/); the shopping list's backend needs Node 24 or
newer and npm, the meeting rooms' only Python 3. Install `sic` from PyPI, and clone the
repository for the examples. It runs on macOS and Linux.

```bash
uv tool install siclang
```

```bash
git clone https://github.com/massimilianoenea/siclang && cd siclang
```

```bash
sic check examples/shopping-list
```

```bash
sic test examples/shopping-list
```

```bash
sic verify examples/shopping-list
```

`check` checks the specification; `test` runs its examples on the reference interpreter;
`verify` builds the project's backend (`examples/shopping-list/native/typescript`) and
puts it, through each of its drivers, through the same tests: the examples, the cases of
its free logic, and sessions of random requests compared with the interpreter.

## How it works

- **The specification** becomes an intermediate representation (IR) with a reference
  interpreter, which is its semantics.
- **The backend** is project code, in `native/`: the AI writes it in the language and with
  the libraries the project chooses, with a small runtime of the language's semantics
  that reads the IR. The manifest names the drivers (`sic-driver@0.1`) through which
  `sic` tests it; SicLang generates no code.
- **`sic verify`** runs every example of the specification through each driver, the cases
  of the free logic against its guarantees, and random sessions, comparing every answer
  and all the data with the interpreter. `sic` never calls a model.
- **The user interface** is project code; the screens gate runs the specification's
  examples through it, in a browser, on the project's backend.
- **In production** every error names its line in the specification, read from the IR;
  `sic fix` takes an incident to a reproduction and, when it can, to a tested fix.

## What it gives, and what it costs

With SicLang an agent delivers the same working application, and with it what code written
directly never leaves behind: the rules written down apart from the code, documentation
that is always in step with the code because it is the same source, tests that stay with
the project, and a gate that checks the code against every rule at every change. The
gate catches every wrong rule put into the specifications (100%); writing the code directly
leaves no test at all. The same rules check a backend in any language, and an error in
production leads to the line of the specification that it breaks.

This work costs the agent more today: about 2.3 times writing the code directly. The cost
is being optimized and has already fallen by about 15%. The numbers:
[Benchmark](https://github.com/massimilianoenea/siclang/blob/main/docs/benchmark.md).

## Documentation

The site: **https://massimilianoenea.github.io/siclang/**. In the repository the English
documentation is in [`docs/`](https://github.com/massimilianoenea/siclang/tree/main/docs/), the Italian one in [`docs/it/`](https://github.com/massimilianoenea/siclang/tree/main/docs/it/).

| Read | What is there |
| --- | --- |
| [Syntax](https://github.com/massimilianoenea/siclang/blob/main/docs/syntax.md) | The language reference, v0.1 |
| [Plan](https://github.com/massimilianoenea/siclang/blob/main/docs/plan.md) | Vision, rule, completed phases and open milestones |
| [Decisions](https://github.com/massimilianoenea/siclang/blob/main/docs/decisions.md) | The decision log (D1, D2, …) |
| [Runtime](https://github.com/massimilianoenea/siclang/blob/main/docs/runtime.md), [Driver](https://github.com/massimilianoenea/siclang/blob/main/docs/driver.md), [Verify](https://github.com/massimilianoenea/siclang/blob/main/docs/verify.md) | What a backend must do and how it is tested |
| [Project code](https://github.com/massimilianoenea/siclang/blob/main/docs/native.md), [Screens](https://github.com/massimilianoenea/siclang/blob/main/docs/screens.md) | What the project writes and what SicLang checks |
| [Benchmark](https://github.com/massimilianoenea/siclang/blob/main/docs/benchmark.md) | An agent with SicLang and without: cost, time, defects |

Work is tracked on the [roadmap board](https://github.com/users/massimilianoenea/projects/3).

## Status

Version 0.1, experimental. The language, the reference interpreter, the verification of
a backend through its drivers, the screens gate and auto-fix work and are tested in CI,
on two example backends (TypeScript on Node, Python); the syntax may still change before
1.0 ([decision D47](https://github.com/massimilianoenea/siclang/blob/main/docs/decisions.md)). `sic` is on PyPI. Next: a new real project
built from scratch.

## License

`sic` and the rest of the repository: [Apache-2.0](https://github.com/massimilianoenea/siclang/blob/main/LICENSE). SicLang puts no code into a
project: the specification, the screens and `native/`, the backend included, belong to
the project. What `sic` writes into `.sic/` or prints for the specification (the IR, the
canvas page, the examples it suggests) is under [0BSD](https://github.com/massimilianoenea/siclang/blob/main/LICENSE-0BSD): no conditions, not
even a notice.
