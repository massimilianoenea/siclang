"""The migrations of the database between versions of the spec (docs/migrations.md).

On a copy of the shopping list, the spec changes four times, and sic migrate writes a
migration for each:

  0001 init      the schema of the spec, from nothing
  0002 v2        a required field with a default (Household.color), an optional one
                 (Item.note), a new entity (Tag, pointing to ShoppingList)
  0003 v3        a field renamed (Household.color -> colour), an entity renamed (Tag ->
                 Label), an optional field made required with a default (Item.note)
  0004 v4        an entity dropped (Label)

Checks:

- what the spec cannot say stops sic migrate with its code: a field or an entity gone
  without a rename or a drop (E0521); and, on the migration alone, a required field
  without a default (E0520: the spec allows one when every create sets it), a type that
  does not convert (E0522), a value of the states gone (E0523); sic build warns
  while a migration is due (W0524), sic migrate --check exits 1;
- on Postgres, the four migrations applied one by one, with records written between
  them, keep the records (the default and the renames land where they should) and end
  in the same catalog as the schema of the last spec written from nothing: tables,
  columns, types, nullability, defaults, constraints, indexes, triggers, functions;
- the builds carry the migrations in the formats of established tools, and applying
  them is the project's deploy: in TypeScript drizzle-kit migrate applies ./drizzle to an
  empty database, once, and reaches that same catalog; in Rust migrations/V<n>__<name>.sql
  (refinery's and Flyway's names) applied in order reach it too; the project's servers
  (its own entry points and transports, in native/) do not migrate, and answer requests
  on the migrated database.

Usage: uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python
       --with 'psycopg[binary]' python tests/check_migrations.py
(needs node, npm, a Rust toolchain, and Docker or SIC_DATABASE_URL)
"""
from __future__ import annotations

import json
import hashlib
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
# one cargo target dir per checkout: every build names its binary "driver"
ROOT_KEY = hashlib.sha256(str(ROOT).encode()).hexdigest()[:8]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "targets" / "postgres"))
from database import database_url  # noqa: E402

import migrate  # noqa: E402

UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
RUST = next(iter(sorted((Path.home() / ".rustup" / "toolchains").glob("stable-*/bin"))), Path.home() / ".cargo" / "bin")
ENV = {**os.environ, "PATH": f"{RUST}:{Path.home() / '.cargo' / 'bin'}:{os.environ['PATH']}",
       "CARGO_TARGET_DIR": str(Path(tempfile.gettempdir()) / f"sic-cargo-target-migrations-{ROOT_KEY}")}
ENV.pop("SIC_DATABASE_URL", None)
SIC = [UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python",
       "python", str(ROOT / "tools" / "sic.py")]

# who makes a request, for the check: the email in a header
AUTH_TS = """export async function authenticate(request: Request): Promise<{ email: string } | null> {
  const email = request.headers.get("x-email");
  return email === null ? null : { email };
}
"""
AUTH_RS = """use crate::runtime::Res;
use crate::service::Identity;
use axum::http::HeaderMap;

pub fn authenticate(headers: &HeaderMap) -> Res<Option<Identity>> {
    Ok(headers.get("x-email").and_then(|v| v.to_str().ok()).map(|e| Identity::Email(e.to_string())))
}
"""
# the shopping list's server in Rust, as a project would write it: the meeting rooms'
# transport (serve.rs) on its service, on DATABASE_URL
SERVER_RS = """use shopping_list::*;

fn main() {
    // a connection per call; a project would lend them from its pool (PgStore::lent)
    let url = std::env::var("DATABASE_URL").ok();
    let memory = Memory::default();
    let database = move || -> Res<Box<dyn Store>> {
        match &url {
            Some(url) => Ok(Box::new(PgStore::connect(url)?)),
            None => memory.store(),
        }
    };
    let service = calls::start(service::Options::default(), database, Integrations::unbound()).expect("the service");
    let port = std::env::var("PORT").ok().and_then(|p| p.parse().ok()).unwrap_or(8080);
    println!("listening on {}", serve::serve(service.clone(), port).expect("the transport"));
    SCHEDULES
    loop {
        std::thread::park();
    }
}
"""


def rust_server(project: Path, schedules: bool = False) -> None:
    """native/rust for the shopping list: a login by header, the meeting rooms' transport
    (and scheduler), and an entry point."""
    rust, rooms = project / "native" / "rust", ROOT / "examples" / "meeting-rooms" / "native" / "rust"
    (rust / "src" / "bin").mkdir(parents=True, exist_ok=True)
    (rust / "src" / "authenticate.rs").write_text(AUTH_RS, encoding="utf-8")
    shutil.copy(rooms / "src" / "serve.rs", rust / "src" / "serve.rs")
    if schedules:
        shutil.copy(rooms / "src" / "schedules.rs", rust / "src" / "schedules.rs")
    start = "schedules::start_schedules(service.clone());" if schedules else ""
    (rust / "src" / "bin" / "server.rs").write_text(SERVER_RS.replace("SCHEDULES", start), encoding="utf-8")
    crates = ("axum", "tokio") + (("cron", "chrono") if schedules else ())
    deps = [line for line in (rooms / "Cargo.toml").read_text(encoding="utf-8").splitlines() if line.startswith(crates)]
    (rust / "Cargo.toml").write_text("\n".join(["[dependencies]", *deps, "", "[[bin]]", 'name = "server"',
                                               'path = "src/bin/server.rs"', ""]), encoding="utf-8")

TAG = """
## Tags

```yaml sic
entity: Tag
fields:
  name: Text
  list: { type: ShoppingList, on_delete: cascade }
```
"""


def sh(cmd, cwd=None, timeout=1800) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=ENV, capture_output=True, text=True, timeout=timeout)


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, (path, old)
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def with_db(url: str, name: str) -> str:
    return re.sub(r"/[^/?]*(\?|$)", f"/{name}\\1", url, count=1)


def fresh(url: str, name: str) -> str:
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        c.execute(f'CREATE DATABASE "{name}"')
    return with_db(url, name)


def catalog(url: str) -> dict:
    """The public schema as data, without the names Postgres chooses for indexes."""
    with psycopg.connect(url) as c:
        q = lambda sql: [tuple(r) for r in c.execute(sql).fetchall()]  # noqa: E731
        return {
            "columns": sorted(q("""SELECT table_name, column_name, data_type, udt_name, is_nullable, column_default
                                   FROM information_schema.columns WHERE table_schema = 'public'
                                   AND table_name <> 'refinery_schema_history'""")),
            "constraints": sorted(q("""SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid)
                                       FROM pg_constraint WHERE connamespace = 'public'::regnamespace
                                       AND conrelid::regclass::text <> 'refinery_schema_history'""")),
            "indexes": sorted(re.sub(r"INDEX \S+ ON", "INDEX ON", r[1]) for r in q(
                """SELECT tablename, indexdef FROM pg_indexes WHERE schemaname = 'public'
                   AND tablename <> 'refinery_schema_history'""")),
            "triggers": sorted(q("""SELECT tgrelid::regclass::text, tgname FROM pg_trigger
                                    WHERE NOT tgisinternal""")),
            "functions": sorted(q("""SELECT proname, prosrc FROM pg_proc
                                     WHERE pronamespace = 'public'::regnamespace""")),
            "sequences": sorted(q("SELECT sequence_name FROM information_schema.sequences WHERE sequence_schema = 'public'")),
        }


def differences(a: dict, b: dict) -> str:
    out = []
    for k in a:
        if a[k] != b[k]:
            out.append(f"{k}: only migrated {sorted(set(a[k]) - set(b[k]))[:4]}; only new {sorted(set(b[k]) - set(a[k]))[:4]}")
    return "; ".join(out)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(port: int, path: str, body: dict, email: str | None) -> tuple[int, object]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(), method="POST",
                                 headers={"content-type": "application/json", **({"x-email": email} if email else {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def serve(cmd: list[str], cwd: Path | None, url: str) -> tuple[subprocess.Popen, int]:
    port = free_port()
    env = {**ENV, "DATABASE_URL": url, "PORT": str(port)}
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in p.stdout:
        if "listening on" in line:
            return p, port
    p.wait()
    raise RuntimeError(f"{' '.join(cmd)} did not start")


def stop(p: subprocess.Popen) -> str:
    p.terminate()
    try:
        out, _ = p.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()
        out, _ = p.communicate()
    return out or ""


def main() -> int:
    url = database_url()
    if url is None:
        print("SKIP: no SIC_DATABASE_URL and no Docker")
        return 0
    work = Path(tempfile.mkdtemp(prefix="sic-migrations-"))
    results: list[tuple[str, bool, str]] = []

    def expect(what: str, ok: bool, detail: str = "") -> None:
        results.append((what, ok, detail))
        print(("OK  " if ok else "NO  ") + what + (f" | {detail[-900:]}" if detail and not ok else ""), flush=True)

    project = work / "shop"
    shutil.copytree(ROOT / "examples" / "shopping-list", project, ignore=shutil.ignore_patterns(".sic", "node_modules", "ui"))
    edit(project / "project.yaml", "ui: ui", "")
    (project / "native" / "typescript" / "authenticate.ts").write_text(AUTH_TS, encoding="utf-8")
    rust_server(project)
    households, lists = project / "spec" / "households.md", project / "spec" / "lists.md"

    def migrate_(*args: str) -> subprocess.CompletedProcess:
        return sh([*SIC, "migrate", str(project), *args])

    # 0001: from nothing
    r = migrate_("--name", "init")
    expect("0001: the schema from nothing", r.returncode == 0 and (project / "migrations" / "0001_init.sql").exists(),
           r.stdout + r.stderr)
    edit(households, "## The household\n", "## The household\n\nA line of prose that moves the entity.\n")
    r = migrate_("--check")
    expect("a line of prose above an entity is no change of the schema",
           r.returncode == 0 and "nothing to migrate" in r.stdout, r.stdout + r.stderr)

    # 0002
    edit(households, "  members: many<User>\n", "  members: many<User>\n  color: { type: Text, default: green }\n")
    edit(lists, "  bought_at: Timestamp?\n", "  bought_at: Timestamp?\n  note: Text?\n")
    lists.write_text(lists.read_text(encoding="utf-8") + TAG, encoding="utf-8")
    r = sh([*SIC, "build", str(project), "typescript"])
    expect("sic build warns while a migration is due (W0524)", r.returncode == 0 and "W0524" in r.stdout, r.stdout + r.stderr)
    r = migrate_("--check")
    expect("sic migrate --check: exit 1 when one is due", r.returncode == 1 and "W0524" in r.stdout, r.stdout + r.stderr)
    r = migrate_("--name", "v2")
    sql2 = (project / "migrations" / "0002_v2.sql").read_text(encoding="utf-8") if r.returncode == 0 else ""
    expect("0002: a default for the records there, an optional field, a new entity",
           "ADD COLUMN \"color\" text NOT NULL DEFAULT 'green'" in sql2 and 'ADD COLUMN "note" text;' in sql2
           and 'CREATE TABLE "tag"' in sql2 and '"tag_list_fkey"' in sql2, r.stdout + r.stderr + sql2)

    # the decisions the spec cannot take
    edit(households, "  color: { type: Text, default: green }\n", "  colour: { type: Text, default: green }\n")
    r = migrate_("--name", "v3")
    out = r.stdout + r.stderr
    expect("a field gone without a decision stops sic migrate (E0521)",
           r.returncode == 1 and "E0521 the field Household.color" in out and "rename Household.color=<new name>" in out
           and not (project / "migrations" / "0003_v3.sql").exists(), out)
    old = json.loads((project / "migrations" / "schema.json").read_text(encoding="utf-8"))
    # a required field without a default: the spec allows it when every create sets it
    budget = json.loads(json.dumps(old))
    home = next(t for t in budget["tables"] if t["entity"] == "Household")
    home["columns"].append({"name": "budget", "storage": "int", "optional": False, "scalar": "Integer"})
    note = next(c for t in budget["tables"] if t["entity"] == "Item" for c in t["columns"] if c["name"] == "note")
    note["optional"] = False
    _, problems = migrate.migration(old, budget)
    expect("a required field without a default (E0520), new or once optional, stops it",
           any(p.startswith("E0520 the field Household.budget is required") for p in problems)
           and any(p.startswith("E0520 the field Item.note becomes required") for p in problems), str(problems))
    retyped = json.loads(json.dumps(old))
    item = next(t for t in retyped["tables"] if t["entity"] == "Item")
    next(c for c in item["columns"] if c["name"] == "name")["scalar"] = "Integer"
    next(c for c in item["columns"] if c["name"] == "state")["values"] = ["to_buy"]
    _, problems = migrate.migration(old, retyped)
    expect("a type that does not convert (E0522) and a value of the states gone (E0523) stop it",
           any(p.startswith("E0522 the field Item.name changes from Text to Integer") for p in problems)
           and any(p.startswith("E0523 the value bought of Item.state") for p in problems), str(problems))
    renamed_state = json.loads(json.dumps(old))
    item = next(t for t in renamed_state["tables"] if t["entity"] == "Item")
    next(c for c in item["columns"] if c["name"] == "state")["values"] = ["to_buy", "taken"]
    statements, problems = migrate.migration(old, renamed_state, {"rename": {"Item.state.bought": "taken"}})
    expect("a value renamed moves the records that have it",
           not problems and "UPDATE \"item\" SET \"state\" = 'taken' WHERE \"state\" = 'bought';" in statements,
           str(problems) + "\n".join(statements))

    # 0003
    edit(lists, "entity: Tag\n", "entity: Label\n")
    edit(lists, "  note: Text?\n", "  note: { type: Text, default: plain }\n")
    r = migrate_("--name", "v3", "--rename", "Household.color=colour", "--rename", "Tag=Label")
    sql3 = (project / "migrations" / "0003_v3.sql").read_text(encoding="utf-8") if r.returncode == 0 else ""
    expect("0003: a field and an entity renamed, an optional field made required",
           'RENAME COLUMN "color" TO "colour"' in sql3 and 'ALTER TABLE "tag" RENAME TO "label"' in sql3
           and "SET \"note\" = 'plain' WHERE \"note\" IS NULL" in sql3, r.stdout + r.stderr + sql3)

    # 0004
    lists.write_text(lists.read_text(encoding="utf-8").split("\n## Tags\n")[0] + "\n", encoding="utf-8")
    r = migrate_("--name", "v4")
    expect("an entity gone without a decision stops sic migrate (E0521)", r.returncode == 1 and "E0521 the entity Label" in r.stdout,
           r.stdout + r.stderr)
    r = migrate_("--name", "v4", "--drop", "Label")
    sql4 = (project / "migrations" / "0004_v4.sql").read_text(encoding="utf-8") if r.returncode == 0 else ""
    expect("0004: an entity dropped", 'DROP TABLE "label";' in sql4, r.stdout + r.stderr + sql4)
    r = migrate_()
    expect("then nothing to migrate", r.returncode == 0 and "nothing to migrate" in r.stdout, r.stdout + r.stderr)

    # on Postgres, one by one, with records between them
    steps = sorted((project / "migrations").glob("*.sql"))
    db = fresh(url, "sic_migrations_steps")
    with psycopg.connect(db, autocommit=True) as c:
        c.execute(steps[0].read_text(encoding="utf-8"))
        anna = c.execute("INSERT INTO \"user\" (email) VALUES ('anna@example.com') RETURNING id").fetchone()[0]
        home = c.execute("INSERT INTO household (name, members) VALUES ('Home', %s) RETURNING id", ([anna],)).fetchone()[0]
        groceries = c.execute("INSERT INTO shopping_list (name, household) VALUES ('Groceries', %s) RETURNING id", (home,)).fetchone()[0]
        c.execute("INSERT INTO item (list, name, quantity, state) VALUES (%s, 'milk', 1, 'to_buy')", (groceries,))
        c.execute(steps[1].read_text(encoding="utf-8"))
        c.execute("INSERT INTO tag (name, list) VALUES ('fresh', %s)", (groceries,))
        c.execute("INSERT INTO item (list, name, quantity, state, note) VALUES (%s, 'bread', 2, 'to_buy', 'wholemeal')", (groceries,))
        after2 = c.execute("SELECT color FROM household").fetchall()
        c.execute(steps[2].read_text(encoding="utf-8"))
        after3 = (c.execute("SELECT colour FROM household").fetchall(), c.execute("SELECT name FROM label").fetchall(),
                  c.execute("SELECT name, note FROM item ORDER BY name").fetchall())
        c.execute(steps[3].read_text(encoding="utf-8"))
    expect("the records stay: the default for those there, the renames, the required field filled",
           after2 == [("green",)] and after3 == ([("green",)], [("fresh",)], [("bread", "wholemeal"), ("milk", "plain")]),
           f"{after2} {after3}")
    r = sh([*SIC, "build", str(project), "rust"])
    schema = (project / ".sic" / "build" / "rust" / "schema.sql").read_text(encoding="utf-8")
    new = fresh(url, "sic_migrations_new")
    with psycopg.connect(new, autocommit=True) as c:
        c.execute(schema)
    want = catalog(new)
    got = catalog(db)
    expect("migrated one by one, the catalog of the last spec's schema from nothing", got == want, differences(got, want))

    # the TypeScript build: ./drizzle as drizzle-kit migrate reads it, applied by the
    # project's deploy (here the test), then the server answers on the migrated database
    r = sh([*SIC, "build", str(project), "typescript"])
    ts = project / ".sic" / "build" / "typescript"
    cached = ROOT / "examples" / "shopping-list" / ".sic" / "build" / "typescript" / "node_modules"
    if (cached / "jose").exists() and not (ts / "node_modules").exists():
        (ts / "node_modules").symlink_to(cached)
    elif not (ts / "node_modules").exists():
        sh(["npm", "install", "--no-audit", "--no-fund", "--silent"], cwd=ts)
    db_ts = fresh(url, "sic_migrations_ts")
    kit = [str(ts / "node_modules" / ".bin" / "drizzle-kit"), "migrate"]
    first = subprocess.run(kit, cwd=ts, env={**ENV, "DATABASE_URL": db_ts}, capture_output=True, text=True)
    again = subprocess.run(kit, cwd=ts, env={**ENV, "DATABASE_URL": db_ts}, capture_output=True, text=True)
    with psycopg.connect(db_ts) as c:
        applied = c.execute("SELECT count(*) FROM drizzle.__drizzle_migrations").fetchone()[0]
    got = catalog(db_ts)
    expect("TypeScript: drizzle-kit migrate applies ./drizzle, once, to the catalog of the last spec",
           first.returncode == 0 and again.returncode == 0 and got == want and applied == 4,
           f"{differences(got, want)} applied={applied} {first.stdout[-300:]} {first.stderr[-300:]}")
    try:
        p, port = serve(["node", "main.ts"], ts, db_ts)
        with psycopg.connect(db_ts, autocommit=True) as c:
            c.execute("INSERT INTO \"user\" (email) VALUES ('anna@example.com')")
        made = call(port, "/operations/CreateHousehold", {"name": "Home"}, "anna@example.com")
        mine = call(port, "/queries/MyLists", {}, "anna@example.com")
        log = stop(p)
        expect("TypeScript: the project's server answers on the migrated database, and does not migrate it itself",
               made[0] == 200 and mine[0] == 200 and catalog(db_ts) == want, f"{made} {mine} {log[-500:]}")
    except RuntimeError as e:
        expect("TypeScript: the project's server answers on the migrated database, and does not migrate it itself",
               False, str(e))

    # the Rust build: migrations/V<n>__<name>.sql, the names refinery and Flyway read;
    # applied in order here, as any of those tools would
    sh([*SIC, "build", str(project), "rust"])
    rs = project / ".sic" / "build" / "rust"
    files = sorted((rs / "migrations").glob("V*__*.sql"), key=lambda f: int(f.name[1:].split("__")[0]))
    db_rs = fresh(url, "sic_migrations_rs")
    with psycopg.connect(db_rs, autocommit=True) as c:
        for f in files:
            c.execute(f.read_text(encoding="utf-8"))
    got = catalog(db_rs)
    expect("Rust: migrations/ holds V1..V4, which applied in order reach the catalog of the last spec",
           [f.name.split("__")[0] for f in files] == ["V1", "V2", "V3", "V4"] and got == want, differences(got, want))
    r = sh(["cargo", "build", "--quiet", "--features", "postgres", "--bin", "server"], cwd=rs)
    expect("Rust: the server builds without a migration library", r.returncode == 0 and "refinery" not in
           (rs / "Cargo.toml").read_text(encoding="utf-8"), r.stderr)
    try:
        server = str(Path(ENV["CARGO_TARGET_DIR"]) / "debug" / "server")
        p, port = serve([server], None, db_rs)
        with psycopg.connect(db_rs, autocommit=True) as c:
            c.execute("INSERT INTO \"user\" (email) VALUES ('anna@example.com')")
        made = call(port, "/operations/CreateHousehold", {"name": "Home"}, "anna@example.com")
        mine = call(port, "/queries/MyLists", {}, "anna@example.com")
        log = stop(p)
        expect("Rust: the project's server answers on the migrated database",
               made[0] == 200 and mine[0] == 200, f"{made} {mine} {log[-500:]}")
    except RuntimeError as e:
        expect("Rust: the project's server answers on the migrated database", False, str(e))

    with psycopg.connect(url, autocommit=True) as c:
        for name in ("sic_migrations_steps", "sic_migrations_new", "sic_migrations_ts", "sic_migrations_rs"):
            c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    shutil.rmtree(work, ignore_errors=True)
    wrong = sum(not ok for _, ok, _ in results)
    print(f"\n{len(results) - wrong} of {len(results)} as expected")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
