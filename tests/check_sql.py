"""Differential test of the postgres@0.1 pack: the same reads on the reference interpreter
and on Postgres, on random data.

The reads are those of the shopping-list example plus tests/sql/probes.md, which tries
the forms of where and order_by the examples do not touch: ||, struct fields, rules,
case-insensitive order, timestamps, struct equality, `in`, macros (left to the app),
parameters guarded by a condition (computed by the app, row by row).

For each trial: random records go into the interpreter and, with the same ids, into a new
Postgres schema; each read gets random inputs. Postgres runs the read's SQL with the
parameters the interpreter computes; the interpreter then checks the conditions left
to the app. The ids, in order, must be those of the interpreter's read. Each read the
database orders whole is also read as a page (Sql.page_sql): the first one, and one after
a random record, with a random limit, against the interpreter's page.

Usage: python3 tests/check_sql.py   (needs uv, and Docker or SIC_DATABASE_URL)
"""
import os
import random
import re
import shutil
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPS = ["ruamel.yaml", "jsonschema", "cel-python", "psycopg[binary]"]

try:
    import psycopg
    import ruamel.yaml  # noqa: F401
except ImportError:
    uv = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
    args = [uv, "run", "--no-project"] + [x for d in DEPS for x in ("--with", d)] + ["python", __file__]
    os.execv(uv, args + sys.argv[1:])

sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "targets" / "postgres"))
sys.path.insert(0, str(ROOT / "tests"))
import sic_run as run  # noqa: E402
import sql as postgres  # noqa: E402
from database import database_url  # noqa: E402
from random_data import inputs, load_ir, populate, reads, text  # noqa: E402

TRIALS = 60


def copy_to(conn, it: run.Interpreter, s: postgres.Sql, schema: str):
    conn.execute(f'CREATE SCHEMA "{schema}"; SET search_path TO "{schema}"')
    conn.execute(s.schema())
    for entity in it.ir["entities"]:
        cols = s.columns(entity)
        names = ", ".join(['"id"'] + [postgres.q(c) for c, _, _ in cols])
        sql = f"INSERT INTO {postgres.q(postgres.snake(entity))} ({names}) VALUES (" + ", ".join(
            [postgres.CAST_IN['id'].format('%s')] + [postgres.CAST_IN[k].format('%s') for _, k, _ in cols]) + ")"
        for ref in it.store.all(entity):
            row = it.store.rows[entity][ref.id]
            conn.execute(sql, [str(ref.id)] + [text(row.get(c), k) for c, k, _ in cols])
    conn.execute("SELECT setval('sic_id', %s)", [it.store.next_id])


def main() -> int:
    url = database_url()
    if not url:
        print("SKIP: no Postgres (set SIC_DATABASE_URL or install Docker)")
        return 0
    ir = load_ir()
    s = postgres.Sql(ir)
    todo = reads(ir)
    stats = {"pages": 0, "reads": 0, "sql": 0, "conditions": 0, "rest": 0, "fallback": 0, "unordered": 0, "refused": 0}
    problems = []
    plans = {id(sel): s.select(sel) for _, _, sel in todo}
    for _, _, sel in todo:
        done, total = plans[id(sel)]["where"]
        stats["conditions"] += total
        stats["sql"] += done
        stats["rest"] += total - done
        stats["unordered"] += bool(sel.get("order_by")) and not plans[id(sel)]["ordered"]
    with psycopg.connect(url, autocommit=True) as conn:
        for trial in range(TRIALS):
            rnd = random.Random(trial)
            it = run.Interpreter(ir)
            now = run.parse_time(run.DEFAULT_NOW) + timedelta(hours=rnd.randint(-24, 24))
            populate(it, rnd, now)
            schema = f"sic_check_sql_{os.getpid()}_{trial}"
            copy_to(conn, it, s, schema)
            try:
                for name, decl, sel in todo:
                    env = {"input": inputs(it, rnd, decl), "me": rnd.choice(it.store.all("User")), "now": now}
                    try:  # the page is cut in the app
                        want = [r.id for r in it.read({**sel, "mode": "all", "page": False}, env)]
                    except run.SpecError:  # me.<field> of a caller with no such record: the call is refused
                        stats["refused"] += 1
                        continue
                    plan = plans[id(sel)]
                    try:
                        params = [text(it.ev(p["ast"], env), p["kind"]) for p in plan["params"]]
                    except Exception:
                        stats["fallback"] += 1
                        continue
                    # a parameter may come more than once (a time checked against its range)
                    sql = re.sub(r"\$(\d+)", lambda m: f"%(p{m[1]})s", plan["sql"].replace("%", "%%"))
                    try:
                        ids = [r[0] for r in conn.execute(sql, {f"p{i + 1}": v for i, v in enumerate(params)}).fetchall()]
                    except psycopg.errors.InvalidDatetimeFormat as e:
                        if "sic-out-of-range" not in str(e):
                            raise
                        ids = "invalid_input"
                    if plan["rest"]:
                        ids = [i for i in ids if it.ev(plan["rest"], {**env, sel["row"]: run.Ref(sel["entity"], i)})]
                    stats["reads"] += 1
                    same = ids == want if plan["ordered"] or not sel.get("order_by") else sorted(ids) == sorted(want)
                    if not same:
                        problems.append(f"trial {trial}, {name}: where {sel.get('where', {}).get('src')!r}\n"
                                        f"  inputs {run.show(env['input'], it.store)}, now {run.show(now)}\n"
                                        f"  interpreter {want}\n  postgres    {ids}\n  sql {plan['sql']}")
                    # the same read as the page of a page<E> query, from the start and after a
                    # record (any record: it need not match the where), cut in the database
                    rows = it.store.all(sel["entity"])
                    for after in (None, rnd.choice(rows) if rows else None):
                        page = s.page_sql(sel, after is not None)
                        if page is None:
                            break
                        limit = rnd.randint(1, 4)
                        penv = {**env, "input": {**env["input"], "after": after, "limit": limit}}
                        got = it.read({**sel, "page": True}, penv)
                        want_page = [r.id for r in got["items"]]
                        try:
                            params = [text(it.ev(p["ast"], penv), p["kind"]) for p in page["params"]]
                        except Exception:
                            break
                        # a parameter may come more than once (the record `after`)
                        sql = re.sub(r"\$(\d+)", lambda m: f"%(p{m[1]})s", page["sql"].replace("%", "%%"))
                        ids = [r[0] for r in conn.execute(sql, {f"p{i + 1}": v for i, v in enumerate(params)}).fetchall()]
                        stats["pages"] += 1
                        if ids[:limit] != want_page or (len(ids) > limit) != (got["next"] is not None):
                            problems.append(f"trial {trial}, {name} as a page after {after and after.id}, limit {limit}:\n"
                                            f"  interpreter {want_page} next {got['next'] and got['next'].id}\n"
                                            f"  postgres    {ids}\n  sql {page['sql']}")
            finally:
                conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
    for p in problems[:10]:
        print("FAIL", p)
    print(f"{len(todo)} reads, {stats['conditions']} conditions: {stats['sql']} in SQL, {stats['rest']} left to "
          f"the app; {stats['unordered']} orders left to the app")
    print(f"{TRIALS} trials: {stats['reads']} reads compared, {stats['fallback']} with a parameter the app "
          f"could not compute (whole condition in the app), {stats['refused']} refused before the database, {stats['pages']} pages cut in the database, "
          f"{len(problems)} differences")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
