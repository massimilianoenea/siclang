# Auto-fix — v0.1 (draft)

Phase 4 closes the loop: an error in production becomes a reproducible case, attributed
to whoever must fix it. If the bug is in a fragment of free logic, the AI working on the
project rewrites it and `sic fix --check` tests it against the incident: `sic` never
calls a model. Not the specification: every change to it is decided by a person.

| Whose bug it is | How it is recognized | What `sic fix` does |
| --- | --- | --- |
| a `logic`'s fragment (the lockfile, written by the AI) | the target breaks a guarantee of the `logic`, or the fragment fails (an exception, a panic) | says which fragment to rewrite; the AI rewrites it, and `--check` locks it only if it passes the `sic lock` gate with the incident as an extra case and if the incident, replayed, no longer fails |
| the target's pack (generator or runtime) | the interpreter answers, the target fails elsewhere | writes the reproduction, a test for whoever maintains the pack |
| the specification | the interpreter fails too: the specification does not say what happens | writes the reproduction, an example to complete and add to the specification |

The autonomy rules are those of the roadmap: the AI fixes on its own only the
fragments, with a reproduced case; every change to the specification goes through a
person; a fix that does not pass the gate stays a draft, which `sic build` rejects.

## The guarantees at runtime

A `logic` is the only code that no rule of the specification describes step by step:
the AI writes it, and the `sic lock` gate tests it on generated cases. In production a
case the gate has not seen can still arrive. This is why the targets check the
`guarantees` of every `logic` on every result, as the interpreter does:

```ts
const output = await OrderForShoppingImplementation(input, load)
  .catch((e: unknown) => { throw e instanceof SpecError ? e : Object.assign(
    new SpecError("internal", "OrderForShopping failed: " + String(e), "spec/ordering.md:45"), { cause: e }); });
if (!(/* aisles_ascending */)) throw new SpecError("internal", "OrderForShopping broke its guarantee aisles_ascending", "spec/ordering.md:55");
return output;
```

A broken guarantee is an `internal` error, with the guarantee's line as `at`; a
fragment that throws an exception (TypeScript) or panics (Rust) gives an `internal`
error with the `logic`'s line. In the IR every guarantee has its line
(`logic.<L>.guarantees.<g>.at`, [ir.md](ir.md)).

The check costs as much as the guarantees: for the shopping list's, one pass over the
sorted list.

## Incidents

For every call that fails unexpectedly (`internal`), whether an operation, a query or a
scheduled task, and for every reaction that fails this way after its operation's
commit, every target's service prepares an incident: a `sic-incident/0.1` document, the
contract `sic fix` reads. It contains what is needed to redo the call, and of the data
only what the request read:

```json
{
 "incident": "sic-incident/0.1",
 "target": "rust@0.1",
 "time": "2026-12-04T09:12:44.120Z",
 "at": "spec/ordering.md:55",
 "error": "internal: OrderForShopping broke its guarantee aisles_ascending",
 "request": {"kind": "call", "name": "ShoppingRoute", "user": 1, "now": "2026-05-01T10:00:00Z",
             "input": {"list": 1}},
 "data": {"User": [...], "Household": [...], "ShoppingList": [...], "Item": [...]}
}
```

| Field | |
| --- | --- |
| `at` | the line of the specification: of the rule in the error, if there is one, otherwise of the step that was running |
| `error` | the message, with the stack trace (TypeScript) or the panic text (Rust) |
| `request` | what was asked (`call` or `schedule`, the name, the input), by whom and when: what is needed to redo it, with nothing of the transport |
| `data` | the records the request read, and only those, read again after it in a read-only transaction: as they were before, because its transaction was rolled back; in the driver's `dump` format ([driver.md](driver.md)): see below |
| `reaction` | only for a reaction that failed after its operation's commit: the name of the reaction. The operation answered, `request` is the operation's, `at` and `error` are the reaction's |

Where the incident ends up is the project's decision: the service passes it to the
`report` option ([native.md](native.md)), which the project writes (in the examples
`native/typescript/incidents.ts` and `native/rust/src/incidents.rs`) and which keeps it
where it wants (a file, a bucket, a table, the project's error tracking service) and for
as long as it wants. Without `report` no incident is prepared. If `report` fails, or the records cannot
be read, the incident is lost and the call answers anyway: logs belong to the project. If the project wants to tie
the incident to a trace, it does so in its `report`. The examples write one JSON file per incident in the `INCIDENTS_DIR` folder:
`sic fix` takes a file. Under the checks of `sic` (`SIC_DRIVER` present,
[driver.md](driver.md)) the requests are `sic`'s, and the examples keep nothing:
so `sic fix`, which replays the incident, does not write a new one.

### Which records

During a request the store notes the records it gives to the code: those read by id,
those whose existence it checks (an incoming reference, the user), those it changes or
deletes, and those a read keeps. A read that scans the candidates forgets what it read
for a candidate it then discards: in the reproduction that record is not there, and the
result does not change. The incident keeps the noted records, the request's user and,
repeatedly, the records these point to. The latter are needed when the read was done by
the database: the condition `item.list.household == input.household` on Postgres follows
the references in SQL, on memory it reads them record by record.

In the shopping list, a list's route keeps the user, their household, the list and its
items; the other households, their lists and their members stay out. If the reduced set
does not reproduce, the project can add other records to `data` in its `report` (in the
`dump` format): `sic fix` writes them all.

**Privacy.** An incident still contains personal data: that of whoever made the request
and of what it touched. It must be kept where the database's data can be kept (same
permissions, same retention): it is the project's `report` that chooses.

The incident of an operation that creates records of an `unlinkable` entity does not
name the caller (`user` is `null`) and carries no records (`data` is empty), because
those records are not linked to whoever creates them (D40). The request with its input,
the line and the error remain: `sic fix` replays it without a user and without data, and
if the error depended on those it does not reproduce.

A panic in Rust now rolls back the current transaction before answering: before, it
stayed open (memory) or hung (Postgres).

## `sic fix`

```sh
sic fix <project> <incident.json> [--cases N] [--shrink-seconds N]
sic fix <project> <incident.json> --check [--cases N]
```

1. **Reproduces.** The data becomes records written directly (the driver's `seed`), each
   after those it points to, and the request the last step. The incident's ids become
   those the target assigns, in references, inputs and the user. The steps go to the
   reference interpreter and to the target's driver, built from the project as it is
   (lockfile included), on memory. The last step must fail there too; if it does not fail, `sic fix` says so
   (`NOT REPRODUCED`) and exits with 2.
2. **Narrows.** The records not needed to make the request fail are removed, with the
   same ddmin as `sic verify` ([verify.md](verify.md)). A reference to a removed record
   points to an id that does not exist.
3. **Classifies**, from the interpreter's response and the error's line: `SPEC` if the
   interpreter fails too; `LOGIC` if the line is a guarantee's or a `logic`'s;
   otherwise `PACK`. For `LOGIC` it says which lockfile file to rewrite, where to find the
   brief (`sic lock --brief`) and the reproduction.
4. **Tests the fix**, with `--check`, after the AI has rewritten the fragment: the
   `sic lock` gate on its cases plus the incident, which must pass without errors; then
   the target is rebuilt from scratch and the incident is replayed. The fragment is
   locked only if both pass (`FIXED`); otherwise it stays a draft (`NOT FIXED`).

What it finds goes in `<project>/.sic/fix/<incident>/`:

| File | |
| --- | --- |
| `reproduction.yaml` | the narrowed reproduction, as a specification example (`given`, `when`); for `SPEC` and `PACK` it is the case a person starts from |
| `incident.json` | the incident |
| `fixed` | for `FIXED`, the changed lockfile file |

| Exit | |
| --- | --- |
| 0 | fixed (`FIXED`, with `--check`): what remains is to review the lockfile diff and release |
| 1 | found: a fragment to rewrite (`LOGIC`, or `NOT FIXED` after `--check`), or a person is needed (`SPEC`, `PACK`) |
| 2 | not reproduced, or the project does not build |

`sic fix` never touches the specification and releases nothing: the fixed lockfile is a
diff to review like any other.

## The test

`tests/check_autofix.py` (criterion 8 in [`targets.md`](targets.md#verification)), on a copy of the
shopping list, for both targets: a project program plays production, the service with
the examples' `report` (`INCIDENTS_DIR`), a household with four items and another
household with its own list, the route request that fails and writes the incident
(which must keep the first household and not the second), then `sic fix`; where needed,
the test plays the AI's part and rewrites the fragment before `sic fix --check`:

| Case | Expected |
| --- | --- |
| the fragment walks the aisles backwards | `LOGIC ... broke its guarantee aisles_ascending`; rewritten, `FIXED`, lockfile fixed |
| the same, but rewritten with the same error | `NOT FIXED`, the fragment stays a draft |
| the fragment throws an exception / panics | `LOGIC ... failed`; rewritten, `FIXED` |
| the pack's generator inserts an error in the step that calls the `logic` | `PACK`, lockfile unchanged |
| the first case, with the service on Postgres (with `SIC_DATABASE_URL`) | the same records in the incident, `FIXED` |

In every case the specification does not change and the reproduction is written.

## Limits and open work

- **Cascading deletes.** A delete notes the deleted record, not those the cascade
  reaches in the database (Rust on Postgres leaves the cascade to the foreign keys): an
  error that depends on them does not reproduce unless the project's `report` adds those
  records.
- **Errors after the commit.** If a reaction fails unexpectedly after the commit, the
  incident's data is already the data after the request.
- **Record order.** The records are written in `sic verify`'s entity order: a cycle of
  required references does not reproduce.
- **What does not reproduce.** An error that depends on the database (Postgres going
  down, a timeout) or on an external integration does not reproduce on memory: `sic fix`
  says so and touches nothing.
- **`SPEC` and `PACK`** stay with a person: the reproduction is the starting point, not
  the fix.
