# SicLang

**English** · [Italiano](README.it.md) · [Documentation](https://massimilianoenea.github.io/siclang/)

*Spec Is Code*: what the specification says is what runs, *sic*, exactly as written.

SicLang is a specification language. It says **what** an application does (entities,
operations, rules, permissions, errors, examples) and **proves** that what was built does
it. It leaves **how** entirely open: no library, server, database, login or architecture
is imposed. The AI writes the specification and a developer reviews it; `sic`, the
toolchain, checks it, generates its backend, and verifies that every target does exactly
what the specification says. The specification depends on no programming language: a
target pack translates it into one. Today there are two, TypeScript and Rust; a pack for
another language goes through the same tests, and the specification does not change.

SicLang is not a framework or a library. It contains four things: the language, the
checks, the mechanical translation of the specification, and the contracts that make
verification possible. Everything else (transport, login, user interface, integrations)
is project code, written by the AI with the libraries chosen for that project, and the
gates check it.

## What a specification looks like

A specification is Markdown: free prose, in any language, and ` ```yaml sic ` blocks in
constrained YAML, with rules and conditions in [CEL](https://cel.dev).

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

You need [uv](https://docs.astral.sh/uv/); the targets need Node and npm (TypeScript) or a
Rust toolchain. `sic` and the packs are not on PyPI yet: use them from a checkout. They run
on macOS and Linux.

```bash
git clone https://github.com/massimilianoenea/siclang && cd siclang
```

```bash
alias sic='uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py'
```

```bash
sic check examples/shopping-list
```

```bash
sic test examples/shopping-list
```

```bash
sic build examples/shopping-list typescript
```

```bash
sic verify examples/shopping-list
```

`check` checks the specification; `test` runs its examples on the reference interpreter;
`build` generates the backend in `examples/shopping-list/.sic/build/typescript`; `verify`
puts every target through the same tests (the examples, and sessions of random requests
compared with the interpreter; on Postgres too with `SIC_DATABASE_URL`).

## How it works

- **The specification** becomes an intermediate representation (IR) with a reference
  interpreter, which is its semantics.
- **The target packs** (today TypeScript and Rust) generate from the IR a service without a
  transport, deterministically, and a driver (`sic-driver@0.1`) through which `sic` tests
  it. How the service is reached from outside is the project's choice, in `native/`.
- **Free logic** is written by the AI working on the project; `sic lock` tests it against
  the specification's guarantees before pinning it in the lockfile. `sic` never calls a
  model.
- **The user interface** is project code; the screens gate runs the specification's
  examples through it, in a browser.
- **In production** every error names its line in the specification; `sic explain`
  translates a stack trace, and `sic fix` takes an incident to a reproduction and, when it
  can, to a tested fix.

## Documentation

The site: **https://massimilianoenea.github.io/siclang/**. In the repository the English
documentation is in [`docs/`](docs/), the Italian one in [`docs/it/`](docs/it/).

| Read | What is there |
| --- | --- |
| [Syntax](docs/syntax.md) | The language reference, v0.1 |
| [Plan](docs/plan.md) | Vision, rule, completed phases and open milestones |
| [Decisions](docs/decisions.md) | The decision log (D1, D2, …) |
| [Targets](docs/targets.md), [Driver](docs/driver.md), [Verify](docs/verify.md) | How code is generated and how it is tested |
| [Project code](docs/native.md), [Screens](docs/screens.md) | What the project writes and what SicLang checks |

Work is tracked on the [roadmap board](https://github.com/users/massimilianoenea/projects/3).

## Status

Version 0.1, experimental. The language, the two targets (TypeScript with Drizzle, Rust
with SQL), Postgres, the gates, observability, auto-fix, pack upgrades and migrations work
and are tested in CI; the syntax may still change before 1.0
([decision D47](docs/decisions.md)). Next: publishing on PyPI, and a new real project
built from scratch.

## License

`sic`, the packs and the rest of the repository: [Apache-2.0](LICENSE). What a project
receives from SicLang, that is the generated code and the runtime files copied into the
build, is under [0BSD](LICENSE-0BSD): the project uses and distributes it as it likes,
with no notice to keep. The specification, the screens and `native/` belong to the
project.
