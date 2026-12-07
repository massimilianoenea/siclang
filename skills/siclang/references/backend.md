# Writing the backend

Full reference: the project code, runtime, driver and verify pages of the site
(`docs/native.md`, `docs/runtime.md`, `docs/driver.md`, `docs/verify.md`).

## What you write

In `native/<target>/`, in the project's language, with libraries the project chooses (ask the
person when the choice is theirs: language, database, hosting). The usual split:

- **the runtime**: the language's semantics (values, checks, errors and their lines,
  transactions), read from the IR. It knows nothing of the domain. Written once per project;
  SicLang ships none.
- **the application**: what each operation, query, reaction, scheduled task and `logic` does,
  on top of the runtime.
- **the stores**: where records are kept (memory, SQLite, Postgres...).
- **the driver**: a program that speaks `sic-driver@0.1` (JSON lines) on a new, empty store;
  one per store the project wants verified.
- the rest, which `sic` does not run: transport, login, scheduler, startup, integrations,
  incidents. They are covered by the project's own tests.

The manifest says how to build and start it:

```yaml
backend:
  build: npm ci --prefix native/typescript --no-audit --no-fund   # optional
  drivers:
    memory: node native/typescript/driver.ts
    sqlite: node native/typescript/driver.ts --store sqlite
```

## Starting one without reading everything

The two examples in the siclang repository are complete backends:
`examples/meeting-rooms/native/python` and `examples/shopping-list/native/typescript`. Their
runtime, stores and driver know nothing of their domain. When the project's language is one
of theirs, and the person has not chosen otherwise, start from them:

- **copy, do not read**, the parts that know no domain: in Python
  `cp <siclang>/examples/meeting-rooms/native/python/{siclang_rt,stores,driver,incidents}.py
  native/python/` (TypeScript: `runtime.ts`, `stores.ts`, `driver.ts`, `incidents.ts` and
  `package.json`). They are the project's code from then on: change them only when a test
  says so, and then read only the part it names (`grep -n`, `sed -n`).
- **read only the domain part**, the first screen of `app.py` (or `app.ts`): it shows how an
  operation is written on the runtime. Write the project's own `app.py` the same way.
- the transport (`server.py`), login and the rest are the project's choice: write them as the
  person asked, not as the example does.

Do not read `.sic/ir.json`, nor the example's runtime you copied: this file and the error
messages say what you need. When you need a documentation page, read the parts you need in one
command, not one `grep` per turn. Keep the IR out of git (`.sic/` is generated).

## Rules that are easy to get wrong

`sic verify` catches all of these, but only after you wrote them. Get them right first.

- **Never write a spec line by hand.** Every `at` comes from the IR (`SIC_IR`), found by
  meaning: a `require` by its error name, a field by its name, a transition by its name.
- **Follow the order of the steps.** Checks run in the order the specification writes them.
  Moving a check where it looks natural changes which error a request wrong in two ways
  gets: this is the most common failure in random sessions.
- **Follow the order of the checks of a call**: shape of the whole input, then each input in
  declared order (default, constraints, records), then the permission, then the steps, then
  `unique` keys and invariants at the end of the transaction. So a request from someone not
  allowed, with a title too long, answers `invalid_input` at the title's line, not
  `forbidden`.
- **Every call is a transaction**: all or nothing, events included. Reactions run after the
  commit, each in its own transaction, and never change the answer.
- **Text**: `trim` removes exactly Python's `str.strip()` white space (not JavaScript's
  `trim`); length and order are by code points, not UTF-16 units; `case: insensitive`
  compares lower case (`str.lower()`, not case folding).
- **Integer**: ±(2^53 − 1); exact arithmetic, checked only when written, returned or
  emitted; `/` truncates toward zero, `%` takes the dividend's sign.
- **Timestamp**: exactly `YYYY-MM-DDTHH:MM:SS[.f{1,3}]Z`; refuse what a lenient parser accepts
  (`Date.parse`, offsets, lower-case `z`). Output always with three digits of milliseconds.
  `now` is fixed for the whole call.
- **Order**: `order_by` puts missing values last, ascending or `desc` (tell the database:
  `NULLS LAST`); equal keys keep creation order.
- **Ids** are the backend's own (unique per entity, stable; random for an `unlinkable`
  entity). Accept an id written as `3.0`.
- An expression that can fail is evaluated only when the interpreter would: per record, left
  to right, inside a `where`.
- **Errors**: the code and the line must be the interpreter's; `detail` is free. An
  unexpected error is `internal`, and `sic verify` accepts none.

## The verify loop

Run the checks in one command, and read only what fails:

```bash
sic check <project> && sic test <project> && sic verify <project>
sic verify <project> --driver memory --sessions 1 --steps 100   # faster, while iterating
sic verify <project> --seed 7                                    # other random sessions
```

1. Fix the **examples** first: each failure names the example and its line.
2. Then the **semantics** cases: they target the runtime; the message shows the request,
   the interpreter's answer and yours.
3. Then the **random sessions**: read the shrunk sequence, find which rule's edge it hits
   (often an off-by-one on a comparison or two checks in another order), fix the backend.
   If the sequence is printed as an example, consider adding it to the specification as a
   regression example (ask the person: examples are part of the specification).
4. Finish with the default run (all drivers, 3 sessions). Only then is the backend done.
5. For a new rule, check that the gate can see it: `sic verify <project> --mutants` changes
   each rule of the specification a little (`<` for `<=`, a check dropped, a permission
   loosened) and lists the changes no phase catches, with their lines. Each is a rule that
   needs an example on its edge, unless no request can see the change (then say why).

If the interpreter itself does something the person did not want, the backend is not the
problem: the specification is. Stop and tell them.
