# Auto-fix — v0.1 (draft)

`sic fix` takes an error that happened in production and tells whose bug it is. This page
explains the incident format, the command and what each answer means. It is for whoever
runs a backend in production and whoever writes the code that records incidents.

An error in production becomes a reproducible case, attributed to whoever must fix it. If
the bug is in the backend, which is project code ([`native.md`](native.md)), the AI working
on the project fixes it and `sic fix --check` tests the fix against the incident: `sic`
never calls a model. If the bug is in the specification, a person decides: every change to
the specification is decided by a person.

| Whose bug it is | How it is recognized | What `sic fix` does |
| --- | --- | --- |
| the code of a `logic` (`LOGIC`) | the backend breaks a guarantee of the `logic`, or the logic's code fails (an exception, a crash): the incident's line is the guarantee's or the `logic`'s | says which `logic` and why; the AI writes its code again, and `--check` accepts the fix only if the incident, replayed, no longer fails and the logic's cases meet its guarantees |
| the rest of the backend (`BACKEND`) | the interpreter answers, the backend fails elsewhere | writes the reproduction; the AI fixes the backend, and `--check` replays the incident |
| the specification (`SPEC`) | the interpreter fails too: the specification does not say what happens | writes the reproduction, an example to complete and add to the specification |

The autonomy rules are those of D21: the AI fixes on its own only the project's code,
with a reproduced case; every change to the specification goes through a person; a fix
that does not pass `--check` is not accepted.

## The guarantees at runtime

A `logic` is the only code that no rule of the specification describes step by step:
the AI writes it, and `sic verify` tests it on cases made from the IR
([`verify.md`](verify.md)). In production a case those did not cover can still arrive.
Whether the backend checks the `guarantees` of every `logic` on every result is the
project's choice; the examples do, as the interpreter does. A broken guarantee is then
an `internal` error with the guarantee's line as `at`, and a logic whose code fails is
an `internal` error with the `logic`'s line ([`runtime.md`](runtime.md#errors-and-their-line)).
In the IR every guarantee has its line (`logic.<L>.guarantees.<g>.at`,
[ir.md](ir.md)). These two lines are what `sic fix` reads to say `LOGIC`.

The check costs as much as the guarantees: for the shopping list's, one pass over the
sorted list.

## Incidents

For a call that fails unexpectedly (`internal`), whether an operation, a query or a
scheduled task, and for a reaction that fails this way after its operation's commit,
the backend may prepare an incident: a `sic-incident/0.1` document, the contract
`sic fix` reads. It contains what is needed to redo the call, and of the data only what
the request read:

```json
{
 "incident": "sic-incident/0.1",
 "target": "shopping-list/typescript",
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
| `target` | free text that names the backend, as on the driver's `ready` line |
| `at` | the line of the specification: of the rule in the error, if there is one, otherwise of the step that was running, or of the unit |
| `error` | the message, with whatever the backend knows (a stack trace) |
| `request` | what was asked (`call` or `schedule`, the name, the input), by whom and when: what is needed to redo it, with nothing of the transport |
| `data` | the records the request read, its user, and the records these point to, as they are after the failure (the transaction was rolled back, so as they were before); in the driver's `dump` format ([driver.md](driver.md)) |
| `reaction` | only for a reaction that failed after its operation's commit: the name of the reaction. The operation answered, `request` is the operation's, `at` and `error` are the reaction's |

Where the incident ends up is the project's decision: the examples write one JSON file
per incident in the `INCIDENTS_DIR` folder (`native/typescript/incidents.ts`,
`native/python/incidents.py`); another project keeps it in a bucket, a table or its
error tracking service, for as long as it wants. If keeping it fails, the incident is
lost and the call answers anyway: logs belong to the project. Under the checks of `sic`
(`SIC_DRIVER` present, [driver.md](driver.md)) the requests are `sic`'s, and the
examples keep nothing: so `sic fix`, which replays the incident, does not write a new
one.

**Which records.** The fewer, the better, as long as the failure reproduces: the
examples keep the records the request read, its user, and repeatedly the records these
point to. In the shopping list, a list's route keeps the user, their household, the
list and its items; the other households, their lists and their members stay out. If
the reduced set does not reproduce, the project can add records to `data`: `sic fix`
writes them all, and narrows them itself.

**Privacy.** An incident still contains personal data: that of whoever made the request
and of what it touched. It must be kept where the database's data can be kept (same
permissions, same retention): the project chooses.

The incident of an operation that creates records of an `unlinkable` entity does not
name the caller (`user` is `null`) and carries no records (`data` is empty), because
those records are not linked to whoever creates them (D40). The request with its input,
the line and the error remain: `sic fix` replays it without a user and without data, and
if the error depended on those it does not reproduce.

## `sic fix`

```sh
sic fix <project> <incident.json> [--driver NAME] [--cases N] [--shrink-seconds N]
sic fix <project> <incident.json> --check [--driver NAME] [--cases N]
```

1. **Reproduces.** The data becomes records written directly (the driver's `seed`), each
   after those it points to, and the request the last step. The incident's ids become
   those the backend assigns, in references, inputs and the user. The steps go to the
   reference interpreter and to the backend, built as the project is and run through one
   of its drivers (the first the manifest names, or `--driver`). The last step must
   fail there too; if it does not, `sic fix` says so (`NOT REPRODUCED`) and exits
   with 2.
2. **Narrows.** The records not needed to make the request fail are removed, with the
   same ddmin as `sic verify` ([verify.md](verify.md)). A reference to a removed record
   points to an id that does not exist.
3. **Classifies**, from the interpreter's answer and the error's line: `SPEC` if the
   interpreter fails too; `LOGIC` if the line is a guarantee's or a `logic`'s;
   otherwise `BACKEND`. It says what to fix and where the reproduction is.
4. **Tests the fix**, with `--check`, after the AI has changed the backend: the backend
   is built again from the project as it is, and the incident is replayed on a fresh
   driver, where it must answer as the interpreter does; if the incident names a
   `logic`, the logic's cases (those of `sic verify`) go through the driver's `logic`
   request and must meet its guarantees. `FIXED` only if everything passes; otherwise
   `NOT FIXED`, with the reason.

What it finds goes in `<project>/.sic/fix/<incident>/`:

| File | |
| --- | --- |
| `reproduction.yaml` | the narrowed reproduction, as a specification example (`given`, `when`); for `SPEC` it is the case a person starts from |
| `incident.json` | the incident |
| `fixed` | for `FIXED`, the name of the driver the fix passed on |

| Exit | |
| --- | --- |
| 0 | fixed (`FIXED`, with `--check`): what remains is to review the backend's diff and deploy |
| 1 | found: code to fix (`LOGIC`, `BACKEND`, or `NOT FIXED` after `--check`), or a person is needed (`SPEC`) |
| 2 | not reproduced, or the backend does not build or start |

`sic fix` never touches the specification nor the project's code, and deploys nothing:
the fix is a diff to review like any other.

## The test

`tests/check_autofix.py`, on copies of the two examples: a program of the project plays
production, its backend with the examples' incidents (`INCIDENTS_DIR`), driven line by
line; its code is broken on purpose, a request fails with `internal`, and the incident is
written. Then `sic fix`; where needed, the test plays the AI's part and fixes the code
before `sic fix --check`:

| Case | Expected |
| --- | --- |
| shopping list: `ordering.ts` walks the aisles backwards | `LOGIC ... broke its guarantee aisles_ascending`; the incident keeps the first household and not the other; fixed, `FIXED` |
| the same, written again with the same bug | `NOT FIXED`: the incident still fails |
| the same, written again with a bug the incident does not show | `NOT FIXED`: the incident passes, the logic's cases do not |
| `ordering.ts` throws | `LOGIC ... failed`; fixed, `FIXED` |
| `app.ts` throws before the step that calls the `logic` | `BACKEND`; fixed, `FIXED` |
| meeting rooms: `app.py` fails while confirming a booking | `BACKEND`; fixed, `FIXED` |

In every case the specification does not change and the reproduction is written.

## Limits and open work

- **Cascading deletes.** If the backend notes only the deleted record, not those the
  cascade reaches, an error that depends on them does not reproduce unless the incident
  carries those records.
- **Errors after the commit.** If a reaction fails unexpectedly after the commit, the
  incident's data is already the data after the request.
- **Record order.** The records are written in `sic verify`'s entity order: a cycle of
  required references does not reproduce.
- **What does not reproduce.** An error that depends on the store in production (a
  database going down, a timeout), on concurrency or on an external integration does not
  reproduce on a driver: `sic fix` says so and touches nothing.
- **`SPEC`** stays with a person: the reproduction is the starting point, not the fix.
