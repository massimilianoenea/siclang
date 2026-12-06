# Target packs — v0.1 (draft)

A target pack turns the IR ([`ir.md`](ir.md)) into the code of a stack. Each one has:

- a **generator** (`targets/<name>/generate.py`), deterministic: the same IR, the same
  lockfile and the same pack version give the same files, byte for byte;
- a hand-written **runtime** (`targets/<name>/runtime/`), which the generated code uses
  and which depends on no project;
- a **contract for free logic** (`targets/<name>/logic.md`), which tells the AI working
  on the project what a fragment in that language looks like.

In the repository the packs are in `targets/`; whoever uses `sic` downloads them when the
manifest names them, as `sic-pack-<name>` packages pinned in the lockfile
([`distribution.md`](distribution.md)).

The official packs are `typescript` and `rust`: the same backend, in two languages.
Another language needs only another pack, which goes through the same gates, and neither
`sic` nor the specification changes ([what a pack declares to
`sic`](#what-a-pack-declares-to-sic)). Each pack has side-by-side versions, each with its own toolchain (`typescript@0.2` is TypeScript 7),
and the manifest says which one builds the project; a project moves to another one with
`sic upgrade` ([`upgrade.md`](upgrade.md)). The manifest also chooses the database and,
where needed, the library that talks to it. Not the transport: how the application is
reached is project code ([`native.md`](native.md)).

```yaml
targets:
  app: typescript@0.2
  database: postgres@0.1
  orm: drizzle@0.1
  also: rust@0.1     # one more target
```

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py build examples/shopping-list typescript
```

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py build examples/shopping-list rust
```

The code ends up in `<project>/.sic/build/<target>/`: it is not versioned and not
modified. The build carries the database migrations (`migrations/`, written by
`sic migrate`) in the format that established tools read; applying them is part of the
project's deploy ([`migrations.md`](migrations.md)). The
project code (the transport, the login, the startup, the wiring of the integrations) is in
`<project>/native/<target>/`, and `build` copies it next to the generated code
([`native.md`](native.md)).

## What is generated

| | TypeScript | Rust |
| --- | --- | --- |
| Types, entities, validators, constraints | `model.ts` | `src/model.rs` |
| Rules, transitions, operations, reactions, scheduled tasks | `app.ts` | `src/app.rs` |
| Free logic, from the lockfile | `logic/<Name>.ts` | `src/logic/<name>.rs` |
| The specification's examples as tests | `examples.test.ts` (`node --test`) | `tests/examples.rs` (`cargo test`) |
| The tables (with `database: postgres@0.1`) | `schema.ts` (Drizzle) and `drizzle.config.ts` | `schema.sql` |
| The store on Postgres | `drizzle.ts` (runtime) | `src/pg.rs` (feature `postgres`) |
| The service: calls by name with JSON values ([`driver.md`](driver.md)) | `calls.ts`, `service.ts` (runtime) | `src/calls.rs`, `src/service.rs` (runtime) |
| The driver through which `sic` checks the service | `driver.ts`, `drive.ts` (runtime) | `src/bin/driver.rs` |
| The units the project can observe ([`observability.md`](observability.md)) | `observe.ts` (runtime) | `src/observe.rs` (runtime) |
| The source map: from every generated line to the line of the specification | `sic.map.json` | `sic.map.json` |
| Dependencies | `drizzle-orm` and `pg` with Postgres; for development `drizzle-kit`, `typescript` | `serde_json`; `postgres` with the `postgres` feature |

Without `database` the pack generates only the in-memory store. No pack generates a
server, an entry point or a login, and none depends on a telemetry library: the
transport, the startup and the observation belong to the project ([`native.md`](native.md)).

Every generated function starts with the line of the specification it comes from, and
every operation lists its errors. Every step has its line too, and writes it before it
runs, for any unexpected error that comes out of it: `sic build` collects these lines in
`sic.map.json`, and `sic explain` uses the map to translate a stack trace or a panic into
lines of the specification ([`observability.md`](observability.md)):

```rust
// spec/lists.md:88: operation AddItem
// errors: conflict, forbidden, invalid_input, not_found
pub fn add_item(app: &mut App, ctx: &Ctx, raw: AddItemInput) -> Res<ItemId> {
```

### How the two packs translate the same things

| Concept | TypeScript | Rust |
| --- | --- | --- |
| Reference to a record | `Id<"Item">`, a branded number | `ItemId(i64)` |
| Text with `case: insensitive` | `string`, compared with `eq(a, b, true)` | `CiText`, with case-insensitive `==` and `Ord` |
| Value that may be missing | `T \| null`, with `!` where the compiler proved it is there | `Option<T>`, with `expect` where the compiler proved it is there |
| Instants and durations | milliseconds in a `number` | `Timestamp(i64)`, `Duration(i64)` |
| States | union of strings | `enum ItemState` |
| Reads | `async`; on Postgres, Drizzle's query builder | synchronous (an asynchronous transport calls them outside its event loop, as its library prescribes for blocking code); on Postgres, SQL with the `postgres` crate |
| Dates | text `YYYY-MM-DD`, checked on input (`day`); `date(t)` with `Intl.DateTimeFormat` in the project's time zone | `String`, checked on input (`day`); `date(t)` with the `jiff` crate, added to `Cargo.toml` only if the specification uses `date()` |
| Errors | `throw new SpecError(code)` | `Err(SpecError::new(code))` |
| Transaction | `store.transaction(body)`: in memory a copy, on Postgres `serializable` | `begin`, `commit`, `rollback` on the store |

Ids are opaque: the contract only asks that they be integers, unique per entity, and
that they do not change. How to number them is the pack's choice: these two use a single
counter for all entities (on Postgres the `sic_id` sequence), like the interpreter, but
another pack could use one per table or a database identity. `sic verify` compares up to
a correspondence between the interpreter's ids and the target's
([`verify.md`](verify.md)). For an `unlinkable` entity (D40) the two packs take 52 random
bits, an integer that JSON holds exactly: on Postgres the column's `DEFAULT`, in memory
`crypto.getRandomValues` (TypeScript) and the standard library's randomly keyed hasher
(Rust).

## The database: a neutral layer, one library per language

A read in the specification (`all: Item`, `where`, `order_by`) becomes a query, but the
decision about *what* to ask the database and what to leave to the app is made only
once, in `targets/postgres/plan.py`, and each library writes it in its own way:

```text
IR ──► plan.py ──► neutral plan ──┬─► sql.py      SQL text (Rust, tests)
                                  └─► drizzle.py  Drizzle query builder (TypeScript)
```

The plan says, for every read:

- which conditions of the `where` the database evaluates and which stay with the app
  (those that use macros or lists in JSON, for example), evaluated on the rows the
  database keeps;
- which values are parameters computed by the app (`input.list`, `now - days(7)`), and of
  what type;
- how texts are compared (code point order, `lower()` where the type is
  `case: insensitive`), where missing values go (last, first if descending), how ties are
  broken (by id).

The same choices apply to `unique` constraints and to invariants, checked at the end of
every transaction that writes an entity they read (`reads` in the IR). The keys of every
`unique` without `where` have an index, and lists of ids (`many<...>`) a GIN index;
they are not unique indexes, because the specification checks constraints at the end of
the transaction and not at every statement.

What the database cannot evaluate, the app evaluates, on the records it reads: `sic build`
says so for every read and every constraint (`warning: W0525`, [`migrations.md`](migrations.md)).
Inside a transaction the Postgres stores do not ask twice for the same record, and they
load in a single query the records a read must look at and those an input list names
(`prefetch`); a deletion, which also changes other rows, starts over.

The Drizzle rendering uses Drizzle's helpers where they exist (`eq`, `and`, `or`, `lt`,
`isNull`, `inArray`, `asc`, `desc`, `count`), and a value compared with a column passes
as it is, encoded by the column. The forms Drizzle does not have
(`IS NOT DISTINCT FROM`, `COLLATE "C"`, `lower()`, struct fields in `jsonb`,
intervals) are small `sql` templates in the `drizzle.ts` runtime. A generated read:

```ts
const r0 = alias(S.item, "r0");
return db.select({ id: r0.id }).from(r0)
  .where(orm.and(orm.eq(r0.list, p1), orm.eq(r0.state, "to_buy")))
  .orderBy(orm.asc(D.codePoints(D.lower(r0.name))), orm.asc(r0.id));
```

The store (`Store` in `runtime.ts`) does not know the library: it receives
`run(db, params)` functions written with the library and runs them in the current
transaction. The schema is `schema.ts` (pg-core); the migrations are the project's
([`migrations.md`](migrations.md)), in `drizzle/` for `drizzle-kit migrate`; in tests,
every example runs in its own Postgres schema, created with `sic`'s DDL (`DDL` in
`schema.ts`, the same as the migrations). Deletions
follow `on_delete` in the app, like the in-memory store; the foreign keys say the same
thing, so the database rejects whatever the app might get wrong. In
`schema.sql` the foreign keys are added with `ALTER TABLE` after all the tables, so the
order of the entities does not matter and two entities can point to each other.

Another TypeScript library (Prisma, Kysely) is another renderer of the same plans, with
its own runtime: `orm: prisma@0.1` in the manifest. Rust writes SQL today; a pack like
`seaorm@0.1` would be one more renderer.

### What the database pack declares to `sic`

The database is a pack too, and `sic` does not know which one it has in front of it: it
reads it from its `pack.py` (Postgres's is `targets/postgres/pack.py`).

| Name | What it says |
|---|---|
| `NAME` | the name under which `sic verify` refers to the store (`typescript/postgres`) |
| `URLS` | the URL prefixes the drivers accept in `SIC_DATABASE_URL` (`postgres://`) |
| `SEQUENCE` | whether ids come from a sequence, which does not go back with a failed transaction: the interpreter that `sic verify` compares against numbers them the same way |
| `MIGRATE` | the `sic migrate` module (`migrate.py`), or `None` if the pack does not write migrations |
| `notes(ir)` | optional: what `sic build` says about this database (for Postgres, the reads the app evaluates, W0525) |

`sic verify` tests the database when `SIC_DATABASE_URL` is a URL the pack accepts, says
`SKIP` when the variable is missing, and fails when the URL belongs to another database;
`sic migrate` says when the pack does not write migrations (`tests/check_pack.py` tests
this with a fake database pack).

## The lockfile and `sic lock`

Free logic is written by the AI working on the project, like the specification and the
code in `native/`: `sic` never calls a model. The fragment is in
`<project>/sic.lock/<target>/<Name>.<ext>`, one file per fragment, and it is versioned.
`sic lock` checks it and, if it passes its gate, writes its header:

```text
// sic-lock logic=OrderForShopping target=rust@0.1 spec=sha256:e16045405dd3a0e8 body=0c7b5e0b1d2f3a4c contract=logic@0.1
```

`spec` is the hash of the signature, `requires` and guarantees of the `logic`; `body` is
the hash of the fragment's text, so a fragment changed after the gate does not pass as
checked. `build` uses only locked fragments:

| Code | When |
| --- | --- |
| E0501 | The fragment is not locked for this version of the `logic` (a guarantee changed) or has not passed the gate yet |
| E0502 | The fragment for that target is missing |
| E0503 | The fragment was written for another version of the pack: `sic upgrade` ([`upgrade.md`](upgrade.md)) |
| E0504 | The fragment changed after its gate passed |

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py lock examples/shopping-list --brief OrderForShopping --target rust
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py lock examples/shopping-list
```

`--brief` prints what the AI needs to write it: the `logic@0.1` work contract
(`tools/prompts/logic.md`), the target's contract, the signature and the declarations of
the types the logic touches, and the text of the specification (the module of the
`logic` and those of its types). Then `sic lock` takes every unlocked fragment (new,
changed or from an earlier specification), in every target (`--target`, `--logic` to
narrow it; `--check` the locked ones too):

1. the **gate** generates cases with the reference interpreter (records and inputs that
   respect `requires` and the constraints, with long lists and texts in upper and lower
   case) and writes them as examples of the specification: every guarantee becomes an
   `expect`, with `input.<p>` replaced by the values of the case;
2. the target pack compiles these examples with the whole application and the fragment,
   as it compiles those of the specification, and runs them;
3. if it passes, the fragment is locked; if it does not compile, or if a guarantee does
   not hold, `sic lock` prints the errors or the failing cases, with the result the
   guarantees allow, and the fragment stays a draft that `build` rejects. The AI rewrites
   it and tries again.

## Verification

The exit criteria of phases 1, 2, 3, 4 and 6, measured by `tests/check_targets.py` and,
where a criterion names one, by a check of its own; `tests/run_all.py` runs them all:

1. two builds of every target give the same bytes;
2. the TypeScript passes `tsc` in strict mode;
3. the examples pass in TypeScript and in Rust, in memory and on Postgres;
4. reads give what the interpreter gives, on random data: their SQL
   (`tests/check_sql.py`) and the TypeScript app's queries with Drizzle, plus cascading
   deletions (`tests/check_drizzle.py`); the probes in
   `tests/sql/probes.md` test the forms the examples do not touch;
5. the behavior changes in `tests/check_mutations.py` are noticed by both targets:
   either an example fails, or `build` stops with E0501 because the change touches the
   guarantees of the free logic;
6. the verification gate, `sic verify` ([`verify.md`](verify.md)), passes on the shopping
   list with the probes and on [`examples/meeting-rooms`](https://github.com/massimilianoenea/siclang/tree/main/examples/meeting-rooms): the
   examples and hundreds of random requests, valid and broken, to which the drivers of
   the two targets, in memory and on Postgres, respond like the interpreter, with the same
   errors raised by the same rules;
7. an unexpected error leads to the specification (`tests/check_telemetry.py`): an
   exception in TypeScript and a panic in Rust, injected into a step, are traced back to
   that step with `sic explain`, and in the observer the project gives the service
   (`observe`);
8. an error in production fixes itself if it is in generated code
   (`tests/check_autofix.py`, [`autofix.md`](autofix.md)): a free logic fragment that
   breaks a guarantee or fails writes an incident with only the records it read (also
   with the service on Postgres); `sic fix` reproduces and attributes it, and the
   rewritten fragment passes `sic fix --check`, which does not lock one that is still
   wrong; a bug in the pack is recognized and left to a person;
9. a major version of the toolchain is adopted by regenerating (`tests/check_upgrade.py`,
   [`upgrade.md`](upgrade.md)): `sic upgrade` takes a project to `typescript@0.2`
   (TypeScript 7) through the gates; a fragment that no longer compiles stops with its
   brief and, once rewritten, passes, while a badly rewritten fragment or a bug in the new
   version leave the project as it was.

```bash
python3 tests/run_all.py --only check_targets check_sql check_drizzle check_telemetry check_autofix check_upgrade
```

Without Docker or `SIC_DATABASE_URL` the Postgres checks are skipped, and it says so.

## What a pack declares to `sic`

`sic` does not know which pack it has in front of it: how to compile a build, how to run
the specification's examples, how to start the driver and how to test the free logic
fragments is said by the pack, in its `generate.py`. A third-party pack in another
language thus goes through the same gates as the two official ones, without `sic`
changing (`tests/check_pack.py` tests this with a pack whose driver is the interpreter).

Besides `generate(ir, fragments)`, a pack defines:

| Name | What it says |
|---|---|
| `NEEDS` | the programs it needs, with a line that says what to install (`{"cargo": "a Rust toolchain"}`); `sic` stops early if they are missing |
| `KEEP` | what stays in the build folder between two builds (`node_modules`, `target`, the package lockfiles) |
| `CHECKED` | what the build checks besides compiling, for the `sic verify` line (`"tsc --strict"`) |
| `tool_env(env)` | optional: the environment its commands run in (for example the `PATH` with the toolchain) |
| `compile(b)` | compiles the build with the driver and the examples: `None`, or the compiler's errors |
| `examples(b, env)` | runs the specification's examples: `(True, "29 examples")` or `(False, the output)` |
| `driver(b)` | the command that starts the driver (`sic-driver@0.1`, [`driver.md`](driver.md)) and its folder |
| `gate(b)` | the `sic lock` cases on the fragments: `{"compiles", "passed", "failures", "output"}` |

`b` is the build that `sic` passes to the pack: `b.dir` (the folder), `b.env` (the
environment), `b.ir`, `b.project`, `b.sh(cmd, env=None, timeout=900)` to run a command in
the folder, and `b.errors(tool, output, again, blocks)` to map the compiler's errors to
the lines of the specification and of the fragments.

The database pack is looked up like the others: the folder the manifest declares in
`packs:`, then `targets/<name>` in the repository, then next to the downloaded official
app pack.

The Rust pack keeps the driver binary in its own folder inside `CARGO_TARGET_DIR`
(`sic-drivers/<build>/driver`): with a Cargo folder shared between projects, the
`driver` compiled last is not always the one of the project being verified.

## Known limitations

- The `crud` operations compile in both targets, but no example uses them (the store's
  deletions are tested by `check_drizzle.py`).
- The gate cannot yet write an input of struct or Timestamp type as an expression:
  for those `logic` blocks `sic lock` says so and stops.
- `on_failure: { return: ... }` is not supported.
