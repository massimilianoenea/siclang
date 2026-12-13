"""How good the gate is on a project's specification: sic verify --mutants.

    sic verify <project> --mutants [--sessions N] [--steps N] [--seed S] [--jobs N]

`sic verify` is a differential test: it shows a backend wrong only where its examples,
the semantics cases and random sessions tell it apart from the reference interpreter. This
measures how often that happens on *this* specification. It makes mutants of the IR, one
small change each, from fixed operators (a comparison's edge, a check dropped or moved, a
wrong error or line, a permission or a constraint loosened, an order reversed or without
its tie-break, a key or an invariant dropped, a transition from one state fewer, a number
one off), and puts each behind the reference interpreter as if it were a backend: the
oracle keeps the specification as written. Each phase of the gate runs on every mutant on
its own, so the report says what each catches, and the gate as a whole.

A mutant no phase catches is a rule the gate cannot tell apart from a slightly different
one: it needs an example on its edge, or the change is equivalent (it changes nothing a
request can see). Mutating the project's own backend code is what established tools do
(mutmut, Stryker, PIT...): this never reads or runs it, so it imposes nothing on the
implementation and its number is the same whatever the backend is written in.

Deterministic: the same specification, seed, sessions and steps give the same mutants and
the same report, with any number of jobs.
"""

from __future__ import annotations

import contextlib
import copy
import io
import os
import random
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field

import sic_verify as V

PHASES = ("examples", "semantics", "sessions")
TITLES = {"examples": "the spec's examples", "semantics": "the language's semantics", "sessions": "random sessions"}
EDGE = {"<": "<=", "<=": "<", ">": ">=", ">=": ">"}
FLIP = {"==": "!=", "!=": "==", "&&": "||", "||": "&&"}
DROPPED = ("require", "update", "delete", "apply", "emit")  # steps whose absence the rest still runs without


@dataclass
class Mutant:
    n: int
    operator: str
    at: str | None
    what: str
    edits: list  # (path, change): ("set", key, value) | ("pop", key) | ("del", index) | ("swap", index)
    caught: dict = field(default_factory=dict)  # phase -> what it saw, or None


def get(ir, path):
    for k in path:
        ir = ir[k]
    return ir


def apply(ir: dict, m: Mutant) -> dict:
    mir = copy.deepcopy(ir)
    for path, (kind, *a) in m.edits:
        node = get(mir, path)
        if kind == "set":
            node[a[0]] = a[1]
        elif kind == "pop":
            node.pop(a[0])
        elif kind == "del":
            del node[a[0]]
        elif kind == "swap":
            node[a[0]], node[a[0] + 1] = node[a[0] + 1], node[a[0]]
    return mir


def short(src: str, n: int = 70) -> str:
    src = " ".join(src.split())
    return src if len(src) <= n else src[: n - 1] + "…"


def show(e) -> str:
    """A small expression as the spec writes it, to say which part of a long one a mutant
    changes; "…" for what it does not spell."""
    if not isinstance(e, dict):
        return "…"
    k = e.get("k")
    if k == "var":
        return e["name"]
    if k == "field":
        return f"{show(e['of'])}.{e['name']}"
    if k == "lit":
        v = e.get("value")
        return f'"{v}"' if isinstance(v, str) else "null" if v is None else str(v).lower() if isinstance(v, bool) else str(v)
    if k == "binary":
        return f"{show(e['left'])} {e['op']} {show(e['right'])}"
    if k in ("call", "rule"):
        return f"{e.get('fn') or e.get('name')}({', '.join(show(a) for a in e.get('args') or [])})"
    if k == "not":
        return f"!{show(e.get('of') or e.get('expr'))}"
    return "…"


def mutants(ir: dict) -> list[Mutant]:
    """The mutants of the IR, in a fixed order: the IR's own (declarations as the compiler
    wrote them), then the operators in the order they appear."""
    found: list[Mutant] = []

    def add(op, at, what, path, change):
        if path[0] in ("rules", "operations", "reactions", "schedules") and not what.startswith(f"{path[1]}:"):
            what = f"{path[1]}: {what}"
        found.append(Mutant(len(found) + 1, op, at, what, [(tuple(path), change)]))

    # A constraint written once can stand in several places of the IR (a field and the
    # inputs crud makes from it, with the same line): one mutant changes it everywhere,
    # else the copies left catch it and the mutant says nothing.
    bounds: dict[tuple, Mutant] = {}

    def bound(at, key, what, path, change):
        m = bounds.get((at, key))
        if m:
            m.edits.append((tuple(path), change))
            return
        add("bound", at, what, path, change)
        bounds[(at, key)] = found[-1]

    def errors_of(decl) -> list[str]:
        names = []

        def walk(x):
            if isinstance(x, dict):
                if x.get("op") == "require" and x.get("error") not in names:
                    names.append(x["error"])
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(decl)
        return names

    def expr(e, path, at, src):
        """An expression's AST: the operators on its nodes."""
        if isinstance(e, list):
            for i, x in enumerate(e):
                expr(x, path + [i], at, src)
            return
        if not isinstance(e, dict):
            return
        at = e.get("at") or at
        if e.get("k") == "binary" and e.get("op") in EDGE:
            add("edge", at, f"`{short(show(e))}` with {EDGE[e['op']]}", path, ("set", "op", EDGE[e["op"]]))
        if e.get("k") == "binary" and e.get("op") in FLIP:
            add("flip", at, f"`{short(show(e))}` with {FLIP[e['op']]}", path, ("set", "op", FLIP[e["op"]]))
        if (e.get("k") == "lit" and type(e.get("value")) is int
                and (e.get("type") or {}).get("name") == "Integer"):
            add("number", at, f"`{short(src)}` with {e['value'] + 1} for {e['value']}", path,
                ("set", "value", e["value"] + 1))
        for k, v in e.items():
            if k not in ("type",) and isinstance(v, (dict, list)):
                expr(v, path + [k], at, src)

    def node(x, path, at, decl):
        """Anything in a declaration: steps, reads, expressions."""
        if isinstance(x, list):
            for i, v in enumerate(x):
                node(v, path + [i], at, decl)
            if x and all(isinstance(v, dict) and "op" in v and "k" not in v for v in x):
                steps(x, path, at, decl)
            return
        if not isinstance(x, dict):
            return
        at = x.get("at") if isinstance(x.get("at"), str) else at
        if "ast" in x and "src" in x:
            expr(x["ast"], path + ["ast"], at, x["src"])
            return
        if isinstance(x.get("order_by"), list):
            keys = x["order_by"]
            for i, key in enumerate(keys):
                add("order", at, f"order by `{short(key['expr']['src'])}` {'ascending' if key.get('desc') else 'descending'}",
                    path + ["order_by", i], ("set", "desc", not key.get("desc")))
            if len(keys) > 1:
                add("order", at, f"the tie-break `{short(keys[-1]['expr']['src'])}` dropped", path + ["order_by"],
                    ("del", len(keys) - 1))
        for k, v in x.items():
            if isinstance(v, (dict, list)):
                node(v, path + [k], at, decl)

    def steps(lst, path, at, decl):
        errors = errors_of(decl)
        for i, s in enumerate(lst):
            if not isinstance(s, dict):
                continue
            where = s.get("at", at)
            if s.get("op") in DROPPED:
                what = f"`{short(s['cond']['src'])}` ({s['error']})" if s["op"] == "require" else s["op"]
                add("drop", where, f"the step {what} dropped", path, ("del", i))
            if s.get("op") == "require":
                other = [e for e in errors if e != s["error"]]
                if other:
                    add("error", where, f"{s['error']} answered as {other[0]}", path + [i], ("set", "error", other[0]))
                line = where.rsplit(":", 1) if isinstance(where, str) else None
                if line and line[1].isdigit():
                    add("line", where, f"the error {s['error']} names line {int(line[1]) + 1}", path + [i],
                        ("set", "at", f"{line[0]}:{int(line[1]) + 1}"))
                nxt = lst[i + 1] if i + 1 < len(lst) else None
                if isinstance(nxt, dict) and nxt.get("op") == "require":
                    add("move", where, f"{s['error']} checked after {nxt['error']}", path, ("swap", i))

    def constraints(c, path, at, name):
        if not isinstance(c, dict):
            return
        length = c.get("length")
        if isinstance(length, dict):
            if isinstance(length.get("max"), int):
                bound(at, "length.max", f"{name}: length up to {length['max'] + 1}", path + ["length"],
                      ("set", "max", length["max"] + 1))
            if isinstance(length.get("min"), int) and length["min"] > 0:
                bound(at, "length.min", f"{name}: length from {length['min'] - 1}", path + ["length"],
                      ("set", "min", length["min"] - 1))
        for k, d in (("max", 1), ("min", -1)):
            v = c.get(k)
            if type(v) is int:
                bound(at, k, f"{name}: {k} {v + d}", path, ("set", k, v + d))
        for k in ("trim", "case"):
            if k in c:
                bound(at, k, f"{name}: {k} dropped", path, ("pop", k))

    def fields(fs, path, owner):
        for name, f in (fs or {}).items():
            if isinstance(f, dict):
                constraints(f.get("constraints"), path + [name, "constraints"], f.get("at"), f"{owner}.{name}")

    for n, t in ir.get("types", {}).items():
        if t.get("kind") == "alias":
            constraints(t.get("constraints"), ["types", n, "constraints"], t.get("at"), n)
    for n, e in ir.get("entities", {}).items():
        if e.get("builtin"):
            continue
        base = ["entities", n]
        fields(e.get("fields"), base + ["fields"], n)
        for i, u in enumerate(e.get("unique") or []):
            if u.get("at"):
                add("unique", u["at"], f"{n}: unique ({', '.join(u['fields'])}) dropped", base + ["unique"], ("del", i))
        for name, inv in (e.get("invariants") or {}).items():
            add("invariant", e.get("at"), f"{n}: invariant {name} dropped", base + ["invariants"], ("pop", name))
            node(inv, base + ["invariants", name], e.get("at"), e)
        for t, tr in ((e.get("states") or {}).get("transitions") or {}).items():
            for i, s in enumerate(tr.get("from") or []):
                if len(tr["from"]) > 1:
                    add("transition", tr.get("at"), f"{n}.{t} no longer from {s}",
                        base + ["states", "transitions", t, "from"], ("del", i))
            node(tr.get("set"), base + ["states", "transitions", t, "set"], tr.get("at"), e)
    for n, r in ir.get("rules", {}).items():
        node(r, ["rules", n], r.get("at"), r)
    for section in ("operations", "reactions", "schedules"):
        for n, d in ir.get(section, {}).items():
            base = [section, n]
            fields(d.get("input"), base + ["input"], n)
            allow = d.get("allow")
            if isinstance(allow, dict) and allow.get("kind") == "expr":
                add("allow", allow.get("at"), f"{n}: allowed to anyone authenticated, not only "
                                              f"`{short(allow['expr']['src'])}`", base, ("set", "allow",
                                                                                          {"kind": "authenticated",
                                                                                           "at": allow.get("at")}))
            elif isinstance(allow, dict) and allow.get("kind") == "authenticated":
                add("allow", allow.get("at"), f"{n}: allowed to anyone, signed in or not", base,
                    ("set", "allow", {"kind": "anyone", "at": allow.get("at")}))
            # the rest of it (steps, reads, expressions): the paths are the IR's own
            node({k: v for k, v in d.items() if k not in ("input", "allow")}, base, d.get("at"), d)
    return found


class Driver(V.Reference):
    """A mutant behind the driver contract, in this process: it stands where the project's
    backend stands in sic verify."""

    def __init__(self, ir: dict):
        super().__init__(ir)
        self.name = "mutant"

    def fresh(self) -> "Driver":
        return Driver(self.ir)


class Start:
    """What sic verify's phases take as the backend's driver (V.Backend)."""

    def __init__(self, ir: dict):
        self.ir, self.name = ir, "mutant"

    def start(self, lenient: bool = False) -> Driver:
        return Driver(self.ir)


def run(ir: dict, m: Mutant, sessions: int, steps: int, seed: int) -> dict:
    """Every phase on one mutant, each on its own: phase -> what failed, or None."""
    try:
        mir = apply(ir, m)
    except (KeyError, IndexError, TypeError) as e:
        return {p: f"the mutant cannot be made: {e}" for p in PHASES}
    props = V.Properties(ir)
    start = Start(mir)
    caught: dict = {}
    sink = io.StringIO()
    with contextlib.redirect_stderr(sink):  # the interpreter prints the traceback of an internal error
        ok, msg = V.backend_examples(ir, start, props)
        caught["examples"] = None if ok else msg.splitlines()[0]
        ok, msg = V.backend_semantics(ir, start, props)
        caught["semantics"] = None if ok else msg.splitlines()[0]
        caught["sessions"] = None
        for s in range(sessions):
            f, _ = V.backend_session(ir, start.start(), random.Random(f"{seed}:{s}"), steps, props, {})
            if f and f.who == "mutant":
                caught["sessions"] = f"session {s + 1}, step {f.step}: {f.message[:160]}"
                break
    return caught


def _work(args):
    ir, m, sessions, steps, seed = args
    return m.n, run(ir, m, sessions, steps, seed)


def survivors(ir: dict, sessions: int = 3, steps: int = 300, seed: int = 0) -> tuple[list[Mutant], int]:
    """The mutants no phase of the gate catches, and how many there are: what sic verify
    reports before it runs the backend."""
    ms = mutants(ir)
    if not ms:
        return [], 0
    work = [(ir, m, sessions, steps, seed) for m in ms]
    by_n = {m.n: m for m in ms}
    jobs = min(len(ms), os.cpu_count() or 1)
    if jobs > 1:
        with ProcessPoolExecutor(jobs) as pool:
            for n, caught in pool.map(_work, work, chunksize=1):
                by_n[n].caught = caught
    else:
        for w in work:
            n, caught = _work(w)
            by_n[n].caught = caught
    return [m for m in ms if not any(m.caught.get(p) for p in PHASES)], len(ms)


def measure(ir: dict, sessions: int = 3, steps: int = 300, seed: int = 0, jobs: int | None = None,
            out=print) -> int:
    ms = mutants(ir)
    if not ms:
        out("sic verify --mutants: the specification has nothing to mutate (no operation, rule or constraint)")
        return 2
    out(f"{len(ms)} mutants of the specification; each phase of the gate runs on each, "
        f"{sessions} sessions of {steps} steps, seed {seed}")
    jobs = jobs or min(len(ms), os.cpu_count() or 1)
    work = [(ir, m, sessions, steps, seed) for m in ms]
    by_n = {m.n: m for m in ms}
    if jobs > 1:
        with ProcessPoolExecutor(jobs) as pool:
            for n, caught in pool.map(_work, work, chunksize=1):
                by_n[n].caught = caught
    else:
        for w in work:
            n, caught = _work(w)
            by_n[n].caught = caught
    report(ms, out)
    return 0


def rate(k: int, n: int) -> str:
    return f"{k}/{n} ({100 * k / n:.0f}%)"


def report(ms: list[Mutant], out=print) -> None:
    n = len(ms)
    for p in PHASES:
        out(f"  {TITLES[p]:<26} catch {rate(sum(1 for m in ms if m.caught.get(p)), n)}")
    caught = [m for m in ms if any(m.caught.get(p) for p in PHASES)]
    out(f"  {'the gate':<26} catches {rate(len(caught), n)}")
    ops = sorted({m.operator for m in ms}, key=[m.operator for m in ms].index)
    out("  by operator: " + ", ".join(
        f"{o} {sum(1 for m in ms if m.operator == o and m in caught)}/{sum(1 for m in ms if m.operator == o)}"
        for o in ops))
    alive = [m for m in ms if m not in caught]
    if not alive:
        out("no mutant survives")
        return
    out(f"\n{len(alive)} mutant(s) no phase catches: a rule the gate cannot tell apart from this change. Give it an "
        "example on its edge, or it is equivalent (no request can see it):")
    for m in alive:
        out(f"  {m.at or '?'}  {m.what}")
