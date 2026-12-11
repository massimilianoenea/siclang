# SicLang – Decision log

Each decision has a date, a choice and a reason, and where needed the rejected
alternatives. Decisions can change, but the reason stays on record here: a superseded
decision stays where it is and says which one replaces it. New decisions start from an
issue with the "decision" label and cite it. The plan is in [`plan.md`](plan.md).

Entries D1 to D48 come from the project's history before the repository became public:
they state the choice and the reason, and the text stands on its own.

## D1 · Who reads the specification: a developer (02/12/2026)
- **Choice:** the specification is read by a developer, not a customer.
- **Why:** this way it can use structure, types, states and errors without watering them
  down.

## D2 · Source of truth: the specification only (02/12/2026)
- **Choice:** generated code is never edited by hand; you change the specification and
  regenerate.
- **Why:** if the generated code diverges from the specification, the specification stops
  saying what the application does. Code that the specification does not describe lives
  in `native/` (D28).
- **Partly replaced by D52:** there is no generated code. The backend is project code,
  which the AI changes with the specification and `sic verify` checks against it; the
  specification stays the source of truth.

## D3 · Format: Markdown with blocks in constrained YAML (02–03/12/2026)
- **Choice:** a specification file is Markdown, free prose with ` ```yaml sic ` blocks
  inside it. The blocks are YAML 1.2 without anchors, validated by a JSON schema
  (`docs/sic.schema.json`).
- **Why:** every editor highlights YAML, the schema gives validation and completion, and
  every language has a parser. The prose stays as documentation next to the rules.
- **Rejected:** a grammar entirely our own, after studying the precedents (Wasp's lesson:
  a new DSL costs editors, parsers and tools).

## D4 · Rules in CEL (03/12/2026)
- **Choice:** conditions, permissions and invariants are written in CEL (Common Expression
  Language), Google's expression language also used in Kubernetes. Queries over entities
  are written with the YAML structure.
- **Why:** with the rules in a formal language almost everything is generated from
  templates; only free logic is left to the AI, inside a gate.
- **Partly replaced by D52:** nothing is generated from templates; the rules in CEL are
  what the interpreter runs and what `sic verify` checks the backend against.

## D5 · Formal blocks in English, prose in any language (02/12/2026)
- **Choice:** keywords and formal blocks in English only; prose in the team's language,
  declared in the manifest.
- **Why:** a single grammar, no variant per language.

## D6 · Ambiguity is a compile error (02/12/2026)
- **Choice:** if generating the code would require guessing, the compiler stops. The
  answer goes into the specification, never only into the code.
- **Examples:** E0412 (a logic's guarantees admit more than one result), E0521 (a
  migration that would have to guess a rename).
- **Partly replaced by D52:** E0521 left with `sic migrate`; E0412 stays.

## D7 · The stack is chosen per project (02/12/2026)
- **Choice:** the domain is independent of the stack; frontend, backend and database are
  chosen per project with the target packs named in the manifest.
- **Why:** Angular or Next, Node or Rust are chosen by need, not by the team's skills.
- **Partly replaced by D52:** the stack is still chosen per project, by writing the
  backend in it; there are no target packs.

## D8 · A suite of tools; a project's repository contains only the specification (02/12/2026)
- **Choice:** compiler, gates, auto-fix, upgrades and reader are tools adopted one at a
  time. A project's repository contains specifications, manifest, lockfile, `native/`,
  `ui/` and migrations; generated code is not versioned, like `node_modules`. The
  compiler and the packs are packages with a pinned version.
- **Partly replaced by D52:** there is no generated code, no lockfile, no packs and no
  migrations written by `sic`; a project's repository contains specifications, manifest,
  `native/` (the backend included) and `ui/`, and the toolchain is the only package.

## D9 · Deterministic build (02/12/2026)
- **Choice:** the build never calls a model and stops if the lockfile does not match the
  specification (E0501).
- **At the time:** only `generate`, locally, could call a model. **Superseded by D33:**
  `sic` never calls a model.
- **Replaced by D52:** there is no build and no lockfile.

## D10 · Free logic lives in the versioned lockfile (02–03/12/2026)
- **Choice:** the code the AI writes for free logic lives in the project's lockfile,
  marked as generated, one file per target, with the hash of the guarantees it came from.
  Orphan fragments are removed.
- **Why:** the build stays deterministic and reuses code already verified; merge conflicts
  arise only on the same logic.
- **Replaced by D52:** the code of a `logic` is part of the backend, and `sic verify`
  checks it on cases made from the IR, through the driver's `logic` request.

## D11 · One source, several views (02/12/2026)
- **Choice:** the functional view is generated from the formal blocks and cannot diverge
  from them; target-specific details live in `native/` and in the manifest.

## D12 · Standard operations always declared, with `crud` as a shortcut (02/12/2026)
- **Choice:** create, update and delete are always declared; `crud` is one line that the
  compiler expands into four operations.

## D13 · Time in the language from phase 0 (02/12/2026)
- **Choice:** the user and the current time are explicit inputs; durations, deadlines and
  scheduled tasks are part of the language.
- **Why:** tests stay reproducible.

## D14 · Test domain: the shopping list (02/12/2026)
- **Choice:** the shopping list shared by a household, with three modules that use every
  construct. From phase 2 there is also a second project, the meeting rooms.

## D15 · The name: SicLang, command `sic` (03/12/2026)
- **Choice:** SicLang (*Spec Is Code*); `sic` for the command, the blocks, the folders and
  the lockfile.
- **Rejected:** Speccast, Forma, Stele (already used in the same niche).

## D16 · A reference interpreter as semantics and oracle (03/12/2026)
- **Choice:** an interpreter runs the IR in memory; it is the language's semantics written
  as code and the oracle every target is compared against.

## D17 · Two targets for the PoC: TypeScript and Rust (03/12/2026)
- **Choice:** the first target packs are TypeScript and Rust.
- **Why:** two very different languages prove that the specification does not depend on
  the target and that the gate really compares behavior, not code.
- **Replaced by D52:** there are no target packs; the examples have backends written by
  the AI, in TypeScript and in Python.

## D18 · Reads on Postgres go through a neutral layer (03/12/2026)
- **Choice:** `targets/postgres/plan.py` decides once what the database evaluates and what
  stays in the app; each library writes it its own way: Drizzle in TypeScript, SQL in Rust.
- **Why:** another ORM (Prisma, SeaORM) is just another rendering of the same plans.
- **Replaced by D52:** the Postgres layer left with the packs; how a backend reads its
  store is its own choice.

## D19 · Unchecking merges the items (04/12/2026)
- **Context:** buying the milk, putting it back on the list and unchecking the first one
  violated the `unique` constraint.
- **Choice:** quantities add up, as `AddItem` does; `UnmarkBought` merges the two items.

## D20 · Three syntax choices from the second project (04/12/2026)
- **Choice:**
  - an enum value is written on its own where the field is that enum (`change: confirmed`),
    with E0109 if the same word is also a variable;
  - in examples a duration is written as in `every` (`by: 90 minutes`);
  - `update` and `apply`, like `delete`, also work on a set of records.

## D21 · The auto-fix autonomy rules (04/12/2026)
- **Choice:**
  - only generation bugs (LOGIC) with a reproduced case are fixed automatically;
  - the specification is never touched: a person approves every change;
  - if the fix does not pass the gate, the lockfile goes back to how it was;
  - SPEC and PACK stay with a person, with the reproduction as the starting point.
- **Partly replaced by D52:** the code the AI fixes on its own is the project's backend
  (`LOGIC` and `BACKEND`), checked by `sic fix --check`; there is no lockfile to put back
  and no `PACK` verdict. A person still decides every change to the specification.

## D22 · Pagination: `page<E>` with the cursor on the record (04/12/2026)
- **Choice:** a query with output `page<E>` takes `after` (the last record of the previous
  page) and `limit`, and returns `items` and `next`.
- **Why:** like Stripe's `starting_after`, pages neither skip nor repeat records if the
  data changes, and examples write the cursor by name.

## D23 · SicLang gives the structure, the AI builds (04/12/2026)
- **Choice:** SicLang contains only the language, the checks, the mechanical translation
  and the contracts. Login and sessions, CORS, themes, graphical components, layout and
  integrations are written by the AI in the project, with the libraries chosen for the
  project, and the gates check them.
- **Consequence:** login leaves the roadmap; SicLang offers only the hook, and the access
  rules go in the specification.
- **Partly replaced by D52:** the mechanical translation is gone; SicLang contains the
  language, the checks, the language's semantics as the reference interpreter defines it,
  and the contracts.

## D24 · The user interface is project code; SicLang asks for the `ui@0.1` contract (04/12/2026)
- **Choice:** the AI writes the user interface with the project's stack (in the examples
  React, shadcn/ui, Tailwind). SicLang asks only for the `ui/screens.yaml` map and the
  `data-sic-*` markers in the page, and the gate runs the examples through the user
  interface.
- **Rejected:** the catalog of 19 components, the JSON screen format on json-render, the
  `react-shadcn` pack and `sic screens`: built and then removed, because they made
  SicLang a framework (D23).

## D25 · The canvas is only for review (04/12/2026)
- **Choice:** `sic canvas` shows the snapshots of the examples, with the names of the
  elements to use when talking to the AI. No editor: people who use SicLang never edit
  files by hand.

## D26 · Upgrades before the design system; pack versions side by side (04/12/2026)
- **Choice:** phase 6 goes first because it is smaller and has no syntax choices. Each
  target pack has versions side by side, each with its own toolchain; `sic upgrade` moves
  the project only if every gate passes.
- **Replaced by D52:** there are no packs to upgrade; the project upgrades its own stack,
  and `sic verify` says whether it still does what the specification says.

## D27 · No registry of our own: `sic` and the packs are Python packages via uv (04/12/2026)
- **Choice:** only `sic` is installed; each version of a pack is a package
  `sic-pack-<name>`, pinned with its hash in `sic.lock/packs.txt`. Index, download, cache
  and verification are uv's; provenance will come from PyPI's Sigstore attestations.
- **Why:** established tools already do it (D23).
- **Replaced by D52:** only `sic` is a package; there are no packs and no
  `sic.lock/packs.txt`.

## D28 · Project code lives in `native/` (04/12/2026)
- **Choice:** what the specification does not say and the application needs is written by
  the AI in `native/<target>/`; `sic build` copies it and never writes inside it. A file
  with the path of a generated file stops the build (E0510); dependencies are merged with
  the pack's (E0511).
- **Partly replaced by D52:** `native/` holds the whole backend; `sic` copies nothing and
  builds nothing, so E0510 and E0511 are gone.

## D29 · Migrations: nothing is guessed, the deploy applies them (04–05/12/2026)
- **Choice:** `sic migrate` writes the next migration in the project; renames and drops
  are stated by whoever changes the specification (`--rename`, `--drop`), otherwise
  E0521. Migrations are applied by the project's deploy with established libraries
  (drizzle-kit, refinery, Flyway), not by the servers at startup.
- **Replaced by D52:** `sic migrate` left with the packs; the project migrates its stores
  with the tools it chooses.

## D30 · Binding rule: SicLang never becomes a library or a framework (05/12/2026)
- **Choice:** SicLang says *what* an application does and proves that what was built does
  it; it leaves *how* entirely open. Every change passes four checks before code is
  written (which of the four things it belongs to, whether it is written in the
  specification, whether a library already does it, whether it constrains an
  implementation). A piece that does not pass them is removed, even if it works.
- **Where:** [`CLAUDE.md`](https://github.com/massimilianoenea/siclang/blob/main/CLAUDE.md), before every other instruction.
- **Consequence:** an independent audit of the repository found eight pieces to remove or
  change; the fixes are D31–D36.

## D31 · The scheduler belongs to the project; the "concurrent server" leaves the roadmap (05/12/2026)
- **Choice:** the specification says *when* (`every`, `at`, `timezone` in the manifest;
  only intervals that a cron expression states exactly, E0271 and E0272). The generated
  code gives the list with the cron expression and `run`; the project chooses the
  scheduler in `native/` (croner, the `cron` crate).
- **Rejected:** a task engine of our own inside the generated servers.
- **Also:** how many requests to serve at once is a choice of the project, not of the
  specification.
- **Partly replaced by D52:** there is no generated code: the IR gives each task's cron
  expression, and the backend runs a task by name.

## D32 · Service and driver: transport, login and telemetry belong to the project (05/12/2026)
- **Choice:** the packs generate the application as a service without a transport (calls
  by name with JSON values) and a driver `sic-driver@0.1` (one JSON line per request on
  stdin and stdout). `sic verify`, `sic fix`, `sic lock` and the screens gate go through
  the driver. Transport, startup, login, scheduler, incidents and tracing are project code
  in `native/`; the only hook by name is `serve`.
- **Rejected:** the generated HTTP server (`http@0.1`), the entry point, the development
  mode, `sic serve`, `sic openapi`, OpenTelemetry spans in the packs. The service gives
  only the `observe` hook with the names and lines of the specification.
- **Partly replaced by D52:** the packs no longer generate the service and the driver: the
  driver is project code, declared in `project.yaml`; `sic lock` is gone, and so are the
  `observe` hook and the other telemetry hooks.

## D33 · `sic` never calls a model (05/12/2026)
- **Choice:** the session's AI writes, `sic` checks. The AI writes free logic and
  `sic lock` tests it against the guarantees; `sic design` opens the work and `--check`
  tests it with the gate; `sic fix --check` retests a fragment against the incident.
- **Why:** which model to use, and how and when to call it, is not written in the
  specification.
- **Replaces:** D9 in the part about `generate`.
- **Partly replaced by D52:** `sic lock` is gone: `sic verify` checks the code of a
  `logic` against its guarantees.

## D34 · Ids are opaque (05/12/2026)
- **Choice:** `sic verify` compares ids up to a one-to-one correspondence with the
  interpreter's.
- **Why:** how a target numbers records is its own choice; `tests/check_ids.py` tests it
  with a pack that numbers each entity on its own.

## D35 · Incidents are delivered by the `report` hook (05/12/2026)
- **Choice:** the service prepares the incident in the `sic-incident/0.1` format that
  `sic fix` reads and delivers it to the `report` hook; the project decides where to keep
  it.
- **Rejected:** servers that write incident files.
- **Partly replaced by D52:** whether and how the backend prepares incidents and where it
  keeps them is project code; `sic fix` still reads `sic-incident/0.1`.

## D36 · Integrations have no `timeout` (05/12/2026)
- **Choice:** `timeout` leaves the integration syntax.
- **Why:** how long to wait for an external service is a runtime behavior that the
  specification does not name: the project decides it with its library. The
  specification states only the fallback (`on_failure`).

## D37 · Text: `startsWith`, `endsWith`, `contains`, without regular expressions (05/12/2026)
- **Choice:** expressions have CEL's three standard methods on text. On a text with
  `case: insensitive` they ignore case, like `==`. "Only @company.com emails get in" is
  written `input.user.email.endsWith("@company.com")` and an example tests it.
- **Rejected:** `matches`. JavaScript, Rust and Postgres read regular expressions
  differently, and the same example would give different results on different targets.

## D38 · `date(now)`: the day in the project's time zone (05/12/2026)
- **Choice:** `date(now)` gives the `Date` of an instant in the manifest's time zone
  (`timezone`, UTC without it); `date("2026-12-05")` writes a date. A `Date` compares only
  with a `Date` (E0210), and a `Date` input must be a real day.
  Adding days to a date does not exist yet: it will be added when a project asks for it.
- **Why:** "no future dates" is specification, and the examples fix `now`: the rule is
  tested, instead of ending up in an input filled in by the transport.

## D39 · `me.<field>`: the caller's record (05/12/2026)
- **Choice:** an entity declares that it is a user's record with `me: <field>`, where the
  field is its `User` and a `unique` constraint makes it unique. Then `me.<entity
  field>` reads the caller's record, in `allow` too: `allow: me.role ==
  "admin"`. If the caller has no such record the answer is `forbidden`. Only one
  `me:` per project.
- **Why:** the role permission is written where it is read, and `allowed` answers
  according to the role: the user interface uses it for the menu instead of redoing it by
  hand.
- **Rejected:** reads inside `allow`, which would turn a permission into a small program.

## D40 · `unlinkable`: records that are not linked to whoever creates them (05/12/2026)
- **Choice:** an entity with `unlinkable: true` promises that its ids do not reveal the
  order in which the records were created, and that the operations that create it pass
  the caller neither to the incident nor to `observe`. Each pack chooses how to keep the
  promise; the specification does not name an id type. `sic verify` tests it on what is
  visible: the ids in the responses and the incidents.
- **Out of scope:** the physical order of rows in the database and what the project's
  logs write belong to the project (`native/`).
- **Partly replaced by D52:** there is no `observe`; each backend, not each pack, chooses
  how to keep the promise.

## D41 · `sic build` describes the calls in JSON Schema (05/12/2026)
- **Choice:** the build writes a JSON Schema description of the inputs, responses and
  errors of every driver call. It is a mechanical translation of the specification;
  whether to derive the user interface's types from it, and with which tool, is up to the
  project.
- **Rejected:** a generated client, functions or hooks for a user interface framework.
- **Replaced by D52:** there is no build, and the JSON Schema of the calls was dropped.

## D42 · The license: Apache-2.0, and 0BSD for what goes into the project (06/12/2026)
- **Choice:** `sic`, the packs and the rest of the repository are under Apache-2.0
  ([`LICENSE`](https://github.com/massimilianoenea/siclang/tree/main/LICENSE)). What a project receives from SicLang is under 0BSD
  ([`LICENSE-0BSD`](https://github.com/massimilianoenea/siclang/tree/main/LICENSE-0BSD)): the runtimes that the packs copy into the build (with the line
  `SPDX-License-Identifier: 0BSD`) and everything that `sic` and the packs write into the
  project (generated code, SQL, migrations, JSON Schema). The specification, the screens,
  `native/` and the fragments in `sic.lock/` belong to the project: no SicLang license
  touches them, and the pack does not write the license in the build's `package.json` or
  `Cargo.toml`. The packages declare it (`License-Expression`).
- **Why:** Apache-2.0 is permissive and grants a patent license, which matters for a tool
  in other people's pipelines. With Apache or MIT on the build as well, anyone who
  distributes their application would have to carry SicLang's notice along: a constraint
  on the project, against the binding rule. 0BSD does not even ask for the notice, like
  Bison's exception for the code it generates.
- **Rejected:** MIT on everything (no patents, and the notice to keep in the build); GPL
  or AGPL (conditions on other people's projects); staying private (no publication,
  [#3](https://github.com/massimilianoenea/siclang/issues/3)).
- **Partly replaced by D54:** there are no packs, runtimes or generated code any more;
  what 0BSD covers now is listed in D54.

## D43 · Error text lives in the user interface (06/12/2026)
- **Choice:** the specification names errors with a code (`require ... else: room_busy`)
  and the line of the rule; the text a person reads is written by the AI in the project's
  user interface, with the translation library the project chooses. The screens gate
  checks that every error is shown (`data-sic-error`), not with which words.
- **Why:** text is presentation: it changes with language, tone and screen, and the
  specification has a single language (`docs_language`). Another user interface, or an
  API client, gives the same codes its own words.
- **Rejected:** a `message:` next to `else`. If one day the exact words become a
  requirement (a text imposed by law), it will be a new question.

## D44 · No reverse navigation: reads stay explicit (06/12/2026)
- **Choice:** "the items of a list" is written as an `all: Item` read with
  `where: item.list == input.list`; there is no `list.items` in expressions.
- **Why:** entity reads are YAML structure, never hidden inside an expression: the reader
  sees every database access, and a pack translates it into a single query. There is only
  one way to say it, and the AI writes the specification: brevity matters little.

## D45 · No cap on reads in the language (06/12/2026)
- **Choice:** the language puts no maximum on `all` reads inside operations. A domain
  limit ("at most 50 lists per household") is a rule: `require` with `count`, tested by
  the examples. How many records a service can handle is up to the pack and the project:
  reads already run in the database.
- **Rejected:** a mandatory cap, which would be a runtime behavior that the specification
  does not name; `limit: N` on reads ("the last three notes"), which will be added when a
  project asks for it.

## D46 · No SicLang formatter (06/12/2026)
- **Choice:** SicLang has no formatter. YAML forms that would change the meaning are
  `sic check` errors (E0001, E0002); the rest is style, which the AI follows from
  `docs/syntax.md`. A project that wants a fixed style uses a tool of its own, for example
  prettier on the `yaml` blocks.
- **Why:** it would be a piece to maintain that proves nothing; no person writes the
  specification by hand.

## D47 · Language versions: one per `sic`, errors that guide (06/12/2026)
- **Choice:** `language` in the manifest states the specification's version, and a `sic`
  reads only its own (E0270 for the others). When a version changes a form
  incompatibly, the old form gives an error of its own that shows the new one; the AI
  rewrites the specification guided by the errors, and `sic upgrade` changes `language`
  only when `check`, the examples and the gates pass, as it does today for packs. After
  1.0 a minor version only adds ([#30](https://github.com/massimilianoenea/siclang/issues/30)).
- **Rejected:** several versions read together, like Rust editions: the compiler would
  have to carry all of them along. An automatic rewrite, like
  `cargo fix --edition`: one more engine, for a job the AI does starting from the
  errors.
- **Partly replaced by D52:** `sic upgrade` is gone: `language` in the manifest changes
  when the check, the examples and the gates pass.

## D48 · Maps in expressions have the type the context expects (06/12/2026)
- **Choice:** a map written in an expression (`{"aisle": 1, "shelf": 2}`) is a value of
  the type with fields that the context expects: a field in `set`, an input in `with`,
  the other side of an `==`. A key the type does not have, a missing required field or a
  value of the wrong type are check errors; a map where no type with fields is expected
  is E0210.
- **Why:** today a wrong map passes `sic check` and is only discovered at runtime.
- **Rejected:** forbidding them, which would take away an operation's way of writing a
  value with fields on its own.

## D49 · Documentation in two languages, one site, one public repository (06/12/2026)
- **Choice:** the documentation, the README and the site are in Italian and English, and
  are kept aligned: English lives at the paths the code cites (`docs/<name>.md`, which
  `sic design` reads), Italian in `docs/it/`, with the same file names; a test checks
  that the two versions have the same pages, the same sections and the same code blocks.
  The site is built with Zensical and goes on GitHub Pages, one version per language. The
  shopping list is in English; the meeting rooms stay in Italian, because the prose of a
  specification can be in any language. Issues, comments and the board are in English.
  The public repository starts from a new history
  ([#31](https://github.com/massimilianoenea/siclang/issues/31)).
- **Why:** SicLang is read outside Italy too; people who use it in Italian find the same
  documentation. Zensical, from the creators of Material for MkDocs, which is now in
  maintenance-only mode, reads the Markdown in `docs/` as it is and is a tool of the
  repository, not of the projects that use SicLang.
- **Rejected:** English only; an automatic translation at every build, which no one
  rereads.

## D50 · A value that can be of a type goes there, checked (06/12/2026)
- **Choice:** where a type is expected, a value whose type can hold a value of it is
  accepted and checked when the operation runs: a `Decimal` goes where an `Integer` goes
  if it has no fraction, a `Text` where an enumeration goes if it is one of its values,
  in every position (a field, an input, the argument of a rule, a list). An enumeration
  goes where a `Text` goes, as the text of its value. Every target does the same, and
  `tests/check_variance.py` keeps it
  ([#34](https://github.com/massimilianoenea/siclang/issues/34)).
- **Why:** the interpreter and the TypeScript target already accepted these values, the
  Rust target did not build them: the language had one answer per target. Checking the
  value keeps the specifications short (no conversion functions to write) and loses
  nothing, because a value that does not fit is an error at its line.
- **Rejected:** refusing narrowing at compile time, which would need explicit
  conversions in the language; refusing an enumeration where a text goes, which forbids
  writing a state into a text field.

## D51 · What an operation returns or emits is checked: `invalid_output` (06/12/2026)
- **Choice:** the value an operation returns and the fields of an event it emits are
  checked against their type and constraints, like an input. A value that does not fit
  ends the operation with the new language error `invalid_output`, at the line of the
  `return` or of the event's field, and nothing is written. The compiler adds it to the
  errors of an operation only where a value may not fit
  ([#35](https://github.com/massimilianoenea/siclang/issues/35)).
- **Why:** the interpreter checked outputs and the targets did not, so the same
  specification answered differently. `invalid_input` would blame the caller for a value
  the operation built.
- **Rejected:** no check (a value outside its type reaches the client or the reactions);
  `invalid_input` or `internal` for these values.

## D52 · No packs: the backend is project code, verified through the driver (06/12/2026)
- **Choice:** SicLang generates no backend. The code-generating packs (TypeScript with
  Drizzle, Rust, Postgres) are removed; the backend is project code, written by the AI in
  `native/<target>/` in the language and with the libraries the project chooses, and
  `sic verify` checks it only through `sic-driver@0.1`. `sic` runs every example of the
  specification itself through the driver and compares answers and data with the
  reference interpreter, and the random sessions add the data that exposes the
  language's edges. The semantics of the language (ranges, case-insensitive text,
  timestamps, error codes, the line of every error read from the IR, the order of the
  checks) is written by the project's AI as a small runtime, following
  `docs/runtime.md`; SicLang ships none, and the semantic cases of `sic verify` check it.
  The work is done in this order: first the kit, then moving into the driver what went
  through packs, then removing the packs, so that no guarantee is lost on the way
  ([#44](https://github.com/massimilianoenea/siclang/issues/44)).
- **Why:** one generator per language and stack did not scale (about 10,000 lines for
  two languages) and limited projects to those languages. Experiments on shopping-list
  (December 6, 2026) showed a hand-written backend on a small runtime green on the first
  try after three changes to the specification, with no spec line written by hand, and
  every escaped defect found by the specification's examples, which the pack contract
  left to the pack's own translation.
- **Rejected:** keeping the generators (A); a backend written by hand with no runtime
  (B: spec lines copied into the code break at every change to the text); a runtime
  shipped by SicLang and required by `sic`, which would make SicLang a library and bring
  back a list of supported languages; keeping the packs as optional reference
  implementations, which would leave code to maintain that no project needs.

## D53 · Missing values last in every order (06/12/2026)
- **Choice:** an `order_by` key puts missing values after the present ones, whether it
  is ascending or `desc`; `desc` reverses only the order of the present values. The
  interpreter, `docs/runtime.md`, `docs/ir.md` and the example backends follow it, and
  a meeting-rooms example keeps it ([#49](https://github.com/massimilianoenea/siclang/issues/49)).
- **Why:** it is the rule the documentation already stated and the one a
  specification's prose expects ("first the most recently confirmed, then those never
  confirmed"). The interpreter reversed the whole comparison, as Postgres does by
  default for `DESC`; with no generated database (D52) there is no reason to follow one
  database's default, and a backend on any store can ask for this order (`NULLS LAST`,
  a sort function).
- **Rejected:** missing values first on `desc` (the order would depend on the direction
  in a way a reader does not expect); `nulls: first|last` on each key in the
  specification (syntax no specification has needed; it can come later without
  changing this default).

## D54 · 0BSD for what `sic` writes or prints for a project (06/12/2026)
- **Choice:** D42's split stays: `sic` and the repository under Apache-2.0, what a
  project receives from SicLang under 0BSD. With no packs (D52) that is what `sic`
  writes into a project's `.sic/` folder (the IR, the canvas page with its scripts and
  styles, the design brief, an incident's reproduction) and the examples it prints for
  the AI to copy into the specification (the smallest failing case of `sic verify`, the
  reproduction of `sic fix`). The specification, the screens and `native/` belong to
  the project ([#53](https://github.com/massimilianoenea/siclang/issues/53)).
- **Why:** these pieces end up among the project's files, and the canvas page can be
  published with it; 0BSD keeps every one of them free of conditions, as D42 wanted for
  the generated code.
- **Rejected:** Apache-2.0 only, which would leave a doubt, small but real, on text
  that SicLang writes into a project's specification and on the canvas page.

## D55 · `main` changes only through a pull request with green checks (07/12/2026)
- **Choice:** a ruleset on the default branch of the public repository: no deletion and
  no force push; every change through a pull request, with no approval required; one
  required status check, `all checks` of the `checks` workflow, green when every job
  passed or was skipped on purpose; no requirement to be up to date with `main`; merge,
  squash and rebase all allowed; nobody bypasses it, the owner included. Claude
  sessions work on a branch, open a pull request and merge it once `all checks` is
  green ([#43](https://github.com/massimilianoenea/siclang/issues/43)).
- **Why:** the repository is public and nothing stopped a direct push, a force push or a
  merge with red CI. A single required job, rather than the three groups by name,
  because a matrix job skipped on a documentation-only change reports one check named
  `checks`, and a rule naming the groups would wait for them forever. CI runs again on
  `main` after every merge, so being up to date before merging would only add runs on
  stacked pull requests.
- **Rejected:** direct pushes for the owner with protection only against force push and
  deletion (CI would still be optional); required reviews (a single maintainer cannot
  approve their own pull requests); linear history (merge commits have been used so
  far); classic branch protection (rulesets are the newer mechanism and can be exported
  and imported as JSON).

## D56 · An example can be `like` another (07/12/2026)
- **Choice:** an example may name another with `like` and say only what changes: its
  own `given` is added after the other's, `actor`, `now`, `when` and `then` replace the
  other's, and `with` changes only the inputs it names in the other's `call`. The
  compiler resolves it into a whole example before every other check, so the IR, the
  interpreter and the gates see what they saw before; E0112 for a name that is no
  example, a loop, or `with` without `like` or without a call
  ([#64](https://github.com/massimilianoenea/siclang/issues/64)).
- **Why:** the benchmark showed that examples on the edges of a rule are most of what an
  agent writes in the specification, and they differ from each other by a value: a
  copy of ten lines to change one costs output tokens and hides the difference from
  whoever reviews it.
- **Rejected:** parameterized examples (a table of values for one example), which give a
  failing row no name and no line of its own; YAML anchors, which the language forbids
  (E0002) and which cannot change one value deep in a map.

## D57 · The rule that says whether SicLang pays back, fixed before measuring (07/12/2026)
- **Choice:** the benchmark's second project (`workshop`, rules that touch each other, six
  steps) runs with Sonnet and Haiku, three runs per arm. Defects left are the hidden tests
  failing at the end of each step, summed over the steps, the median of the runs per arm and
  model. SicLang pays back if, for at least one model, the siclang arm's worst run leaves
  fewer defects than the plain arm's median; the project stops and is rethought if, for both
  models, the plain arm's median leaves no more defects than the siclang arm's; anything else
  means three more runs on the model where it is close
  ([#71](https://github.com/massimilianoenea/siclang/issues/71)).
- **Why:** the first benchmark showed SicLang costs about 2.7 times as much and gave nothing
  the tests could see, on an application Sonnet writes right without help. The price is only
  worth paying if it avoids defects; a rule written after seeing the numbers could be bent
  to fit them.
- **Rejected:** going on without a measure of the benefit; judging on cost alone, which is
  small in absolute terms for a whole application and five changes, and falls
  with the models' prices.
- **Outcome (07/12/2026):** no arm left a defect, with Haiku or with Sonnet; by this rule the
  project stops and is rethought. How is the owner's decision.

## D58 · The gate's own requests must fail, with any error (08/12/2026)
- **Choice:** when a request is wrong before the application's logic is reached (the request
  line is not a JSON object, the time, a user that is not a `User`, a name that is not an
  operation, query, entity, schedule or logic, a `seed`'s values and state before its
  transaction), `sic verify` asks the backend to fail with an error, and does not compare
  its code, detail or line. Everything from the input's shape on, and a `seed`'s
  transaction (the fields' constraints, keys and invariants), is compared as before
  ([#78](https://github.com/massimilianoenea/siclang/issues/78)).
- **Why:** in the benchmark's first builds half of the random sessions' failures were on
  these requests, which no user of the application can send: the transport, the clock and
  login stand in front of them. Each failure costs the agent a round of `sic verify`. What
  the gate guarantees is unchanged: every answer to a request a user can send, and the
  data after every request, are still the interpreter's.
- **Rejected:** accepting any applicable error on calls wrong in several ways, which would
  let two backends answer the same request differently and an incident point at another
  line; keeping the comparison strict, which spends rounds on nothing a user can reach.

## D59 · SicLang is written and read by agents, not by people (08/12/2026)
- **Choice:** the specification, the skill, its references and `sic`'s output are optimized
  for the agent that writes and reads them, even where a person would find them harder to
  read. No prose or example is kept only as documentation for people: the prose says what
  the YAML cannot (the intent of a rule), and examples are written where the gate needs them,
  as `sic verify --mutants` shows. The person talks to the agent; the canvas stays a viewer
  ([#83](https://github.com/massimilianoenea/siclang/issues/83)).
- **Why:** SicLang costs about 2.5 times writing the code directly
  ([`benchmark.md`](benchmark.md)), and most of the difference is the size of what the agent
  writes and rereads at every turn: 73% of a first build's specification were examples,
  while the random sessions alone catch more of the mutants of its rules than the examples
  do.
- **Rejected:** keeping formats a person reads (prose first, examples as acceptance tests a
  person reads): paid at every turn for a reader the owner does not expect.

## D60 · SicLang keeps its own examples; Gherkin syntax only if it costs less (11/12/2026)
- **Choice:** the examples keep SicLang's syntax, and the documentation says how SicLang
  relates to Gherkin ([#95](https://github.com/massimilianoenea/siclang/issues/95)). Gherkin syntax for the examples (given, when, then as Gherkin
  steps, with SicLang's rules giving them their meaning) is measured first ([#96](https://github.com/massimilianoenea/siclang/issues/96)): if it
  does not lower the agent's cost (D59), the code is not touched and the decision on it is
  deferred.
- **Why:** a Gherkin step means what its step definition, code the team writes, does. The
  scenarios have no meaning of their own, cannot run before the code exists and check only
  what is written: the examples alone catch about 80% of the wrong rules, with the random
  sessions of the interpreter every one ([`benchmark.md`](benchmark.md)). Gherkin's syntax is
  a standard models already know, which could save the agent a syntax to learn; whether it
  does is measured, not assumed.
- **Rejected:** Gherkin as the specification's format, with step definitions in the
  project: the meaning would go back into the code, and with it a single source.

## D61 · Examples and fixtures are written in Gherkin (11/12/2026)
- **Choice:** examples and fixtures are written only in ` ```gherkin sic ` blocks: a
  `Scenario` per example, a `Scenario` tagged `@fixture` per fixture, with a fixed set of
  steps that `sic` reads into the same examples as before
  ([#96](https://github.com/massimilianoenea/siclang/issues/96)). YAML keeps the
  declarations; an example or a fixture in YAML is an error (E0007). The steps have no step
  definitions: their meaning is SicLang's, as in D60.
- **Why:** measured on the benchmark's six steps, three runs per arm in the same round, the
  agent spent about 13% less with Gherkin examples than with YAML ones, every run below
  every YAML run, with the same tests passed; the examples take about 18% fewer tokens to
  write. The cost is a dependency (`gherkin-official`, the parser of the Cucumber project)
  and a small step grammar.
- **Rejected:** keeping YAML next to Gherkin: two ways to write the same example is one more
  thing to learn and check. `Background`, `Rule` and `Scenario Outline`: each example says
  all it needs, and a copy (`the scenario "..."`) covers the variations.

## Deferred (05/12/2026)
- Steps repeated for each element ([#26](https://github.com/massimilianoenea/siclang/issues/26)) and the gate's ports stay among the
  ideas until a project asks for them again.
