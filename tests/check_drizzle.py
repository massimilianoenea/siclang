"""Differential test of the drizzle@0.1 pack: the queries of the TypeScript app on
Postgres, through Drizzle, against the reference interpreter, on random data.

The project is the shopping-list example plus tests/sql/probes.md, whose queries try the
forms of where and order_by the examples do not touch. For each trial, random records
go into the interpreter and, with the same ids, into a new Postgres schema made from the
generated schema.ts; then every query of the project is called on both, with the same
random inputs, user and time. The results (ids, in order, or the error) must be equal.

Unlike tests/check_sql.py, which checks the plans' SQL text read by read, this runs the
generated app as it is: the Drizzle query, the conditions left to the app, the fallback
when a parameter cannot be computed, the order.

Then, in each trial, one random record of each entity is deleted, each in its own
transaction, on both: the outcome (done, or the error, such as restricted) and then
every table, row by row, must be equal. This checks the store's cascades, clears and
the removal of ids from many<...> fields.

The trials run twice: on node-postgres, the pool the pack's connect makes, and on
postgres.js, a Drizzle database the project could make instead.

Usage: python3 tests/check_drizzle.py   (needs uv, node, npm, and Docker or
SIC_DATABASE_URL)
"""
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPS = ["ruamel.yaml", "jsonschema", "cel-python"]

try:
    import ruamel.yaml  # noqa: F401
except ImportError:
    uv = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
    args = [uv, "run", "--no-project"] + [x for d in DEPS for x in ("--with", d)] + ["python", __file__]
    os.execv(uv, args + sys.argv[1:])

sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "targets" / "postgres"))
sys.path.insert(0, str(ROOT / "tests"))
import sic  # noqa: E402
import sic_run as run  # noqa: E402
from database import database_url  # noqa: E402
from plan import Model  # noqa: E402
from random_data import inputs, load_ir, populate, project, to_json  # noqa: E402

TRIALS = 60

HARNESS = """\
// Written by tests/check_drizzle.py: runs the trials of a JSON file on the app.
import { readFileSync } from "node:fs";
import { sql } from "drizzle-orm";
import * as A from "./app.ts";
import * as D from "./drizzle.ts";
import * as M from "./model.ts";
import * as S from "./schema.ts";
import { SpecError, transaction } from "./runtime.ts";

const job = JSON.parse(readFileSync(process.argv[2], "utf8"));
const url = process.env.SIC_DATABASE_URL!;
let schemas = 0;

/** A store on a new schema: the pack's (node-postgres), or one on postgres.js. */
async function open(): Promise<D.DrizzleStore> {
  if (process.env.CHECK_CLIENT !== "postgres-js") return D.DrizzleStore.scratch(url, S, S.tables, M.references);
  const { default: postgres } = await import("postgres");
  const { drizzle } = await import("drizzle-orm/postgres-js");
  const name = `sic_pgjs_${process.pid}_${schemas++}`;
  const admin = postgres(url, { max: 1, onnotice: () => {} });
  await admin.unsafe(`CREATE SCHEMA "${name}"; SET search_path TO "${name}"; ${S.DDL}`).simple();
  const client = postgres(url, { connection: { search_path: name }, onnotice: () => {} });
  return new D.DrizzleStore(drizzle(client) as unknown as D.Db, S.tables, M.references, async () => {
    await client.end();
    await admin.unsafe(`DROP SCHEMA "${name}" CASCADE`);
    await admin.end();
  });
}

const out = [];
for (const trial of job.trials) {
  const store = await open();
  try {
    for (const [entity, rows] of trial.rows) {
      const table = (S.tables as Record<string, D.Table>)[entity];
      for (const row of rows) await store.query((db: D.Db) => db.insert(table).values(row));
    }
    await store.query((db: D.Db) => db.execute(sql`SELECT setval('sic_id', ${trial.nextId})`));
    const app = new A.App(store);
    const results = [];
    for (const c of trial.calls) {
      try {
        results.push({ ok: await (A as any)[c.op]({ app, me: c.me, now: c.now }, c.input) });
      } catch (e) {
        results.push({ error: e instanceof SpecError ? e.code : String(e) });
      }
    }
    const removals = [];
    for (const [entity, id] of trial.removals) {
      try {
        await transaction(app, trial.now, () => store.remove(entity, id));
        removals.push("ok");
      } catch (e) {
        removals.push(e instanceof SpecError ? e.code : String(e));
      }
    }
    const tables: Record<string, unknown[]> = {};
    for (const [entity] of trial.rows) {
      tables[entity] = [];
      for (const id of await store.ids(entity)) tables[entity].push(await store.get(entity, id));
    }
    out.push({ results, removals, tables });
  } finally {
    await store.close();
  }
}
console.log(JSON.stringify(out));
"""


def build(tmp: Path) -> Path:
    """The TypeScript app of the project with the probes, with its node_modules."""
    proj = project(tmp / "project")
    if sic.cmd_build(proj, "typescript") != 0:
        raise SystemExit("build failed")
    out = proj / ".sic" / "build" / "typescript"
    cached = ROOT / "examples" / "shopping-list" / ".sic" / "build" / "typescript"
    same = (cached / "package.json").exists() and json.loads((cached / "package.json").read_text(encoding="utf-8")).get(
        "dependencies") == json.loads((out / "package.json").read_text(encoding="utf-8")).get("dependencies")
    if same and (cached / "node_modules").exists():
        (out / "node_modules").symlink_to(cached / "node_modules")
    else:
        subprocess.run(["npm", "install", "--no-audit", "--no-fund", "--silent"], cwd=out, check=True)
    (out / "harness.ts").write_text(HARNESS, encoding="utf-8")
    return out


def value(v):
    """A value as the TypeScript app takes it."""
    if isinstance(v, dict):  # the page of a page<E> query
        return {k: value(x) for k, x in v.items()}
    if isinstance(v, (run.Struct, run.Ref, list)) or hasattr(v, "timestamp") or isinstance(v, timedelta):
        return to_json(v)
    return str(v) if isinstance(v, str) else v


def main() -> int:
    url = database_url()
    if not url:
        print("SKIP: no Postgres (set SIC_DATABASE_URL or install Docker)")
        return 0
    ir = load_ir()
    model = Model(ir)
    queries = [n for n, op in ir["operations"].items() if op["kind"] == "query"]
    tmp = Path(tempfile.mkdtemp())
    try:
        app = build(tmp)
        trials, want = [], []
        for trial in range(TRIALS):
            rnd = random.Random(trial)
            it = run.Interpreter(ir)
            now = run.parse_time(run.DEFAULT_NOW) + timedelta(hours=rnd.randint(-24, 24))
            populate(it, rnd, now, valid=True)
            it.check_constraints()
            rows = []
            for entity in ir["entities"]:
                cols = [c for c, _, _ in model.columns(entity)]
                rows.append([entity, [{"id": r.id, **{c: value(it.store.rows[entity][r.id].get(c)) for c in cols}}
                                      for r in it.store.all(entity)]])
            calls, expected = [], []
            for name in queries:
                decl = ir["operations"][name]["input"]
                try:
                    args = inputs(it, rnd, decl)
                except SystemExit:
                    continue
                me = rnd.choice(it.store.all("User"))
                try:
                    expected.append({"ok": value(it.call(name, args, me, now))})
                except run.SpecError as e:
                    expected.append({"error": e.code})
                calls.append({"op": name, "input": {p: value(v) for p, v in args.items()},
                              "me": me.id, "now": value(now)})
            removals, outcomes = [], []
            for entity in ir["entities"]:
                ref = rnd.choice(it.store.all(entity))
                removals.append([entity, ref.id])
                try:
                    it.transaction(lambda ref=ref: it.delete(ref))
                    outcomes.append("ok")
                except run.SpecError as e:
                    outcomes.append(e.code)
            tables = {entity: [{"id": r.id, **{c: value(it.store.rows[entity][r.id].get(c))
                                               for c, _, _ in model.columns(entity)}}
                               for r in it.store.all(entity)] for entity in ir["entities"]}
            trials.append({"rows": rows, "nextId": it.store.next_id, "calls": calls, "removals": removals,
                           "now": value(now)})
            want.append({"results": expected, "removals": outcomes, "tables": tables})
        job = tmp / "job.json"
        job.write_text(json.dumps({"trials": trials}), encoding="utf-8")
        # postgres.js next to the project, for the second run: node finds it going up from
        # drizzle-orm when it keeps the symlinked node_modules where they are
        subprocess.run(["npm", "install", "--no-audit", "--no-fund", "--silent", "--prefix", str(tmp), "postgres@3.4"],
                       check=True, capture_output=True)
        bad = 0
        for client in ("node-postgres", "postgres-js"):
            r = subprocess.run(["node", "--preserve-symlinks", "harness.ts", str(job)], cwd=app, capture_output=True,
                               text=True, encoding="utf-8", env={**os.environ, "SIC_DATABASE_URL": url, "CHECK_CLIENT": client})
            if r.returncode != 0:
                print(f"FAIL {client}:", r.stdout[-2000:], r.stderr[-4000:])
                bad += 1
                continue
            bad += compare(client, ir, queries, trials, want, json.loads(r.stdout.strip().splitlines()[-1]))
    finally:
        shutil.rmtree(tmp)
    return 1 if bad else 0


def compare(client: str, ir: dict, queries: list, trials: list, want: list, got: list) -> int:
    problems, compared, errors, ids, refused = [], 0, 0, 0, 0
    for t, (w, g) in enumerate(zip(want, got)):
        refused += sum(o != "ok" for o in w["removals"])
        if w["removals"] != g["removals"]:
            problems.append(f"trial {t}, deleting {trials[t]['removals']}:\n"
                            f"  interpreter {w['removals']}\n  drizzle     {g['removals']}")
        for entity, rows in w["tables"].items():
            if rows != g["tables"][entity]:
                problems.append(f"trial {t}, {entity} after the deletions:\n"
                                f"  interpreter {rows}\n  drizzle     {g['tables'][entity]}")
        for call, a, b in zip(trials[t]["calls"], w["results"], g["results"]):
            compared += 1
            errors += "error" in a
            ok = a.get("ok")
            ids += len(ok) if isinstance(ok, list) else len(ok["items"]) if isinstance(ok, dict) and "items" in ok else 0
            if a != b:
                problems.append(f"trial {t}, {call['op']}({json.dumps(call['input'])}) as user {call['me']}:\n"
                                f"  interpreter {a}\n  drizzle     {b}")
    for p in problems[:10]:
        print("FAIL", client, p)
    print(f"{client}: {len(queries)} queries, {TRIALS} trials: {compared} calls compared ({errors} ending in an "
          f"error, {ids} ids returned by the others); {TRIALS * len(ir['entities'])} deletions "
          f"({refused} refused); {len(problems)} differences")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
