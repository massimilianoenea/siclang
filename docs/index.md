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

A specification reads like a document: it is mostly **prose, in natural language**, with
precise blocks inside it that `sic` checks and runs. That makes it the **project's
documentation** as well, and it stays true: if the code stops doing what it says,
verification fails.

SicLang is not a framework or a library, and it generates no code. It contains four
things: the language, the checks, the language's semantics (written down precisely and
run by a reference interpreter), and the contracts that make verification possible.
Everything else is project code, written by the AI with the libraries chosen for that
project.

## Who does what

The person and the AI talk in two ways:

- **in words, for what the application does.** The person says what they want, in their
  own language: "a request nobody confirms should expire when its time comes". The AI
  writes it into the specification, as prose and as a rule, and changes the code to
  match. When something is unclear, it asks.
- **through the canvas, for how it looks.** The person looks at the real screens, in
  every state of the examples, on desktop and on phone, and points at elements by name:
  "move `AddItem` below `ItemsToBuy`". Before accepting a change, they see the screens
  before and after.

Nobody edits the files by hand. The roles:

- **The person** asks, reviews and decides. They read the specification to know what the
  application does, and look at the canvas to see how it looks.
- **The AI** writes the specification, the screens and the project code (the backend
  included), and changes them when the person asks for something else.
- **`sic`** checks, runs and verifies. It never calls a model and never writes into the
  project's code.
- **The canvas** (`sic canvas`) is an HTML page with the screens to review: it is for
  looking, not for editing.

```mermaid
flowchart LR
    P([Person]) -- "in words:<br/>what it must do" --> AI([AI])
    P -- "from the canvas:<br/>this screen, this element" --> AI
    AI -- writes --> S["spec/<br/>prose and rules"]
    AI -- writes --> U["ui/<br/>the screens and their map"]
    AI -- writes --> N["native/<br/>the backend"]
    S --> C{{"sic<br/>check, test, verify"}}
    U --> C
    N --> C
    C -- "passes, or a precise error" --> AI
    C -- "the canvas:<br/>screens to look at" --> P
    S -- "reads as<br/>documentation" --> P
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
| `spec/` | the specification: Markdown documents, prose in the project's language with `yaml sic` and `gherkin sic` blocks inside | the AI |
| `ui/` | the user interface, in the stack the project chooses, and its map `ui/screens.yaml` | the AI |
| `native/<lang>/` | the backend and everything else that runs: transport, login, stores, scheduler | the AI |
| `.sic/` | what `sic` writes: the IR (the checked form of the specification), the canvas, the reproductions of incidents | `sic` |

`sic` never writes into `ui/` or `native/`.

## What a specification looks like

A specification is a Markdown document, and it reads like one. It has headings and
paragraphs, in the language the project chooses: the paragraphs explain what the
application does and why, the way a person would. Where a sentence becomes a rule, a
`yaml sic` block follows that says the same thing in a precise form, with conditions in
[CEL](https://cel.dev). The prose is for people; the blocks are what `sic` checks and
runs.

This is a real section of `examples/shopping-list/spec/lists.md`, the shopping list's
specification:

````markdown
## Adding an item

If the item is already on the list to buy, its quantity goes up instead of a
duplicate being created.

```yaml sic
event: ItemAdded
fields:
  item: Item
---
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
````

The sentence has its lines in the block. "Already on the list to buy" is the `let` that
looks for an item of the same list, with the same name, in the `to_buy` state. "Its
quantity goes up" is the `then` branch; "instead of a duplicate being created" is the
`else` branch, the only one that creates an item. The rest of the block:

- `input` and `output` give the operation's types. `ItemName` and `Quantity` are types
  the specification defines, with their constraints;
- `allow` says who may call it: a member of the list's household;
- `steps` say what happens. Every operation is one transaction: if a step fails, nothing
  is written.

Further on, the same document has its **examples**: short stories with a title in natural
language, written in Gherkin, which are also the tests. This one says that adding "Milk" to a list that
already has "milk" raises its quantity:

```gherkin sic
Feature: Lists

  Scenario: adding an item already on the list increases its quantity
    Given the fixture home_list
    And this Item exists:
      | as   | list      | name | quantity |
      | milk | groceries | milk | 1        |
    And I am anna
    When I call AddItem with { list: groceries, name: Milk, quantity: 2 }
    Then milk.quantity == 3
    And there is 1 Item where item.list == groceries
```

The starting records (`Given`), who acts (`I am`), the call (`When`) and what must hold
afterwards (`Then`). Every ambiguity is a compile error, and every runtime error leads to
the line of the rule that raised it. The meeting rooms' specification,
`examples/meeting-rooms`, is written the same way in Italian. The syntax is in
[Syntax](syntax.md).

## The specification is the documentation

In a SicLang project the specification, the documentation and the code are three views of
one source: the specification states what the application does, it reads as the
documentation, and the code is proven against it at every change. So the documentation is
always in step with the code; there is no separate requirements document that ages while
the code changes. The specification is that document:

- **it reads** like any documentation, on GitHub or on a site: headings, paragraphs,
  tables, in the project's language;
- **it is precise**: every rule written in words has its block, and `sic check` rejects a
  block that is ambiguous or inconsistent with the rest;
- **it stays true**: the examples are the document's use cases and also its tests.
  `sic test` runs them on the reference interpreter, `sic verify` on the backend, the gate
  through the screens. If the code stops doing what the document says, verification
  fails;
- **it changes first**: when the person asks for something else, the AI changes the
  specification, prose and blocks together, and the code from there.

```mermaid
flowchart LR
    R["a request<br/>in words"] --> SP["the specification<br/>prose, rules, examples"]
    SP -- "read by" --> PE(["people"])
    SP -- "run by" --> CK["sic test, sic verify,<br/>the screens gate"]
    CK -- "fails if the code<br/>does not do what it says" --> AI([AI])
```

`sic` checks the blocks, not the prose. That a paragraph says the same thing as its block
is up to the AI, which writes them together, and to the person who reviews them.

## The user interface

The interface is as much a part of the project as the backend, and `sic` checks it too.
The AI writes it in `ui/`, in any web stack (React, Angular, ...) with any component
library. SicLang draws nothing.

The person tells the AI how they want the screens in three ways, used together:

- **in words**: "on the list's page, show the items in two columns". The AI opens the
  work with `sic design <project> "<request>"`, which sets the UI aside as it is and writes
  its brief. If the request touches the specification (a piece of data, a rule, an
  ordering that is not there), the AI changes nothing and says what the specification
  would need;
- **through the canvas**: `sic canvas <project>` writes an HTML page with the screens of
  every example, before, at the moment of confirmation and after, on desktop and on
  phone. Every marked element carries its name: an operation's form (`AddItem`), one of
  its fields (`AddItem.name`), a query's list (`ItemsToBuy`), or a name given with
  `data-sic`. A touch copies the name, so the person can point the AI to exactly that
  element. Before accepting a change,
  `sic design <project> --check --canvas` shows every screen before and after;
- **through the map in YAML**, `ui/screens.yaml`, which reads like an index: the screens,
  each with its address, the queries it shows and the operations it offers. "Add a screen
  with what I bought this week" becomes a new entry in the map:

```yaml
screens:
  Home:
    path: /
    home: true
    shows: [MyLists]
  ShoppingList:
    path: /lists/:list
    params: {list: ShoppingList}
    shows: [GetShoppingList, ItemsToBuy]
    offers: [AddItem, MarkBought, RemoveItem]
```

```mermaid
sequenceDiagram
    participant P as Person
    participant A as AI
    participant S as sic
    P->>A: "show the items in two columns"
    A->>S: sic design "..." (sets the UI aside, writes the brief)
    A->>A: changes the files of ui/
    A->>S: sic design --check --canvas
    S-->>A: do the map, the UI's check and the gate pass?
    S-->>P: the canvas: every screen before and after
    P->>A: "yes" (or: "move AddItem above the list")
    A->>S: sic design --accept (or --discard)
```

Besides the map, the interface puts a few **marks** in the page (`data-sic-op`,
`data-sic-input`, ...) that say which form runs which operation and which field is which
input. Map and marks together make the `ui@0.1` contract.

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
- `sic test` runs the examples on the reference interpreter. It needs no backend. On a
  specification that does not pass `sic check` it names the first error only.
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
[Benchmark](benchmark.md).

## SicLang and Gherkin

SicLang writes its examples in Gherkin, the syntax of Cucumber and BDD: Scenarios with
Given, When and Then ([D61](decisions.md)). Agents and teams already know it, and it costs
the agent less than the YAML it replaced. What SicLang does not take from Cucumber is the
step definitions. In Cucumber a step means what its step definition, code the team writes,
does: the scenarios cannot run before that code exists, and they check only what is
written. In SicLang the steps are a fixed set, and the rules they test have a meaning of
their own, the reference interpreter's: `sic check` and `sic test` check the specification
before any backend exists, and `sic verify` adds random sessions to the examples. The
examples alone catch about 80% of the wrong rules, with the random sessions every one. The
backend talks to the gate through a small fixed contract, so it can be rewritten in another
language with the same specification, while step definitions are rewritten with the code.

For acceptance tests a team reads over code it already has, Cucumber is enough and costs
less. SicLang is for when the specification has to be the single source that checks any
backend on its own ([D60](decisions.md)).

## Try it

You need [uv](https://docs.astral.sh/uv/). The shopping list's backend needs Node 24 or
newer and npm; the meeting rooms' needs only Python 3. `sic` installs from PyPI; the
examples come from [the repository](https://github.com/massimilianoenea/siclang). It runs
on macOS and Linux.

```bash
uv tool install siclang
git clone https://github.com/massimilianoenea/siclang && cd siclang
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
| `sic canvas <project>` | writes one HTML page with the screens of every example and the name of every element, to review |
| `sic design <project> "<request>"` | sets up a change to the UI asked in words; `--check` tests it (with `--canvas` it shows the screens before and after), `--accept` and `--discard` finish it |
| `sic verify <project>` | the verification gate on the project's backend, through its drivers |
| `sic verify <project> --mutants` | how good the gate is on this specification: what it catches of its mutants, and the rules it cannot tell apart |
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
| [Benchmark](benchmark.md) | An agent with SicLang and without: tokens, time, defects |
| [Plan](plan.md) | Vision, rule, completed phases and open milestones |
| [Decisions](decisions.md) | The decision log (D1, D2, ...) |

Work is tracked on the [roadmap board](https://github.com/users/massimilianoenea/projects/3).
`sic` and the rest of the repository are under
[Apache-2.0](https://github.com/massimilianoenea/siclang/blob/main/LICENSE); what a
project writes, its backend included, belongs to the project.
