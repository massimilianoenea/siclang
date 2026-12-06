# Project code: `native/`

The specification says what the application does. What it does not say, and what is
needed to put it into operation, is project code: how it is reached from outside (HTTP,
WebSocket, a queue), who makes a request (the login), how the external services of the
integrations are reached, when the scheduled tasks start, where incidents and telemetry
end up, how the process starts. The AI writes it, like the specification and the screens,
with the libraries chosen for that project, and it lives in `native/<target>/`.

```text
examples/shopping-list/
  project.yaml
  spec/
  ui/
  native/
    typescript/
      package.json        # the project's dependencies and start script
      main.ts             # startup: the store, the service, the transport, the scheduler
      serve.ts            # the transport: HTTP with Hono
      authenticate.ts     # who makes the request: an OIDC token, with jose
      integrations.ts     # ProductLocator: the catalog service
      schedules.ts        # the scheduled tasks, with croner
      incidents.ts        # where incidents end up: one JSON file each
      tracing.ts          # spans, with the OpenTelemetry API
      native.test.ts      # the tests of this code
```

`sic build` copies `native/<target>/` into the build, at the same paths, next to the
generated code, and never writes into `native/`. It copies every file byte for byte
(images, fonts, certificates and `.npmrc` included) except local secrets (`.env*`),
dependencies and tool builds (`node_modules/`, `target/`) and, if the project is in a git
repository, what git ignores (`.gitignore`, asked of `git check-ignore`). The target's compiler checks everything
together (`tsc --strict`, `cargo build`), and the project's tests run with those of the
specification (`node --test`, `cargo test`).

## What the pack generates, what the project writes

The pack generates the application as a **service without a transport** ([`driver.md`](driver.md)):
the operations, queries, permissions and scheduled tasks, called by name with JSON
values. It also generates the driver through which `sic` checks it. It generates no
server, no entry point, no login: the project writes them with the pieces the pack gives it.

| | TypeScript | Rust |
| --- | --- | --- |
| The service | `createService(app, { report, observe })` (`calls.ts`) | `calls::start(Options { report, observe }, database, integrations)` (`src/calls.rs`) |
| The application | `new App(store, integrations)` (`app.ts`) | for every call, from the service; in tests `App::new()`, `App::with(store, integrations)` (`src/app.rs`) |
| The store | `DrizzleStore.connect(url or pool, tables, references, onError)`, with a node-postgres pool configured by the project and the function that receives the pool's errors (without it, they go to stderr and the process stays up); or `new DrizzleStore(db, ...)` with any Drizzle database for Postgres created by the project (node-postgres, postgres.js, Neon, PGlite) | the database, which gives a store to every call: `Memory::default()`, or a closure `Fn() -> Res<Box<dyn Store>>` that returns `PgStore::lent(connection)` with a connection from the project's pool (r2d2, deadpool…), `PgStore::from_client(client)` or `PgStore::connect(url)` |
| The integrations | the `Integrations` type in `model.ts` | the `Integrations` struct in `src/app.rs` |
| The scheduled tasks | `service.schedules` (name, cron, time zone) and `service.schedule(name)` | `service.schedules` and `service.schedule(name, None)` |
| The incidents | the `report(incident)` option | `Options::report` |
| The observation | the `observe` option ([`observability.md`](observability.md)) | `Options::observe` |
| The reactions | the `dispatch(run)` option | `Options::dispatch` |
| Who calls | `{ user, now }`: nobody, the id of a `User`, or `{ email }` | `Who { user, now, context }` |
| The end | `service.close()` | `service.stop()`, or `service.stop_within(Some(duration))`, which returns `false` if calls are still running when the time runs out |

The service responds with the value or with the error, with its code and the line of the
specification. Calls run concurrently, each in its own serializable transaction; one
that the database abandons for another that touched the same data responds `retry`
without having written anything ([`driver.md`](driver.md)). The project decides
everything else: how requests arrive, how many at once, the pool and its size, whether
and when to retry a `retry`, who the user is, which status codes, what to show of an
error, how many instances, how it stops.

## The `serve` and `session` hooks

The generated code calls only two files of `native/` by name. The first is the transport,
if the project wants the screens gate to run on its server
([`screens.md`](screens.md)). If it exists, the generated driver imports it and starts it
on its own service when `sic` asks it to (`{"serve": {"port": n}}`).

| Target | File | What it exports |
| --- | --- | --- |
| TypeScript | `serve.ts` | `serve(service: Service<App>, options: { port: number }): Promise<string>`: the address it listens on |
| Rust | `src/serve.rs` | `pub fn serve(service: Service, port: u16) -> Result<String, String>`: the address; the transport runs on its own threads |

The transport uses the same service as the real startup: the driver gives it a new store
and pins the user and the time of every call (`pin`), so the screens run whatever the
project's login says. Without `serve` the screens gate has no server to run on, and it
says so.

The second, optional, is needed when the project's login stops a request before the
service (a 401 from the transport, a user interface that redirects to the sign-in page
without a session): given the user of an example, it says what the browser needs to be
that user. The gate asks for it for the actor of every example
(`{"session": {"user": record}}`, the `User` record or `null`) and puts it in the
browser before opening the screen. How a session is made (a token signed with a test
key, a server cookie, a `localStorage` entry) is decided by the project with its login
library: SicLang asks only for the result, and the login is not removed under the gate.

| Target | File | What it exports |
| --- | --- | --- |
| TypeScript | `session.ts` | `session(service: Service<App>, user: Record<string, unknown> \| null): Promise<Session>` (`Session` from `drive.ts`) |
| Rust | `src/session.rs` | `pub fn session(service: &Service, user: Value) -> Result<Value, String>` |

The session is `{"headers": {...}, "cookies": [{"name", "value", "url"?}], "storage": {...}}`,
every part optional: the headers go on every browser request, the cookies on the user
interface's address (or on the one they name), the entries in `localStorage` before the
page's scripts.

## The project's tables

Project code can have its own tables in the same database (the sessions of a login
library, for example). `sic migrate` manages only the specification's schema
([`migrations.md`](migrations.md)) and does not touch the other tables: the project
creates and migrates those, with the tool it chooses, with names that do not clash with
those of the entities.

## The other pieces, in the examples

The project's entry point wires everything else; the file names are choices of the
examples, not rules.

**The login** answers the question "who is the user of this request?" for the project's
transport: nobody, the id of a `User`, or the email the login library verified. The
specification knows a user by their `email`, which is unique, and the service looks up
the `User` with that email; an email that no `User` has is `unauthenticated`.
Who creates the `User` rows is the project's decision: the login on first sign-in, or an
admin command, writing them with the service's `seed`. An operation of the
specification does not create them (E0216). The
real login (OIDC, sessions, cookies) uses an established library: `jose` in the shopping
list, `jsonwebtoken` in the meeting rooms. The rules on who can get in ("only
@company.com emails") are instead in the specification, where the examples test them.

**The integrations** connect those the specification declares to the real services: an
object with an implementation for each one, of the type the generated code defines,
passed to the `App`. The specification says what happens when the service does not
respond (`on_failure`); the project code calls the service. Without integrations every
call fails and `on_failure` decides: that is how the driver and the interpreter run.

**The scheduled tasks**: the service says *when* (for each one the name, a cron
expression `minute hour day month day-of-week` and the manifest's time zone) and runs
them when asked. The *how* belongs to the project: `croner` in the shopping list, the
`cron` crate with `chrono-tz` in the meeting rooms; elsewhere pg-boss, system cron, a
Kubernetes CronJob that calls a project command, or nothing. With several instances it is
the chosen scheduler that says who runs them.

**The incidents**: the `report` option receives the incident of every call that fails
unexpectedly, a `sic-incident/0.1` document with the call, the line of the specification
and the records read, and keeps it where the project chooses: a file, a bucket, a table,
the error tracking service. `sic fix` reads one ([`autofix.md`](autofix.md)). Without
`report` the incident is not prepared. It also receives the incident of a reaction that
fails unexpectedly after the commit of its operation, which does respond instead (the
`reaction` field). In Rust it runs on the call's thread before the call responds: a slow
`report` holds it up, and it should hand the work to another thread.

**The reactions**: by default, the reactions of a call run after its commit and before it
responds, each in its own transaction. The specification only says that they come after
the operation, in the order of the events: when to start them belongs to the project. The
`dispatch` option receives the reactions of every transaction as a job to run once, and
the project runs it when it wants: in its own queue, on another thread, after the
response. A reaction that fails unexpectedly still produces its incident.
The driver never uses it: `sic verify` compares the data after every request.

**The observation**: the `observe` option sees every unit of the specification that runs
([`observability.md`](observability.md)). The examples make spans out of them with the
OpenTelemetry API; another project could write logs, count, or watch nothing.

**The startup**: `main.ts` (the `start` script in `package.json`) and `src/bin/server.rs` (a
`[[bin]]` in `Cargo.toml`) read `DATABASE_URL` and `PORT`, create the store and the
service with the options, start the transport and the scheduler, and stop on SIGINT or
SIGTERM. Another project adds TLS, CORS, limits, more processes, its own pool, another
listener: it is its own code.

Any other file in `native/` is free: project modules, tests, configuration.
In Rust a file `src/<name>.rs` (or `src/<name>/mod.rs`) becomes a module of the crate.

## The rules

- **A file in `native/` cannot have the path of a generated file** (`E0510`): the
  generated code is the specification's, and it changes only with it.
- **The manifests are merged**: what `native/typescript/package.json` and
  `native/rust/Cargo.toml` add goes into the generated ones: dependencies of every kind,
  scripts, features with new names, profiles, binaries, `[patch]`, any table or key the
  pack does not write. A version the pack pins, or a script of the pack, the project can
  change: the build reports it (`warning: E0511`) and the gates decide
  (`tsc`, the tests, `sic verify`). In `[package]` the project writes what it wants
  (`edition`, `rust-version`, `description`, `license`...) except `name`. The pack keeps
  the package's name and type and its features (`error: E0511`).
- Without `native/` the build is the service and the driver, with no way to reach them
  from outside: `sic verify` and `sic test` work all the same.

## The examples

- [`examples/shopping-list/native/typescript`](https://github.com/massimilianoenea/siclang/tree/main/examples/shopping-list/native/typescript):
  HTTP with Hono, login with a token signed by the identity provider (the keys from
  `AUTH_JWKS_URL`), ProductLocator with `fetch` to `PRODUCT_LOCATOR_URL`, croner,
  incidents in files, spans with OpenTelemetry, and their tests.
- [`examples/meeting-rooms/native/rust`](https://github.com/massimilianoenea/siclang/tree/main/examples/meeting-rooms/native/rust): HTTP with
  axum and tokio, login with an ES256 token (the key from `AUTH_PUBLIC_KEY`) and its
  test, which goes through `service::identify`, the same function the service uses; cron,
  the incidents, the spans.

## The test

[`tests/check_native.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_native.py), on copies of the two examples: the build
copies the project code (an image byte for byte) and the driver wires `serve` only if it is there; the dependencies are
added to the pack's, and a version pinned by the pack becomes the project's
with a warning; without `native/` nothing changes; `E0510` stops the build, and so does
`E0511` on `[package]` or on a pack feature; the project's entry point compiles;
`tsc --strict`, `node --test` and `cargo test` pass, and an email given by the login leads
to its `User` (an unknown email is `unauthenticated`).
