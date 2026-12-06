# SicLang in brief

*Spec Is Code*: what the specification says is what runs, *sic*, exactly as written.

This page explains how SicLang works, for a developer who has never heard of it. The other
pages go deeper; the last section says where.

## What it is, and the problem it solves

Today an AI can write a whole application from a conversation. The hard part is no longer
writing it. The hard part is knowing that what was written does what you asked, and that
it still does after the next change.

SicLang is a **specification language**. A specification says **what** the application
does: its entities, operations, rules, permissions, errors, and examples that show it at
work. It never says **how**: no library, server, database, login or architecture is
imposed. `sic`, the toolchain, **checks** the specification and **proves** that the
application built from it does what it says.

SicLang is not a framework or a library, and it generates no code. It contains four
things: the language, the checks, the language's semantics (written down precisely and
run by a reference interpreter), and the contracts that make verification possible.
Everything else is project code, written by the AI with the libraries chosen for that
project.

## Who does what

- **The person** talks to the AI. Nobody edits specification files by hand.
- **The AI** writes the specification, the screens and the project code (the backend
  included), and changes them when the person asks for something else.
- **`sic`** checks, runs and verifies. It never calls a model and never writes into the
  project's code.
- **The canvas** (`sic canvas`) is only for reviewing: the person looks at the screens
  instead of reading code.

```mermaid
flowchart LR
    P([Person]) -- "asks in words" --> AI([AI])
    AI -- writes --> S["spec/<br/>what the application does"]
    AI -- writes --> U["ui/<br/>the screens"]
    AI -- writes --> N["native/<br/>the backend"]
    S --> C{{"sic<br/>check, test, verify"}}
    U --> C
    N --> C
    C -- "passes, or a precise error" --> AI
    C -- "screens to look at<br/>(canvas)" --> P
```

## The parts of a project

```mermaid
flowchart TB
    subgraph Project
        Y["project.yaml<br/>the manifest"]
        S["spec/*.md<br/>the specification"]
        U["ui/<br/>the user interface<br/>and its map screens.yaml"]
        N["native/&lt;lang&gt;/<br/>the backend, in any language"]
        D[".sic/<br/>what sic writes"]
    end
    S -- "sic ir" --> D
    D -- "SIC_IR" --> N
    N -- "driver<br/>sic-driver@0.1" --> V(("sic verify"))
    U -- "marks in the page" --> G(("screens gate"))
    S --> V
    S --> G
```

| Part | What it holds | Who writes it |
| --- | --- | --- |
| `project.yaml` | the manifest: the project's name, the grammar version, the time zone, the backend's build command and drivers, the UI folder | the AI |
| `spec/` | the specification: Markdown with prose and `yaml sic` blocks | the AI |
| `ui/` | the user interface, in the stack the project chooses, and its map `ui/screens.yaml` | the AI |
| `native/<lang>/` | the backend and everything else that runs: transport, login, stores, scheduler | the AI |
| `.sic/` | what `sic` writes: the IR (the checked form of the specification), the canvas, the reproductions of incidents | `sic` |

`sic` never writes into `ui/` or `native/`.

## What a specification looks like

A specification is Markdown: prose in any language, and `yaml sic` blocks in constrained
YAML, with rules and conditions in [CEL](https://cel.dev). This is a shortened version of an
operation of `examples/shopping-list/spec/lists.md` (the real one also emits an `ItemAdded`
event), with one of its examples:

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

- `input` and `output` give the operation's types. `ItemName` and `Quantity` are types
  the specification defines, with their constraints.
- `allow` says who may call it: a member of the list's household.
- `steps` say what happens. Every operation is one transaction: if a step fails, nothing
  is written.
- The `example` is a test written as a story: the starting records (`given`), who acts
  (`actor`), the call (`when`) and what must hold afterwards (`then`).

Every ambiguity is a compile error, and every runtime error leads to the line of the rule
that raised it. The syntax is in [Syntax](syntax.md).

## The user interface

The interface is as much a part of the project as the backend, and `sic` checks it too.
The AI writes it in `ui/`, in any web stack (React, Angular, ...) with any component
library. SicLang draws nothing. It asks for two things, which together make the `ui@0.1`
contract:

- a **map**, `ui/screens.yaml`: the screens, each with its address, the queries it shows
  and the operations it offers;
- a few **marks in the page** (`data-sic-op`, `data-sic-input`, ...) that tell the gate
  which form runs which operation and which field is which input.

```yaml
screens:
  ShoppingList:
    path: /lists/:list
    params: {list: ShoppingList}
    shows: [GetShoppingList, ItemsToBuy]
    offers: [AddItem, MarkBought, RemoveItem]
```

The **screens gate** (`sic test <project> --screens`) opens a real browser (Chromium).
For each example of the specification it fills in the forms as a person would, presses
the buttons, and compares what happened with what the reference interpreter says. If the
API answers with an error, the screen must show it. If the specification says a user
cannot do something, the screen must not let them. Only web interfaces are checked by the
gate today. Marks, controls and details are in [Screens](screens.md).

## The backend

The backend is project code, in any language, in `native/<lang>/`. The examples have one
in TypeScript on Node (the shopping list) and one in Python with the standard library (the
meeting rooms). It follows the language's semantics, does what each operation says, and
holds everything around them: the transport (HTTP or other), the login, the stores, the
scheduler.

`sic` does not read it. It talks to it only through a **driver**: a small program of the
project that reads one JSON request per line and answers with one JSON line. `sic` sends
the same requests to the driver and to the reference interpreter, and compares the
answers and the data.

```mermaid
sequenceDiagram
    participant S as sic
    participant R as reference interpreter
    participant D as driver (project code)
    D->>S: ready: sic-driver@0.1
    S->>D: seed: the example's records
    S->>R: the same records
    S->>D: call AddItem, as anna
    S->>R: the same call
    D-->>S: answer
    R-->>S: answer
    S->>D: dump: all the data
    Note over S: same answer, same data?
```

The contract is in [Driver](driver.md), the semantics the backend must follow in
[Runtime](runtime.md), and what the project writes in [Project code](native.md).

## What can be built

- **Web user interfaces**, in any stack, in `ui/`. The gate checks them in a real browser
  against the examples. Only web interfaces are checked today.
- **Backends and APIs**, in any language, in `native/<lang>/`, checked through the
  driver.
- **Scheduled jobs** (`schedule`), **reactions to events** (`event`, `reaction`),
  **integrations with external services** (`integration`, with `on_failure` for when the
  service does not answer), and **free logic described by guarantees** (`logic`: the AI
  writes the code, and it is checked against the guarantees).
- **ETL, in part.** A `schedule` can read from an external system through an
  `integration`, transform data with expressions, enrich existing records one by one
  (`update` on an `all` read, with an integration call per record), and create or update
  records. It cannot yet create one record for each row read from outside: steps have no
  "for each" ([issue #26](https://github.com/massimilianoenea/siclang/issues/26),
  deferred). Today the loop over the source rows lives in project code, which calls an
  operation of the specification for each row. The specification keeps the rules each row
  must respect, and the examples check them.
- **Anything else that calls the backend's API** (a command-line tool, a mobile app, a
  bot) can be project code too. But `sic` verifies only the backend (through the driver)
  and web screens (through the gate).

## How verification works

```mermaid
flowchart LR
    SP["spec/"] --> CK["sic check<br/>the specification and the screens map"]
    CK --> T["sic test<br/>the examples on the<br/>reference interpreter"]
    T --> VF
    T --> SG["sic test --screens<br/>the examples through the<br/>real screens, in Chromium"]
    subgraph VF ["sic verify, for each driver"]
        direction TB
        B["build"] --> E["the spec's examples"]
        E --> L["the logic's cases"]
        L --> M["the language's semantics"]
        M --> RS["random sessions<br/>compared with the interpreter"]
    end
    VF --> OK(["what was built does what the spec says"])
    SG --> OK
```

- `sic check` checks the specification: types, references, rules, and the screens map.
- `sic test` runs the examples on the reference interpreter. It needs no backend.
- `sic verify` builds the backend and, through each driver, runs the examples, the cases
  of every `logic` (each answer must meet its guarantees), a fixed list of cases on the
  language's semantics, and random sessions: thousands of requests aimed at the edges of
  the specification, sent to the backend and to the interpreter. The answers (with the
  line of the rule that raised each error) and the data must be the same. A failure is
  shrunk to the shortest sequence that still fails and printed as an example to add to
  the specification.
- `sic test --screens` is the screens gate, described above.
- **`sic fix`** closes the loop for production. When a call fails unexpectedly, the
  backend can write an *incident*. `sic fix` replays it on the interpreter and on the
  backend and says whose bug it is: the specification's (a person decides), a `logic`'s
  or the rest of the backend's (the AI fixes the code, and `sic fix --check` checks the
  fix).

```mermaid
flowchart LR
    A["a call fails<br/>in production"] --> I["incident<br/>sic-incident/0.1"]
    I --> F["sic fix<br/>reproduce and shrink"]
    F --> X{"who fails?"}
    X -- "the interpreter too" --> SPEC["SPEC: a person completes<br/>the specification"]
    X -- "a guarantee or a logic" --> LG["LOGIC: the AI rewrites it"]
    X -- "anything else" --> BK["BACKEND: the AI fixes it"]
    LG --> CH["sic fix --check"]
    BK --> CH
```

Details: [Verify](verify.md) and [Auto-fix](autofix.md).

## Try it

You need [uv](https://docs.astral.sh/uv/). The shopping list's backend needs Node 24 or
newer and npm; the meeting rooms' needs only Python 3. `sic` is not on PyPI yet: use it
from a checkout of [the repository](https://github.com/massimilianoenea/siclang). It runs
on macOS and Linux.

```bash
git clone https://github.com/massimilianoenea/siclang && cd siclang
alias sic='uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py'
sic check examples/shopping-list
sic test examples/shopping-list
sic verify examples/shopping-list
```

## The commands

| Command | What it does |
| --- | --- |
| `sic check <project>` | checks the specification and the screens map |
| `sic ir <project>` | writes the IR, `<project>/.sic/ir.json` |
| `sic test <project>` | runs the examples on the reference interpreter |
| `sic test <project> --screens` | runs them through the project's screens, in a browser, on the project's backend |
| `sic canvas <project>` | writes one HTML page with the screens to review |
| `sic design <project> "<request>"` | sets up a change to the UI asked in words; `--check`, `--accept` and `--discard` finish it |
| `sic verify <project>` | the verification gate on the project's backend, through its drivers |
| `sic fix <project> <incident>` | from a production incident to a tested fix (`--check` checks the fix) |
| `sic --version` | the toolchain's version |

## Where to go next

| Page | What is there |
| --- | --- |
| [Syntax](syntax.md) | The language reference, v0.1 |
| [IR](ir.md) | The checked form of the specification and the reference interpreter |
| [Runtime](runtime.md) | The language's semantics, precisely, for whoever writes a backend |
| [Driver](driver.md) | The `sic-driver@0.1` contract through which `sic` tests the backend |
| [Verify](verify.md) | How `sic verify` proves that the backend does what the specification says |
| [Project code](native.md) | The backend and everything else the project writes in `native/` |
| [Screens](screens.md) | The user interface, its contract and the screens gate |
| [Auto-fix](autofix.md) | From an incident in production to a tested fix |
| [Distribution](distribution.md) | Installing `sic` |
| [Plan](plan.md) | Vision, rule, completed phases and open milestones |
| [Decisions](decisions.md) | The decision log (D1, D2, ...) |

Work is tracked on the [roadmap board](https://github.com/users/massimilianoenea/projects/3).
`sic` and the rest of the repository are under
[Apache-2.0](https://github.com/massimilianoenea/siclang/blob/main/LICENSE); what a
project writes, its backend included, belongs to the project.
