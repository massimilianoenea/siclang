"""The schedules of a spec, and the hook the project's scheduler uses (docs/native.md).

SicLang does not run schedules: it says when they run (a cron expression and a time
zone) and how to run one now (`run`), and the project picks the scheduler. Checks:

- the compiler allows only what cron says exactly (E0271): n minutes dividing the hour,
  n hours dividing the day, a day, a week, a time of day only for days and weeks; and a
  timezone of the tz database (E0272);
- each allowed `every`/`at` becomes the cron expression that says it;
- the shopping list's own TypeScript server (its native/typescript/main.ts, with
  croner in schedules.ts), and a Rust server of the project's with the meeting rooms'
  cron crate (native/rust/src/schedules.rs), started on Postgres with a schedule every
  minute, run it within the minute through the hook (Service.schedule).

Usage: uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python
       --with 'psycopg[binary]' python tests/check_schedules.py   (--compiler: no servers)
(needs node, npm, a Rust toolchain, and Docker or SIC_DATABASE_URL)
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tools"))

import check_migrations as M  # noqa: E402
import sic_ir  # noqa: E402

# (unit, n, at) -> the cron expression
CRON = [
    (("minute", 1, None), "* * * * *"), (("minute", 15, None), "*/15 * * * *"), (("minute", 30, None), "*/30 * * * *"),
    (("hour", 1, None), "0 * * * *"), (("hour", 6, None), "0 */6 * * *"),
    (("day", 1, None), "0 0 * * *"), (("day", 1, "03:00"), "0 3 * * *"), (("day", 1, "23:45"), "45 23 * * *"),
    (("week", 1, None), "0 0 * * 1"), (("week", 1, "09:30"), "30 9 * * 1"),
]
REFUSED = [("every: 7 minutes", "every 7 minutes"), ("every: 5 hours", "every 5 hours"),
           ("every: 2 days", "every 2 days"), ("every: 2 weeks", "every 2 weeks"),
           ('every: 15 minutes\nat: "03:00"', "a time of day on minutes"), ('every: day\nat: "25:00"', "25:00")]


def check(project: Path) -> str:
    r = M.sh([*M.SIC, "check", str(project)])
    return r.stdout + r.stderr


def main() -> int:
    results: list[tuple[str, bool]] = []

    def expect(what: str, ok: bool, detail: str = "") -> None:
        results.append((what, ok))
        print(("OK  " if ok else "NO  ") + what + (f" | {detail[-900:]}" if detail and not ok else ""), flush=True)

    wrong = [(args, want, sic_ir.cron(args[1], args[0], args[2])) for args, want in CRON
             if sic_ir.cron(args[1], args[0], args[2]) != want]
    expect(f"{len(CRON)} forms of every/at become the cron expression that says them", not wrong, str(wrong))

    work = Path(tempfile.mkdtemp(prefix="sic-schedules-"))
    project = work / "shop"
    shutil.copytree(ROOT / "examples" / "shopping-list", project, ignore=shutil.ignore_patterns(".sic", "node_modules", "ui"))
    M.edit(project / "project.yaml", "ui: ui", "")
    lists = project / "spec" / "lists.md"
    every = 'every: day\nat: "03:00"'
    for text, what in REFUSED:
        M.edit(lists, every, text)
        out = check(project)
        expect(f"{what} is E0271", "E0271" in out, out)
        every = text
    M.edit(lists, every, "every: minute")
    M.edit(project / "project.yaml", "timezone: Europe/Rome", "timezone: Mars/Olympus")
    out = check(project)
    expect("a time zone the tz database does not know is E0272", "E0272" in out and "project.yaml" in out, out)
    M.edit(project / "project.yaml", "timezone: Mars/Olympus", "timezone: Europe/Rome")
    out = check(project)
    expect("every minute, in Europe/Rome: no error", "0 errors" in out, out)

    if "--compiler" not in sys.argv:
        servers(project, expect)
    failed = [w for w, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


def servers(project: Path, expect) -> None:
    url = M.database_url()
    if url is None:
        print("SKIP the servers: no SIC_DATABASE_URL and no Docker")
        return
    # who makes a request: an email in a header; the Rust scheduler: the meeting rooms'
    (project / "native" / "typescript" / "authenticate.ts").write_text(M.AUTH_TS, encoding="utf-8")
    M.rust_server(project, schedules=True)
    # every minute, the bought items go
    M.edit(project / "spec" / "lists.md", "item.bought_at < now - days(7)", "item.bought_at < now")
    for target in ("typescript", "rust"):
        r = M.sh([*M.SIC, "build", str(project), target])
        if r.returncode != 0:
            expect(f"{target}: builds", False, r.stdout + r.stderr)
            return
    ts = project / ".sic" / "build" / "typescript"
    M.sh(["npm", "install", "--no-audit", "--no-fund", "--silent"], cwd=ts)
    rs = project / ".sic" / "build" / "rust"
    r = M.sh(["cargo", "build", "--quiet", "--features", "postgres", "--bin", "server"], cwd=rs)
    if r.returncode != 0:
        expect("Rust: the server builds with the project's scheduler", False, r.stderr)
        return
    server = str(Path(M.ENV["CARGO_TARGET_DIR"]) / "debug" / "server")
    schema = (rs / "schema.sql").read_text(encoding="utf-8")

    import psycopg  # noqa: PLC0415

    runs = {}
    for target, cmd, cwd in (("TypeScript", ["node", "main.ts"], ts), ("Rust", [server], None)):
        db = M.fresh(url, f"sic_schedules_{target.lower()}")
        with psycopg.connect(db, autocommit=True) as c:
            c.execute(schema)
            c.execute("INSERT INTO \"user\" (email) VALUES ('anna@example.com')")
        p, port = M.serve(cmd, cwd, db)
        me = "anna@example.com"
        home = M.call(port, "/operations/CreateHousehold", {"name": "Home"}, me)
        shop = M.call(port, "/operations/CreateShoppingList", {"name": "Groceries", "household": home[1]["id"]}, me)
        item = M.call(port, "/operations/AddItem", {"list": shop[1]["id"], "name": "bread"}, me)
        bought = M.call(port, "/operations/MarkBought", {"item": item[1]["id"]}, me)
        runs[target] = {"p": p, "db": db, "made": time.time(), "steps": [home, shop, item, bought]}

    def items(db: str) -> int:
        with psycopg.connect(db) as c:
            return c.execute("SELECT count(*) FROM item").fetchone()[0]

    deadline = max(r["made"] for r in runs.values()) // 60 * 60 + 60 + 15
    while time.time() < deadline and any(items(r["db"]) for r in runs.values()):
        time.sleep(1)
    for target, r in runs.items():
        left = items(r["db"])
        log = M.stop(r["p"])
        steps = all(s[0] in (200, 204) for s in r["steps"])
        expect(f"{target}: the project's scheduler runs the schedule through the hook, within the minute",
               steps and left == 0, f"{r['steps']} items left: {left} {log[-700:]}")


if __name__ == "__main__":
    sys.exit(main())
