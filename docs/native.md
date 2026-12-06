# Project code: `native/`

This page says what a project writes besides the specification and the screens: the backend
and everything around it. It is for whoever builds or reviews a project's code.

The specification says what the application does. Everything that makes it run is project
code (D52). The AI writes it, like the specification and the screens, in the language and
with the libraries chosen for that project. It lives in `native/<target>/`, where `<target>`
is a name the project chooses (`typescript`, `python`).

```mermaid
flowchart LR
    SIC["sic"] -- "SIC_IR" --> DR["driver"]
    SIC -- "requests, one JSON line each" --> DR
    DR --> RT["runtime<br/>(the language's semantics)"]
    RT --> APP["application<br/>(what each operation does)"]
    APP --> ST[("stores")]
    MAIN["main: startup"] --> TR["transport<br/>and login"]
    TR --> APP
    MAIN --> SC["scheduler"]
    SC --> APP
```

```text
examples/shopping-list/
  project.yaml            # backend: the build and the drivers
  spec/
  ui/
  native/
    typescript/
      package.json        # the project's dependencies and start script
      runtime.ts          # the language's semantics, read from the IR (runtime.md)
      app.ts              # what each operation, query, reaction, schedule and logic does
      ordering.ts         # the logic OrderForShopping
      stores.ts           # where the records are kept: memory, SQLite with node:sqlite
      driver.ts           # sic-driver@0.1, for sic
      main.ts             # startup: the store, the service, the transport, the scheduler
      serve.ts            # the transport: HTTP with Hono
      authenticate.ts     # who makes the request: an OIDC token, with jose
      integrations.ts     # ProductLocator: the catalog service
      schedules.ts        # the scheduled tasks, with croner
      incidents.ts        # where incidents end up: one JSON file each
      native.test.ts      # the tests of this code
```

SicLang generates nothing, copies nothing and never writes into `native/`. `sic` knows the
backend only through the manifest: the command that builds it and the commands that start its
drivers ([`driver.md`](driver.md#the-backend-in-projectyaml)). It checks it only through those
drivers ([`verify.md`](verify.md)). Files, names, language and libraries are the project's.

## The backend

What it contains is the project's choice. The examples split it this way; another project may
not:

- **the runtime of the language's semantics**: types and constraints, the error model with
  the line of every rule read from the IR, the order of the checks, transactions, `unique`
  keys and invariants, reads and their order. It follows [`runtime.md`](runtime.md) and knows
  nothing of the project's domain. SicLang ships none: the AI writes it once per project, in
  the project's language;
- **the application**: what each operation, query, reaction and scheduled task does, and the
  code of each `logic`, written from the specification on top of the runtime. No line of the
  specification is written by hand: every `at` comes from the IR;
- **the stores**: where the records are kept. The examples use memory or a SQLite file;
  another project chooses Postgres, a key-value store, files;
- **the driver**: a program that puts the backend behind `sic-driver@0.1` on a new store, one
  per store the project wants verified.

When the specification changes, the AI changes the backend, and `sic verify` says whether it
still does what the specification says.

## The `serve` and `session` hooks

Two requests of the driver are for the screens gate ([`screens.md`](screens.md)). The project
answers them with its own code.

**`serve`** starts the project's transport on the same backend the driver runs, on the port
`sic` gives, and answers with the address it listens on. The driver pins the user and time of
every call (`pin`), so the screens run on the project's real server whatever its login says.
A driver that answers `no_such_call` has no transport, and the gate says so.

**`session`** is optional. It is needed when the project's login stops a request before the
backend (a 401 from the transport, a UI that redirects to the sign-in page when there is no
session). Given the user of an example, it says what the browser needs to be that user.

- The gate asks for it for the actor of every example (`{"session": {"user": record}}`, the
  `User` record or `null`) and puts the result in the browser before opening the screen.
- How a session is made (a token signed with a test key, a server cookie, a `localStorage`
  entry) is decided by the project with its login library. SicLang asks only for the result;
  the login is not removed under the gate.
- A driver without it answers `no_such_call`.

The session is `{"headers": {...}, "cookies": [{"name", "value", "url"?}], "storage": {...}}`,
every part optional. The headers go on every browser request, the cookies on the UI's address
(or the one they name), the entries into `localStorage` before the page's scripts.

| Example | `serve` | `session` |
| --- | --- | --- |
| The shopping list | `serve.ts`, imported by `driver.ts` | none: its login lets the pinned actor through |
| The meeting rooms | `serve.py` | `session.py`: a bearer token for the user's email, signed with the login's key |

## The other pieces, in the examples

The project's entry point wires everything else. File names are choices of the examples, not
rules.

- **The login** answers "who is the user of this request?" for the project's transport:
  nobody, a `User`, or the email the login library verified. The specification knows a user
  by their `email`, which is unique. The backend looks up the `User` with that email; an
  email no `User` has is `unauthenticated`. Who creates `User` rows is the project's decision
  (the login on first sign-in, or an admin command); an operation of the specification does
  not (E0216). The examples use established libraries: `jose` (OIDC) in the shopping list;
  in the meeting rooms, the standard library only, an HS256 token checked with `hmac`. The
  rules on who can get in ("only @company.com emails") are in the specification instead,
  where the examples test them.
- **The integrations** connect those the specification declares to the real services. The
  specification says what happens when a service does not answer (`on_failure`); the project
  code calls the service and decides how long to wait. Without a binding every call fails and
  `on_failure` decides: this is how the drivers and the interpreter run.
- **The scheduled tasks**: the IR says *when* (for each one a cron expression `minute hour
  day month day-of-week` and the manifest's time zone). The backend runs a task by name. The
  *how* is the project's: `croner` in the shopping list, a thread per task with `zoneinfo` in
  the meeting rooms; elsewhere pg-boss, system cron, a Kubernetes CronJob that calls a project
  command. With several instances, the chosen scheduler says who runs them.
- **The incidents**: when a call fails unexpectedly, the backend may prepare a
  `sic-incident/0.1` document with the call, the line of the specification and the records
  read, and keep it where the project chooses: a file, a bucket, a table, an error tracking
  service. `sic fix` reads one ([`autofix.md`](autofix.md)). The examples write one JSON file
  each in `INCIDENTS_DIR`, and keep nothing under `sic` (`SIC_DRIVER`).
- **The reactions** run after the commit of their operation, each in its own transaction
  ([`runtime.md`](runtime.md#reactions)). When to start them (before answering, on a queue,
  on another thread) is the project's choice. Under the driver they have run when the call
  answers.
- **Observation**: spans, metrics and logs, with the library the project chooses, or nothing.
  The backend knows the name and line of every unit it runs, from the IR, and can put them
  where it wants.
- **The startup**: `main.ts` (`npm start`) and `server.py` read `DATABASE_PATH`, `PORT` and
  the IR, create the store and the service, start the transport and the scheduler, and stop on
  SIGINT or SIGTERM. In production the IR comes from `sic ir`, run by the deploy
  ([`driver.md`](driver.md#in-production)). TLS, CORS, limits, more processes, a pool, another
  listener: another project's own code.

## The examples

- [`examples/shopping-list/native/typescript`](https://github.com/massimilianoenea/siclang/tree/main/examples/shopping-list/native/typescript):
  TypeScript on Node, run with type stripping. HTTP with Hono; login with a token signed by
  the identity provider (keys from `AUTH_JWKS_URL`, with jose); ProductLocator with `fetch` to
  `PRODUCT_LOCATOR_URL`; croner; records in memory or SQLite (`node:sqlite`); incidents in
  files; its tests (`node --test`).
- [`examples/meeting-rooms/native/python`](https://github.com/massimilianoenea/siclang/tree/main/examples/meeting-rooms/native/python):
  Python 3, standard library only. HTTP with `http.server`; login with an HS256 token
  (`AUTH_SECRET`, checked with `hmac`); a scheduler thread per task; records in memory or
  SQLite (`sqlite3`); incidents in files; its tests (`python3 -m unittest`).

`sic verify` tests what the specification says, through the drivers. The project's own tests
cover what the drivers do not run: the login, the scheduler's clock, the stores across
restarts, the integrations' bindings.

## The test

[`tests/check_backend.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_backend.py)
checks `sic verify` on project-declared drivers. It passes on the examples' specifications and
on a small project of its own (also with calls run together in another serial order or given
up with `retry`, and with text ids). It fails, with the right message, on a rule removed, a
guarantee broken, a wrong line, lost updates in calls run together, a command that cannot be
split, a build that fails and a driver that does not start.
