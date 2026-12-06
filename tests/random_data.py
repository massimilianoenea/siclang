"""Random data for the differential tests of the database packs (check_sql.py,
check_drizzle.py): the shopping-list example plus tests/sql/probes.md, its reads, random
records and random inputs, all on the reference interpreter."""
import json
import random
import shutil
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import sic_ir  # noqa: E402
import sic_run as run  # noqa: E402
import validate_spec  # noqa: E402

NAMES = ["milk", "Milk", "bread", "eggs", "Eggs", "salt", "Älg", "zucchini"]


def project(tmp: Path) -> Path:
    """The shopping-list example with the probes, copied into tmp."""
    for part in ("spec", "project.yaml", "sic.lock"):
        src = ROOT / "examples" / "shopping-list" / part
        (shutil.copytree if src.is_dir() else shutil.copy)(src, tmp / part)
    shutil.copy(ROOT / "tests" / "sql" / "probes.md", tmp / "spec" / "probes.md")
    return tmp


def load_ir() -> dict:
    tmp = project(Path(tempfile.mkdtemp()))
    try:
        a = validate_spec.analyse(tmp)
        if a.report.errors:
            print("\n".join(a.report.errors))
            sys.exit(1)
        return sic_ir.lower(a)  # reads project.yaml: before the copy goes
    finally:
        shutil.rmtree(tmp)


def reads(ir: dict) -> list[tuple[str, dict, dict]]:
    """(operation, its input declaration, read) for every read whose names are only
    input, me, now and the row."""
    out = []

    def free(n, bound):
        if isinstance(n, dict):
            if n.get("k") == "var" and n["name"] not in bound:
                return {n["name"]}
            inner = bound | ({n["var"]} if n.get("k") == "macro" else set())
            return set().union(*(free(v, inner) for k, v in n.items() if k != "type"))
        if isinstance(n, list):
            return set().union(*(free(v, bound) for v in n)) if n else set()
        return set()

    def walk(name, op, steps):
        for s in steps:
            if "read" in s:
                sel = s["read"]
                asts = [sel["where"]["ast"]] if "where" in sel else []
                asts += [o["expr"]["ast"] for o in sel.get("order_by") or []]
                if free(asts, {sel["row"], "input", "me", "now"}) == set():
                    out.append((name, op["input"], sel))
            for k in ("then", "else"):
                walk(name, op, s.get(k) or [])

    for name, op in ir["operations"].items():
        walk(name, op, op["steps"])
    for name, sc in ir["schedules"].items():
        walk(name, {"input": {}}, sc["steps"])
    return out


def to_json(v):
    if isinstance(v, run.Struct):
        return {k: to_json(x) for k, x in v.items}
    if isinstance(v, run.Ref):
        return v.id
    if isinstance(v, list):
        return [to_json(x) for x in v]
    if hasattr(v, "timestamp"):
        return round(v.timestamp() * 1000)
    if isinstance(v, timedelta):
        return round(v.total_seconds() * 1000)
    if isinstance(v, str):
        return str(v)
    return v


def text(v, kind: str) -> str | None:
    """A value as the text Postgres casts (see CAST in targets/postgres/sql.py)."""
    if v is None:
        return None
    if kind == "json":
        return json.dumps(to_json(v), ensure_ascii=False)
    if kind in ("ids", "ints"):
        return "{" + ",".join(str(x.id) for x in v) + "}"
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(to_json(v))


def populate(it: run.Interpreter, rnd: random.Random, now, valid: bool = False):
    """4 users, 2 households, 3 lists, 14 items, 4 notes, a profile for 3 of the users and
    3 whispers. With valid, the records keep the
    constraints (an item already to buy on its list, case aside, is bought), so that an
    operation can run on them: its transaction checks them at the end."""
    to_buy, items = set(), []
    users = [it.create("User", {"email": f"u{i}@example.com"}, "generated") for i in range(4)]
    homes = [it.create("Household", {"name": f"Home {i}", "members": rnd.sample(users, rnd.randint(0, 3))},
                       "generated") for i in range(2)]
    lists = [it.create("ShoppingList", {"name": rnd.choice(["Groceries", "groceries", "Party"]), "household": rnd.choice(homes)},
                       "generated") for _ in range(3)]
    for _ in range(14):
        location = None if rnd.random() < 0.3 else {"aisle": rnd.randint(1, 3), "shelf": rnd.randint(1, 3)}
        bought = None if rnd.random() < 0.4 else now + timedelta(hours=rnd.randint(-60, 12))
        lst, name, state = rnd.choice(lists), rnd.choice(NAMES), rnd.choice(["to_buy", "bought"])
        if valid and state == "to_buy" and (lst.id, name.lower()) in to_buy:
            state = "bought"
        if state == "to_buy":
            to_buy.add((lst.id, name.lower()))
        items.append(it.create("Item", {"list": lst, "name": name, "quantity": rnd.randint(1, 4),
                                        "location": location, "bought_at": bought}, "generated", state=state))
    for i in range(4):
        it.create("Note", {"item": rnd.choice(items + [None]), "body": f"nota {i}", "pinned": rnd.random() < 0.5},
                  "generated")
    for user in users[:3]:
        it.create("Profile", {"user": user, "level": rnd.choice(["member", "admin"]),
                              "nickname": rnd.choice([None, "Nico"])}, "generated")
    for i in range(3):
        it.create("Whisper", {"body": f"psst {i}"}, "generated")


def inputs(it: run.Interpreter, rnd: random.Random, decl: dict) -> dict:
    out = {}
    for p, spec in decl.items():
        t = spec["type"]
        if t.get("optional") and rnd.random() < 0.3:
            out[p] = None
            continue
        base = it.ir["types"].get(t["name"], {}).get("base") if t["kind"] == "alias" else t
        kind = base["kind"] if base else t["kind"]
        if kind == "entity":
            raw = rnd.choice(it.store.all(t["name"]))
        elif kind == "struct":
            raw = {"aisle": rnd.randint(1, 3), "shelf": rnd.randint(1, 3)}
        elif base.get("name") == "Integer":
            raw = rnd.randint(1, 4)
        elif base.get("name") == "Email":
            raw = f"u{rnd.randint(0, 4)}@example.com"
        elif base.get("name") == "Text":
            raw = rnd.choice(NAMES)
        else:
            raise SystemExit(f"no generator for input {p}: {t}")
        out[p] = it.coerce(t, raw, spec.get("constraints"), f"input.{p}")
    return out
