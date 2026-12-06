"""sic verify: the verification gate (phases 2 and 3). Every target pack of a project must pass
the same tests, whatever its language:

  1. the build: each target with its driver (sic-driver@0.1, targets/driver/contract.py),
     and tsc --strict for TypeScript;
  2. the spec's examples, compiled into each target's own tests (node --test, cargo
     test), on memory and, with SIC_DATABASE_URL, on Postgres;
  3. random sessions through the drivers: the same random requests, valid and broken, to
     every target and to the reference interpreter behind the same contract. Each answer and
     the whole data after each request must be the interpreter's (differential test),
     and every target, the interpreter included, must keep the properties that come
     from the spec's rules, whatever the request (property-based test):
       - an operation fails only with an error it declares, or one of the driver's;
       - nothing fails with internal;
       - a failed request and a query change no data;
       - the data always respects the types, the constraints, the unique keys, the
         invariants, and points only to records that exist;
       - a state changes only through a declared transition;
     an error must also come from the same rule as in the interpreter (`at`), and an
     error of the operation's own rules must name one;
     ids are opaque: each server's are paired with the interpreter's (Ids), and the
     comparison is in the interpreter's ids.

When a target differs or breaks a property, the sequence of requests is shrunk to the
shortest one that still fails (delta debugging, replayed on fresh servers) and printed,
when it can be, as an example in the spec's own syntax: added to the spec, it becomes a
test in every target.

The generator knows nothing of the project: values come from the types and constraints
in the IR (with their edges: min - 1, max + 1, length + 1, case and spaces), texts from
the literals of the spec's examples, records from those already created.

A project whose backend is its own code (project.yaml, `backend:`, tools/sic_backend.py)
is checked by verify_backend, only through the drivers it declares: the build, once;
then for each driver every example of the spec sent as requests (its given as seeds, its
call, schedule or logic), each on a fresh driver and compared with the interpreter; the
cases of each logic block (sic_lock.cases) through `logic`, whose output must meet the
guarantees; the language's semantics (tools/sic_semantics.py), a fixed list of requests
from the IR that pins down trim, length, case, the order of texts, the forms of times and
integers, ids written as floats and the order of the checks; and the random sessions,
where now and then a few calls run `together` and must give the answers and data of some
serial order of them. The sessions aim at the spec's edges (tools/sic_edges.py): times on
a comparison with now, Integer operands at the ends of the range, case collisions under
the same parent, ties on sort keys.
"""

from __future__ import annotations

import copy
import itertools
import json
import math
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "targets" / "driver"))
sys.path.insert(0, str(ROOT / "tools"))

import contract  # noqa: E402
import sic_edges  # noqa: E402
import sic_reference as R  # noqa: E402
import sic_run as run  # noqa: E402

DRIVER = {"invalid_input", "unauthenticated", "no_such_call"}
BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)

# Values just outside a wire type, by kind; and values of no type at all.
NEAR = {"int": [2.5, -0.5, 1e-9, 9007199254740992, -9007199254740992, 9007199254740991, 5.0, "1", 1e300],
        "ref": [2.5, 1.5, 1.0, "1", -1, 0, 9007199254740992],
        "dur": [2.5, 1000.0, "1000", 9007199254740992],
        "dec": [2.5, -0.0, 1e300, "1.5", 10**20, True],
        "text": [1, "", " ", True, "a" * 300], "enum": ["", 1], "bool": [0, 1, "true"],
        "time": ["2026-13-01T00:00:00Z", "yesterday", "2026-02-30T10:00:00Z", "2026-01-01T00:00:00.1234Z",
                 "0005-01-01T00:00:00Z", "2024-02-29T23:59:59.999Z", "2026-01-01 00:00:00Z",
                 "2026-01-01T24:00:00Z", "2026-01-01T23:60:00Z", "2026-01-01T23:59:60Z", "2026-04-31T00:00:00Z",
                 "2023-02-29T00:00:00Z", "0000-01-01T00:00:00Z", "2026-1-01T00:00:00Z", "2026-01-01T00:00:00z",
                 "2026-01-01T00:00:00+00:00"]}
WEIRD = ["x", "", 2.5, 3.0, True, False, None, [], {}, -1, 0, 10**20, 9007199254740993, 1e300,
         "2026-01-01T00:00:00Z", 999999, [1, 2], {"a": 1}]
INPUTS = [[], "x", 5, True, [{}]]  # inputs that are no object
NUDGE = [0, 0, 0, 0, 1, -1]  # milliseconds from the edge of a comparison with now: on it, mostly
LINES = ["{", "[]", "5", '"x"', "null", '{"call": "X", "input": {"a": NaN}}', '{"nope": 1}']  # odd lines


def show_time(t: datetime) -> str:
    return R.show_time(t)


def contract_time(v) -> bool:
    """A timestamp as the wire writes it."""
    return isinstance(v, str) and R.TIME.match(v) is not None


# What the targets are given.


def compiler_errors(tool: str, out: str, where: Path, again: str, blocks: list[str] | None = None,
                    limit: int = 12) -> str:
    """The compiler's errors, each one whole (the first `limit`: the pack splits its
    compiler's output), and where to run it again for the rest: cutting the output at a
    length showed one error in six."""
    blocks = blocks or [out[-3000:]]
    shown = "\n\n".join(b.rstrip() for b in blocks[:limit])
    more = f"\n... and {len(blocks) - limit} more" if len(blocks) > limit else ""
    return f"{tool}: {len(blocks)} error(s)\n{shown}{more}\n(the build is in {where}: `{again}` there shows them all)"

class Step:
    """One request to the driver, as sent: replaying the steps replays the session. msg is
    the request (None for an odd line that is not one); kind: call, allowed, seed,
    schedule, dump, logic, together or odd."""

    def __init__(self, kind: str, msg, line: str | None = None):
        self.kind, self.msg = kind, msg
        self.line = line if line is not None else json.dumps(msg, ensure_ascii=False)

    @property
    def name(self):
        return self.msg.get(self.kind) if isinstance(self.msg, dict) else None

    def __repr__(self) -> str:
        return self.line[:400]


def literals(ir: dict) -> tuple[list[str], list[str]]:
    """Texts and emails written in the spec: the data of its examples and the string
    literals of its expressions."""
    texts, emails = set(), set()

    def leaves(v):
        if isinstance(v, dict):
            for x in v.values():
                leaves(x)
        elif isinstance(v, list):
            for x in v:
                leaves(x)
        elif isinstance(v, str) and 0 < len(v) < 40:
            (emails if "@" in v else texts).add(v)

    def lits(v):
        if isinstance(v, dict):
            if v.get("k") == "lit" and isinstance(v.get("value"), str):
                texts.add(v["value"])
            for x in v.values():
                lits(x)
        elif isinstance(v, list):
            for x in v:
                lits(x)

    aliases = set()
    for ex in ir["examples"]:
        for g in ex.get("given") or []:
            aliases.add(g.get("as"))
            leaves(g.get("set"))
        leaves((ex.get("when") or {}).get("with"))
    for part in ("operations", "rules", "entities", "schedules", "reactions"):
        lits(ir.get(part, {}))
    states = {v for e in ir["entities"].values() for v in (e.get("states") or {}).get("values", [])}
    texts = sorted(t for t in texts - aliases - states if not re.fullmatch(r"\d{4}-\d\d-\d\d.*", t)) or ["a", "b"]
    return texts[:24], sorted(emails)[:6]


class Values:
    """Random JSON values of the spec's types, biased towards their edges and towards
    collisions (a few texts, a few emails, the records that exist)."""

    def __init__(self, ir: dict, rnd: random.Random, ids, times=None):
        """ids(entity): the ids that exist; times(): the timestamps in the data."""
        self.ir, self.rnd, self.ids = ir, rnd, ids
        self.times = times or (lambda: [])
        self.strict = False  # only valid values: for the first records
        self.recent: list[datetime] = []  # the timestamps of the value being built
        self.texts, emails = literals(ir)
        self.emails = emails + [f"u{i}@example.com" for i in range(6 - len(emails))]
        # the spans the spec writes (hours(8), days(7)): two times that far apart, or 1 ms off
        self.spans = sorted(sic_edges.edges(ir).spans)

    def instant(self) -> datetime:
        """A few days around BASE, in office hours: times that compare with each other."""
        rnd = self.rnd
        return BASE + timedelta(days=rnd.randint(-6, 6), hours=rnd.randint(7, 19), minutes=rnd.choice([0, 0, 30, 45]),
                                milliseconds=rnd.choice([0, 0, 0, 1, 999]))

    def time(self) -> str:
        """A timestamp; within one record or request, often shortly after the previous
        one (a start and an end), or one of the spec's spans after it; now and then a
        time already in the data, or one span from it, give or take 1 ms."""
        rnd = self.rnd
        x = rnd.random()
        known = self.times() if x >= 0.85 else []
        if self.recent and x < 0.7:
            if self.spans and rnd.random() < 0.25:
                gap = rnd.choice(self.spans) + timedelta(milliseconds=rnd.choice([0, 0, 1, -1]))
            else:
                gap = timedelta(minutes=rnd.choice([30, 60, 90, 120, 240, 480, 540, -60, 0]))
            t = self.recent[-1] + gap
        elif known:
            t = rnd.choice(known) + rnd.choice([timedelta(0)] * 3 + [s * k for s in self.spans for k in (1, -1)]) \
                + timedelta(milliseconds=rnd.choice([0, 0, 1, -1]))
            if not run.MIN_TIME <= t <= run.MAX_TIME:
                t = self.instant()
        else:
            t = self.instant()
        self.recent.append(t)
        return show_time(t)

    def of(self, tref: dict, constraints: dict | None = None, depth: int = 0, big: bool = False):
        """big: an Integer that `+` or `-` adds up: often at the edge of the type's range."""
        rnd = self.rnd
        if tref.get("optional") and rnd.random() < 0.25:
            return None
        kind = tref["kind"]
        if kind == "alias":
            alias = self.ir["types"][tref["name"]]
            return self.of({**alias["base"], "optional": False}, {**(alias.get("constraints") or {}), **(constraints or {})},
                           depth, big)
        c = constraints or {}
        if kind == "scalar" and big and tref["name"] == "Integer" and rnd.random() < 0.4:
            low, high = c.get("min"), c.get("max")
            edges = [v for v in (run.MAX_INT, run.MAX_INT - 1, -run.MAX_INT, -run.MAX_INT + 1)
                     if (low is None or v >= low) and (high is None or v <= high)]
            if edges:
                return rnd.choice(edges)
        if kind == "scalar":
            return self.scalar(tref["name"], c)
        if kind == "enum":
            return rnd.choice(self.ir["types"][tref["name"]]["values"])
        if kind == "entity":
            ids = self.ids(tref["name"])
            if not ids or (not self.strict and rnd.random() < 0.05):
                return (max(ids) if ids else 0) + rnd.randint(1, 50)
            # often one of the first two: records pile up under a few parents (siblings
            # that a read sorts, merges and unique keys compare)
            return rnd.choice(ids[:2] if rnd.random() < 0.4 else ids)
        if kind == "list":
            n = rnd.choice([0, 1, 1, 2, 3]) if depth == 0 else rnd.randint(0, 1)
            return [self.of(tref["of"], None, depth + 1) for _ in range(n)]
        if kind == "struct":
            decl = self.ir["types"][tref["name"]]
            return {f: self.of(s["type"], s.get("constraints"), depth + 1) for f, s in decl["fields"].items()}
        raise SystemExit(f"sic verify: no values for {tref}")

    def scalar(self, name: str, c: dict):
        rnd = self.rnd
        if name in ("Text", "Date"):
            if name == "Date":
                return f"2026-01-{rnd.randint(1, 28):02d}"
            length = c.get("length") or {}
            edges = [n for n in (length.get("min", 1) - 1, length.get("min"), length.get("max"),
                                 (length.get("max") or 0) + 1) if n is not None and n >= 0 and n != 1]
            if edges and rnd.random() < 0.15:
                n = rnd.choice(edges)
                if not self.strict or (length.get("min", 0) <= n <= length.get("max", n)):
                    return "x" * n
            t = rnd.choice(self.texts)
            r = rnd.random()
            return (t.upper() if r < 0.12 else t.lower() if r < 0.22 else t.capitalize() if r < 0.3
                    else f" {t} " if r < 0.36 else t)
        if name == "Email":
            return rnd.choice(self.emails) if self.strict or rnd.random() < 0.95 else "not an email"
        if name in ("Integer", "Decimal"):
            low, high = c.get("min"), c.get("max")
            edges = [x for x in (low, high) if x is not None] + [x - 1 for x in (low,) if x is not None] \
                + [x + 1 for x in (high,) if x is not None]
            if edges and rnd.random() < 0.25:
                v = rnd.choice(edges)
                if not self.strict or ((low is None or v >= low) and (high is None or v <= high)):
                    return v
            start = low if low is not None else 0
            v = rnd.randint(start, start + 4)
            return v + rnd.choice([0, 0, 0.5, 0.25]) if name == "Decimal" else v
        if name == "Boolean":
            return rnd.random() < 0.5
        if name == "Timestamp":
            return self.time()
        if name == "Duration":
            return rnd.choice([0, 1, 60_000, 3_600_000, 86_400_000, 7 * 86_400_000, -60_000])
        raise SystemExit(f"sic verify: no values for {name}")


class Requests:
    """The next random request, from what the reference holds now."""

    def __init__(self, ir: dict, rnd: random.Random, reference: "Reference", together: bool = False):
        """together: now and then a few calls run at the same time (a project's backend)."""
        self.ir, self.rnd, self.ref, self.together = ir, rnd, reference, together
        self.calls = contract.calls(ir)
        self.allowed = contract.allowed(ir)
        self.ents = contract.entities(ir)
        self.edges = sic_edges.edges(ir)
        self.values = Values(ir, rnd, self.ids, self.known_times)
        self.order = order(ir)
        self.decks: dict[str, list] = {}
        self.pending: Step | None = None  # a request that follows the one just drawn

    # The edges of the spec (tools/sic_edges.py): values on them, from the data.

    def known_times(self) -> list[datetime]:
        """The timestamps the records hold."""
        rows = self.ref.driver.it.store.rows
        return [r[f] for e, f in self.edges.times for r in rows.get(e, {}).values() if isinstance(r.get(f), datetime)]

    def sibling(self, entity: str, field: str, near: list):
        """The value, as JSON, of field in a record of entity that points to one of the
        records near (a sibling: the same list, the same household), else in any record
        of entity; None when no record has one."""
        store = self.ref.driver.it.store
        rows = [r for r in store.rows.get(entity, {}).values() if r.get(field) is not None]
        close = [r for r in rows if set(refs_in(list(r.values()))) & set(near)]
        pool = close or rows
        if not pool:
            return None
        enc = R.Encoder(self.ref.driver.it, self.ents)
        return enc.value(self.ents[entity]["fields"][field], self.rnd.choice(pool)[field])

    def other_case(self, text: str) -> str:
        """The text in another case, when it has letters."""
        shapes = [x for x in (text.upper(), text.lower(), text.swapcase(), text.capitalize(), text.title())
                  if x != text]
        return self.rnd.choice(shapes) if shapes else text

    def edge_value(self, fields: list[tuple[str, str]], near: list, insensitive: bool):
        """A value already in the data for one of fields (entity, field), of a sibling
        first; in another case if the text is case-insensitive. NOPE when there is none."""
        entity, field = self.rnd.choice(fields)
        v = self.sibling(entity, field, near)
        if v is None:
            return NOPE
        return self.other_case(v) if insensitive and isinstance(v, str) else v

    def field_value(self, entity: str, field: str, spec: dict, near: list):
        """A value for a field of a record written directly."""
        key = (entity, field)
        if key in self.edges.ci_fields and self.rnd.random() < 0.35:
            v = self.edge_value([key], near, True)
            if v is not NOPE:
                return v
        elif key in self.edges.sort_fields and self.rnd.random() < 0.35:
            v = self.edge_value([key], near, False)
            if v is not NOPE:
                return v
        return self.values.of(spec["type"], spec.get("constraints"), big=key in self.edges.big_fields)

    def input_value(self, op: str, p: str, spec: dict, near: list):
        """A value for an input of an operation: a case-insensitive text often takes
        another case of a text of the same type in the data; an input named as a field an
        order sorts by, of its type, often takes a value of that field."""
        if (op, p) in self.edges.ci_inputs and self.rnd.random() < 0.35:
            alias = spec["type"].get("name") if spec["type"]["kind"] == "alias" else None
            same = [(e, f) for e, f in sorted(self.edges.ci_fields)
                    if alias is None or self.ir["entities"][e]["fields"][f]["type"].get("name") == alias]
            if same:
                v = self.edge_value(same, near, True)
                if v is not NOPE:
                    return v
        sorts = [(e, f) for e, f in sorted(self.edges.sort_fields) if f == p
                 and self.ir["entities"][e]["fields"][f]["type"].get("name") == spec["type"].get("name")]
        if sorts and self.rnd.random() < 0.3:
            v = self.edge_value(sorts, near, False)
            if v is not NOPE:
                return v
        compared = sorted(self.edges.compared.get((op, p), ()))
        if compared and self.rnd.random() < 0.3:
            v = self.edge_value(compared, [], False)
            if isinstance(v, str) and contract_time(v):
                v = show_time(R.parse_time(v, p) + timedelta(milliseconds=self.rnd.choice([0, 0, 1, -1])))
            if v is not NOPE:
                return v
        return self.values.of(spec["type"], spec.get("constraints"), big=(op, p) in self.edges.big_inputs)

    def boundary_now(self, scope: tuple[str, str], body=None) -> str | None:
        """A time on the edge of a comparison of the spec with now (`x < now - days(7)`):
        for a record (one for which the read's where changes there, when it can be told)
        or for the input's record, exactly there or 1 ms either side. None if there is
        none."""
        return self.boundary(scope, body)[0]

    def boundary(self, scope: tuple[str, str], body=None, anchors=None) -> tuple[str | None, bool]:
        """boundary_now (on the given anchors, by default all those of scope), and whether a
        record is on the edge of its read's where."""
        it = self.ref.driver.it
        found = []
        for a in self.edges.anchors.get(scope, []) if anchors is None else anchors:
            if a.root == "input":
                env = self.input_env(scope[1], body)
                if env is None:
                    continue
                try:
                    t = it.ev(a.field, env)
                except Exception:  # noqa: BLE001
                    continue
                if isinstance(t, datetime):
                    found.append((t - a.offset, True))
                continue
            row = a.sel["row"]
            for ref in it.store.all(a.sel["entity"]):
                try:
                    t = it.ev(a.field, {row: ref})
                except Exception:  # noqa: BLE001
                    continue
                if not isinstance(t, datetime):
                    continue
                t0, edge = t - a.offset, True
                if scope[0] == "schedule" and "where" in a.sel:
                    seen = set()
                    for d in (-1, 0, 1):
                        try:
                            seen.add(bool(it.eval(a.sel["where"], {"now": t0 + timedelta(milliseconds=d), row: ref})))
                        except Exception:  # noqa: BLE001
                            seen.add(None)
                    edge = len(seen) > 1
                found.append((t0, edge))
        edges = [t for t, edge in found if edge]
        pool = edges or [t for t, _ in found]
        if not pool:
            return None, False
        t = self.rnd.choice(pool) + timedelta(milliseconds=self.rnd.choice(NUDGE))
        return (show_time(t), bool(edges)) if run.MIN_TIME <= t <= run.MAX_TIME else (None, False)

    def edge_seed(self, a: sic_edges.Anchor) -> tuple[Step, datetime] | None:
        """When no record is on the edge of a schedule's read (the schedule itself takes
        them off: it expires the requests whose time has come): a record written
        directly that is, a copy of one of the read's entity in a state that puts it
        there, tried on the interpreter. (the seed, the instant of the edge) or None."""
        it = self.ref.driver.it
        if a.root == "input" or "where" not in a.sel:
            return None
        entity, row = a.sel["entity"], a.sel["row"]
        refs = it.store.all(entity)
        if not refs:
            return None
        rec = R.Encoder(it, self.ents).record(self.rnd.choice(refs))
        states = list(self.ents[entity]["states"] or [None])
        self.rnd.shuffle(states)
        for state in states:
            msg = {"seed": entity, "values": {k: v for k, v in rec.items() if k not in ("id", "state")},
                   "now": show_time(self.values.instant())}
            if state is not None:
                msg["state"] = state
            step = Step("seed", msg)
            snap = it.store.snapshot()
            try:
                answer = self.ref.send(step)
                if "ok" not in answer:
                    continue
                new = run.Ref(entity, answer["ok"])
                t0 = it.ev(a.field, {row: new}) - a.offset
                seen = {bool(it.eval(a.sel["where"], {"now": t0 + timedelta(milliseconds=d), row: new}))
                        for d in (-1, 0, 1)}
            except Exception:  # noqa: BLE001
                continue
            finally:
                it.store.restore(snap)
            if len(seen) > 1:
                return step, t0
        return None

    def input_env(self, name: str, body) -> dict | None:
        """{"input": the inputs as the operation reads them}, or None if they are not valid."""
        c = next((c for c in self.calls if c["name"] == name), None)
        if c is None or not isinstance(body, dict):
            return None
        it, op = self.ref.driver.it, self.ir["operations"][name]
        try:
            raw = R.decode_object(c["input"], body, "input")
            return {"input": {p: it.coerce(s["type"], raw.get(p, s.get("default")), s.get("constraints"), p)
                              for p, s in op["input"].items()}}
        except Exception:  # noqa: BLE001
            return None

    def draw(self, key: str, pool: list):
        """The next of a shuffled pool, reshuffled once used up: every broken value of
        a kind comes up within a few draws, rather than by luck."""
        deck = self.decks.get(key)
        if not deck:
            deck = self.decks[key] = list(pool)
            self.rnd.shuffle(deck)
        return deck.pop()

    def ids(self, entity: str) -> list[int]:
        return [r.id for r in self.ref.driver.it.store.all(entity)]

    def near_users(self, entity_ids: list) -> list[int]:
        """The users the given records lead to, a few references away: those most
        likely allowed to act on them (members of a household of a list, ...)."""
        store, found, seen = self.ref.driver.it.store, set(), set()
        frontier = list(entity_ids)
        for _ in range(4):
            nxt = []
            for ref in frontier:
                if ref in seen:
                    continue
                seen.add(ref)
                if ref.entity == "User":
                    found.add(ref.id)
                    continue
                row = store.rows.get(ref.entity, {}).get(ref.id)
                if row is not None:
                    nxt += refs_in(list(row.values()))
            frontier = nxt
        return sorted(found)

    def who(self, near: list[int] | None = None) -> dict:
        """The user and the time of a call: often a user near its records, now and then
        by email (as a login library would say), nobody, or one that is no User."""
        rnd = self.rnd
        users = self.ids("User")
        x = rnd.random()
        if near and x < 0.85:
            user = rnd.choice(near)
        elif x < 0.9 and users:
            user = rnd.choice(users)
        elif x < 0.95:
            user = None
        else:
            user = self.draw("user", [999999, "abc", -1, 1.5, True, 0, [1], {"email": "nobody@example.com"},
                                      {"email": 5}, {"email": "a@b.c", "id": 1}])
        if isinstance(user, int) and not isinstance(user, bool) and rnd.random() < 0.1:
            rows = self.ref.driver.it.store.rows.get("User", {})
            email = (rows.get(user) or {}).get("email")
            if isinstance(email, str) and sum(r.get("email") == email for r in rows.values()) == 1:
                user = {"email": email}
        now = self.draw("time", NEAR["time"]) if rnd.random() < 0.08 else show_time(self.values.instant())
        return {"user": user, "now": now}

    def seed(self, entity: str | None = None, broken: bool = False) -> Step:
        """A record written directly; broken: in one of a few ways, taken in turn."""
        rnd = self.rnd
        kind = self.draw("seed", ["entity", "state", "drop", "near", "extra", "values"]) if broken else None
        stateful = [e for e in self.ents if self.ir["entities"][e].get("states")]
        if kind == "state" and entity is None and stateful:
            entity = rnd.choice(stateful)  # a wrong state needs an entity with states
        if kind in ("drop", "near") and entity is None:
            entity, target = self.draw("seed:" + kind, [(e, f) for e in self.ents for f in self.ents[e]["fields"]])
        else:
            target = None
        entity = entity or rnd.choice(list(self.ents))
        decl = self.ir["entities"][entity]
        values = {}
        self.values.recent = []
        near: list = []
        for f, spec in decl["fields"].items():
            if "default" in spec and f != target and rnd.random() < 0.3:
                continue
            values[f] = self.field_value(entity, f, spec, near)
            near += [run.Ref(t["name"], i) for t, i in typed_ids(self.ir, spec["type"], values[f])]
        msg = {"seed": entity, "values": values}
        states = (decl.get("states") or {}).get("values")
        if states and rnd.random() < 0.7:
            msg["state"] = rnd.choice(states)
        target = target or (rnd.choice(list(values)) if values else None)
        if kind == "entity":
            msg["seed"] = rnd.choice(["Nope", entity.lower(), ""])
        elif kind == "state":
            msg["state"] = self.draw("state", ["nope", 3, None])
        elif kind == "drop" and target:
            values.pop(target)
        elif kind == "near" and target:
            k = self.ents[entity]["fields"][target]["k"]
            values[target] = self.draw(k, NEAR[k]) if k in NEAR else self.draw("weird", WEIRD)
        elif kind == "extra":
            values[rnd.choice(["extra", "id"])] = 1
        elif kind == "values":
            msg["values"] = rnd.choice([[], "x", None, {"nope": 1}])
        return Step("seed", msg)

    def call(self) -> Step:
        """An operation or a query: valid most of the time, otherwise broken in one of a
        few ways. A field to drop or to fill with a near miss is taken in turn among
        every input of every route, so each one is tried within a session."""
        rnd = self.rnd
        x = rnd.random()
        kind = "valid" if x < 0.8 else "drop" if x < 0.84 else "extra" if x < 0.86 else "near" if x < 0.96 else "body"
        pairs = [(c["name"], p) for c in self.calls for p in c["input"]]
        target = None
        if kind in ("drop", "near") and pairs:
            name, target = self.draw("call:" + kind, pairs)
            r = next(c for c in self.calls if c["name"] == name)
        else:
            r = rnd.choice(self.calls)
        op = self.ir["operations"][r["name"]]
        body = {}
        self.values.recent = []
        refs: list = []
        for p, spec in op["input"].items():
            if ("default" in spec or spec["type"].get("optional")) and p != target and rnd.random() < 0.3:
                continue
            body[p] = self.input_value(r["name"], p, spec, refs)
            refs += [run.Ref(t["name"], i) for t, i in typed_ids(self.ir, spec["type"], body[p])]
        near = self.near_users(refs)
        blank = not any(not (spec["type"].get("optional") or "default" in spec) for spec in op["input"].values())
        msg = {"call": r["name"], "input": body, **self.who(near)}
        if rnd.random() < 0.4 and ("call", r["name"]) in self.edges.anchors:
            msg["now"] = self.boundary_now(("call", r["name"]), body) or msg["now"]
        if kind == "drop" and target is not None:
            body.pop(target)
        elif kind == "extra":
            body[rnd.choice(["extra", "Input", "id"])] = 1
        elif kind == "near" and target is not None:
            k = r["input"][target]["k"]
            body[target] = self.draw(k, NEAR[k]) if k in NEAR and rnd.random() < 0.7 else self.draw("weird", WEIRD)
        elif kind == "body" and blank and rnd.random() < 0.5:
            if rnd.random() < 0.5:
                msg["input"] = None  # no input, as much as {}
            else:
                del msg["input"]
        elif kind == "body":
            msg["input"] = self.draw("input", INPUTS)
        return Step("call", msg)

    def allowed_step(self) -> Step:
        """An operation's permission alone: the inputs the permission reads, the others now and then;
        sometimes one of those it reads is missing or of the wrong type."""
        rnd = self.rnd
        r = rnd.choice(self.allowed)
        op = self.ir["operations"][r["name"]]
        body = {}
        self.values.recent = []
        for p, spec in op["input"].items():
            if p in r["needs"] or rnd.random() < 0.25:
                body[p] = self.values.of(spec["type"], spec.get("constraints"))
        if r["needs"] and rnd.random() < 0.1:
            p = rnd.choice(r["needs"])
            if rnd.random() < 0.5:
                body.pop(p)
            else:
                k = r["input"][p]["k"]
                body[p] = self.draw(k, NEAR[k]) if k in NEAR else self.draw("weird", WEIRD)
        near = self.near_users([run.Ref(t["name"], i) for p, v in body.items() if p in op["input"]
                                for t, i in typed_ids(self.ir, op["input"][p]["type"], v)])
        return Step("allowed", {"allowed": r["name"], "input": body, **self.who(near)})

    def batch(self) -> Step:
        """Two or three calls run at the same time, each drawn as call() draws one."""
        return Step("together", {"together": [self.call().msg for _ in range(self.rnd.choice([2, 2, 3]))]})

    def next(self) -> Step:
        rnd = self.rnd
        if self.pending is not None:
            step, self.pending = self.pending, None
            return step
        if self.together and rnd.random() < 0.05:
            return self.batch()
        x = rnd.random()
        if x < 0.72:
            return self.call()
        if x < 0.8 and self.allowed:
            return self.allowed_step()
        if x < 0.8:
            return self.call()
        if x < 0.88:
            return self.seed(broken=rnd.random() < 0.4)
        if x < 0.94 and self.ir["schedules"]:
            name = rnd.choice(list(self.ir["schedules"]) * 4 + ["Nope"])
            now = self.who()["now"]
            anchors = self.edges.anchors.get(("schedule", name))
            if anchors and rnd.random() < 0.8:
                a = rnd.choice(anchors)  # one comparison at a time: each gets its edge
                t, edge = self.boundary(("schedule", name), anchors=[a])
                prepared = self.edge_seed(a) if not edge else None
                if prepared:
                    # the record first, then the schedule on its edge
                    seed, t0 = prepared
                    t0 += timedelta(milliseconds=rnd.choice(NUDGE))
                    if run.MIN_TIME <= t0 <= run.MAX_TIME:
                        self.pending = Step("schedule", {"schedule": name, "now": show_time(t0)})
                        return seed
                now = t or now
            return Step("schedule", {"schedule": name, "now": now})
        odd = self.draw("odd", [{"call": "Nope", "input": {}}, {"allowed": "Nope", "input": {}}, {"schedule": ""},
                                {"call": 5}, {"seed": "Nope"}] + LINES)
        if isinstance(odd, str):
            return Step("odd", None, odd)
        return Step("odd", {**odd, **self.who()})

    def world(self):
        """Seeds for a few records of each entity, referenced records first, with valid
        values only, each tried first on the reference (a few tries, then the last one
        goes anyway). A generator: each seed sees the records of the ones before."""
        it = self.ref.driver.it
        for _ in range(3):
            for e in self.order:
                for _ in range(self.rnd.randint(1, 2)):
                    self.values.strict = True
                    try:
                        for _ in range(12):
                            step = self.seed(e)
                            snap = it.store.snapshot()
                            answer = self.ref.send(step)
                            it.store.restore(snap)
                            if "ok" in answer:
                                break
                        yield step
                    finally:
                        self.values.strict = False


def refs_in(v) -> list:
    if isinstance(v, run.Ref):
        return [v]
    if isinstance(v, run.Struct):
        return refs_in([x for _, x in v.items])
    if isinstance(v, (list, tuple)):
        return [r for x in v for r in refs_in(x)]
    if isinstance(v, dict):
        return refs_in(list(v.values()))
    return []


def typed_ids(ir: dict, tref: dict, v) -> list:
    """(entity type, id) for the ids in a JSON value of the given type."""
    kind = tref["kind"]
    if kind == "alias":
        return typed_ids(ir, ir["types"][tref["name"]]["base"], v)
    if kind == "entity" and isinstance(v, int) and not isinstance(v, bool):
        return [(tref, v)]
    if kind == "list" and isinstance(v, list):
        return [x for e in v for x in typed_ids(ir, tref["of"], e)]
    if kind == "struct" and isinstance(v, dict):
        fields = ir["types"][tref["name"]]["fields"]
        return [x for f, e in v.items() if f in fields for x in typed_ids(ir, fields[f]["type"], e)]
    return []


def order(ir: dict) -> list[str]:
    """The entities, each after those its required fields point to."""
    out, seen = [], set()

    def visit(e, path=()):
        if e in seen or e in path:
            return
        for s in ir["entities"][e]["fields"].values():
            t = s["type"]
            if t["kind"] == "entity" and not t.get("optional"):
                visit(t["name"], path + (e,))
        seen.add(e)
        out.append(e)

    for e in sorted(ir["entities"], key=lambda e: (e != "User", e)):
        visit(e)
    return out


# Who answers.

class Reference:
    """The interpreter behind the driver contract, in this process. sequence: ids taken
    in a failed transaction stay taken, as in Postgres (the reference of those drivers)."""

    def __init__(self, ir: dict, sequence: bool = False):
        self.name = "interpreter" + (" (ids as a sequence)" if sequence else "")
        self.ir, self.sequence = ir, sequence
        self.driver = R.Driver(ir, sequence)
        self.text_ids = False

    def send(self, step: Step) -> dict:
        return self.driver.line(step.line)

    def fresh(self) -> "Reference":
        return Reference(self.ir, self.sequence)

    def stop(self):
        pass


def program(cmd: list[str], env: dict | None = None) -> list[str]:
    """The command with its program found in the PATH it runs with (shutil.which): a clear
    error when it is not there, rather than the system's. As it is otherwise."""
    if not cmd or os.sep in cmd[0]:
        return cmd
    found = shutil.which(cmd[0], path=(env if env is not None else os.environ).get("PATH"))
    if found is None:
        raise FileNotFoundError(f"{cmd[0]} is not in the PATH: install it, or put its folder in the PATH")
    return [found, *cmd[1:]]


def spawn(cmd: list[str], **kw) -> subprocess.Popen:
    """A process in a group of its own: what it starts (a dev server, the server under
    tsx) is stopped with it (end)."""
    if os.name == "posix":
        kw["start_new_session"] = True
    return subprocess.Popen(program(cmd, kw.get("env")), **kw)


def end(proc: subprocess.Popen, wait: float = 10):
    """Stops a process from spawn and the processes it started: asks, then forces."""
    if os.name != "posix":
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=wait)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        return
    import signal

    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            break
        try:
            proc.wait(timeout=wait)
            break
        except subprocess.TimeoutExpired:
            continue
    proc.wait()


# How long a driver may take to start, and to answer one request (SIC_DRIVER_TIMEOUT,
# seconds): a driver that hangs is a failure, not a gate that waits for ever.
TIMEOUT = float(os.environ.get("SIC_DRIVER_TIMEOUT") or 120)


class Target:
    """A target's driver in its own process: one request per line on its stdin, one
    answer per line on its stdout (targets/driver/contract.py). It runs with SIC_DRIVER=1:
    the project's code knows the requests are sic's (its incidents hook keeps none)."""

    def __init__(self, name: str, cmd: list[str], cwd: Path | None, env: dict, url: str | None, ours: bool = True):
        """ours: the driver of a build of sic's (SIC_DRIVER=1); False for a program of the
        project that speaks the same lines (a production, in the tests)."""
        self.name, self.cmd, self.cwd, self.base_env, self.url, self.ours = name, cmd, cwd, env, url, ours
        e = dict(env)
        e.pop("SIC_DATABASE_URL", None)
        if url:
            e["SIC_DATABASE_URL"] = url
        if ours:
            e["SIC_DRIVER"] = "1"
        self.log = tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace")  # its stderr: the incidents and errors it reports
        if os.name == "posix":
            # the answers on a pipe of their own: stdout stays the project's, for its logs
            r, w = os.pipe()
            e["SIC_DRIVER_OUT"] = str(w)
            self.proc = spawn(cmd, cwd=cwd, env=e, stdin=subprocess.PIPE, stdout=self.log, stderr=self.log,
                              text=True, encoding="utf-8", errors="replace", bufsize=1, pass_fds=(w,))
            os.close(w)
            self.out = open(r, encoding="utf-8")
        else:
            self.proc = spawn(cmd, cwd=cwd, env=e, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=self.log, text=True, encoding="utf-8", errors="replace", bufsize=1)
            self.out = self.proc.stdout
        # its answers, read on a thread of their own: a wait has a limit
        self.lines: queue.Queue[str] = queue.Queue()
        self.reader = threading.Thread(target=self.pump, daemon=True)
        self.reader.start()
        line = self.next_line()
        try:
            first = json.loads(line)
            ready = first.get("ready")
        except (ValueError, AttributeError):
            first, ready = {}, None
        # the form of its ids: integers, or text ("ids": "text" on the ready line)
        self.text_ids = first.get("ids") == "text" if isinstance(first, dict) else False
        if ready != contract.PACK:
            raise SystemExit(f"sic verify: the {name} driver did not start: {line}{self.stderr()}")

    def pump(self):
        for line in self.out:
            self.lines.put(line)
        self.lines.put("")

    def next_line(self) -> str:
        """The next line of the driver; "" when it stopped or did not answer in time (then
        it is stopped)."""
        try:
            return self.lines.get(timeout=TIMEOUT)
        except queue.Empty:
            end(self.proc, 2)
            self.timed_out = True
            return ""

    def stderr(self) -> str:
        self.log.seek(0)
        return self.log.read()[-2000:]

    def send(self, step: Step) -> dict:
        try:
            self.proc.stdin.write(step.line + "\n")
            self.proc.stdin.flush()
            line = self.next_line()
        except (BrokenPipeError, OSError):
            line = ""
        if not line:
            if getattr(self, "timed_out", False):
                return {"error": "the driver did not answer", "detail": f"no answer in {TIMEOUT:.0f}s (SIC_DRIVER_TIMEOUT)",
                        "at": None}
            return {"error": "the driver stopped", "detail": self.stderr(), "at": None}
        try:
            answer = json.loads(line)
        except ValueError:
            return {"error": "not JSON", "detail": line[:200], "at": None}
        return answer if isinstance(answer, dict) else {"error": "not an answer", "detail": line[:200], "at": None}

    def fresh(self) -> "Target":
        return Target(self.name, self.cmd, self.cwd, self.base_env, self.url, self.ours)

    def stop(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            pass
        end(self.proc, 5)  # what it started, too (the server under tsx)
        self.reader.join(timeout=5)
        self.out.close()
        self.log.close()


DUMP = Step("dump", {"dump": None})


# Ids are opaque (docs/driver.md): each target numbers its records as it likes.

FAR = 10 ** 15  # an id no store has: where an id the other side has not got goes


def absent(i) -> str:
    """For a server with text ids: the id of a record it has not got."""
    return f"sic-absent-{i}"


def idkey(i):
    """Sorts ids of either form, integers first."""
    return (0, i, "") if isinstance(i, int) and not isinstance(i, bool) else (1, 0, str(i))


class Ids:
    """For one server, a bijection per entity between the interpreter's ids and the
    server's. Requests go to the server in its own ids, its answers and its data come
    back in the interpreter's. The pairs are learned from the data after each request:
    the records each side made are paired by their contents (references included, in
    the interpreter's ids), then by the order of their ids."""

    def __init__(self, ir: dict, text: bool = False):
        """text: the server's ids are text (the interpreter's are always integers)."""
        self.text = text
        self.ents = contract.entities(ir)
        self.calls = {c["name"]: c for c in contract.calls(ir)}
        self.allowed = {c["name"]: c for c in contract.allowed(ir)}
        self.logics = {c["name"]: c for c in contract.logics(ir)}
        self.srv: dict[str, dict[int, int]] = {}  # entity -> interpreter id -> server id
        self.ref: dict[str, dict[int, int]] = {}  # entity -> server id -> interpreter id

    def copy(self) -> "Ids":
        """The same pairs, to learn on without changing these."""
        new = copy.copy(self)
        new.srv = {e: dict(m) for e, m in self.srv.items()}
        new.ref = {e: dict(m) for e, m in self.ref.items()}
        return new

    def logic_id(self, entity: str, i, back: bool = False):
        """A `logic` request carries its records whole, with the interpreter's ids, which
        no store has given: to a server with text ids they go as text, and back."""
        if back:
            return int(i) if isinstance(i, str) and re.fullmatch(r"-?\d+", i) else i
        return str(i) if self._id(i) else i

    @staticmethod
    def _id(v) -> bool:
        return isinstance(v, int) and not isinstance(v, bool)

    def to_server(self, entity: str, i):
        if self.text:
            return self._to_text(entity, i)
        if isinstance(i, float) and math.isfinite(i) and i.is_integer() and abs(i) <= contract.MAX_INT:
            # 1.0 is the id 1 to the interpreter (an integer may be written so): paired the same
            return float(self.to_server(entity, int(i)))
        if not self._id(i):
            return i
        if i in self.srv.get(entity, {}):
            return self.srv[entity][i]
        return i if i not in self.ref.get(entity, {}) else FAR + i

    def _to_text(self, entity: str, v):
        """A reference of the interpreter's for a server with text ids: what the interpreter
        reads as an id goes to the paired id or to one the server has not got; what it
        rejects goes as something the server rejects too (not a string)."""
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return [v] if isinstance(v, str) else v
        if isinstance(v, float) and not (math.isfinite(v) and v.is_integer()):
            return v
        if abs(int(v)) > contract.MAX_INT:
            return v
        i = int(v)
        return self.srv.get(entity, {}).get(i, absent(i))

    def _srv_id(self, j) -> bool:
        return isinstance(j, str) if self.text else self._id(j)

    def to_ref(self, entity: str, i):
        if not self._srv_id(i):
            return i
        if i in self.ref.get(entity, {}):
            return self.ref[entity][i]
        if self.text:
            return i  # an id the interpreter has not got: no integer of its own is equal to it
        return i if i not in self.srv.get(entity, {}) else FAR + i

    def walk(self, w: dict, v, f):
        """v, of the wire type w, with each id passed through f(entity, id)."""
        if v is None:
            return v
        k = w["k"]
        if k == "ref":
            return f(w["entity"], v)
        if k == "record" and isinstance(v, dict):
            return self.record(w["entity"], v, f)
        if k == "list" and isinstance(v, list):
            return [self.walk(w["of"], x, f) for x in v]
        if k == "struct" and isinstance(v, dict):
            return {n: self.walk(w["fields"][n], x, f) if n in w["fields"] else x for n, x in v.items()}
        return v

    def record(self, entity: str, r: dict, f) -> dict:
        fields = self.ents[entity]["fields"]
        return {n: f(entity, x) if n == "id" else self.walk(fields[n], x, f) if n in fields else x
                for n, x in r.items()}

    def step(self, step: Step) -> Step:
        """The request in the server's ids (as it is, when it has none)."""
        m = step.msg
        if not isinstance(m, dict):
            return step
        new = dict(m)
        if self._id(m.get("user")) or isinstance(m.get("user"), float):
            new["user"] = self.to_server("User", m["user"])  # 1.0 is the user 1 to the interpreter
        elif self.text and isinstance(m.get("user"), str):
            new["user"] = [m["user"]]  # not an id for the interpreter, not one for the server
        if step.kind == "seed" and m.get("seed") in self.ents and isinstance(m.get("values"), dict):
            fields = self.ents[m["seed"]]["fields"]
            new["values"] = {n: self.walk(fields[n], x, self.to_server) if n in fields else x
                             for n, x in m["values"].items()}
        elif step.kind in ("call", "allowed") and isinstance(m.get("input"), dict):
            c = (self.calls if step.kind == "call" else self.allowed).get(step.name)
            if c:
                new["input"] = {n: self.walk(c["input"][n], x, self.to_server) if n in c["input"] else x
                                for n, x in m["input"].items()}
        elif step.kind == "together" and isinstance(m.get("together"), list):
            new["together"] = [self.step(Step("call", c)).msg if isinstance(c, dict) else c for c in m["together"]]
        elif step.kind == "logic" and self.text and isinstance(m.get("input"), dict) and step.name in self.logics:
            c = self.logics[step.name]
            new["input"] = {n: self.walk(c["input"][n], x, self.logic_id) if n in c["input"] else x
                            for n, x in m["input"].items()}
        line = json.dumps(new, ensure_ascii=False)
        return step if line == step.line else Step(step.kind, new, line)

    def answer(self, step: Step, answer: dict) -> dict:
        """The server's answer in the interpreter's ids."""
        if "ok" not in answer or answer["ok"] is None:
            return answer
        if step.kind == "seed" and isinstance(step.msg, dict) and step.msg.get("seed") in self.ents:
            return {**answer, "ok": self.to_ref(step.msg["seed"], answer["ok"])}
        if step.kind == "together" and isinstance(answer["ok"], list) and isinstance(step.msg.get("together"), list):
            return {**answer, "ok": [self.answer(Step("call", c), a) if isinstance(c, dict) and isinstance(a, dict) else a
                                     for c, a in zip(step.msg["together"], answer["ok"])]}
        if step.kind == "logic" and self.text and step.name in self.logics:
            return {**answer, "ok": self.walk(self.logics[step.name]["output"], answer["ok"],
                                              lambda e, i: self.logic_id(e, i, back=True))}
        c = self.calls.get(step.name) if step.kind == "call" else None
        if c and c["output"]:
            return {**answer, "ok": self.walk(c["output"], answer["ok"], self.to_ref)}
        return answer

    def learn(self, ref: dict, srv: dict) -> None:
        """Pairs the records the two sides made since the last time; forgets the pairs whose
        records are gone from both."""
        if not isinstance(ref, dict) or not isinstance(srv, dict):
            return
        for entity in self.ents:
            r_ids = {x["id"] for x in ref.get(entity) or [] if isinstance(x, dict)}
            s_ids = {x["id"] for x in srv.get(entity) or [] if isinstance(x, dict)}
            pairs = self.srv.setdefault(entity, {})
            for i, j in list(pairs.items()):
                if i not in r_ids and j not in s_ids:
                    del pairs[i]
                    self.ref[entity].pop(j, None)
        while True:
            paired = 0
            for entity in self.ents:
                paired += self._pair(entity, ref.get(entity) or [], srv.get(entity) or [], by_order=False)
            if not paired:
                break
        for entity in self.ents:
            self._pair(entity, ref.get(entity) or [], srv.get(entity) or [], by_order=True)

    def _pair(self, entity: str, ref: list, srv: list, by_order: bool) -> int:
        pairs, back = self.srv.setdefault(entity, {}), self.ref.setdefault(entity, {})
        new_r = sorted((x for x in ref if isinstance(x, dict) and x.get("id") not in pairs), key=lambda x: idkey(x["id"]))
        new_s = sorted((x for x in srv if isinstance(x, dict) and x.get("id") not in back), key=lambda x: idkey(x["id"]))
        if not new_r or not new_s:
            return 0
        if by_order:
            groups = [(new_r, new_s)]
        else:
            # contents, references in the interpreter's ids; one not paired yet: unknown
            known_r = lambda e, i: i if i in self.srv.get(e, {}) else "?"  # noqa: E731
            known_s = lambda e, i: self.ref[e][i] if i in self.ref.get(e, {}) else "?"  # noqa: E731

            def key(x, f):
                return json.dumps({n: v for n, v in self.record(entity, x, f).items() if n != "id"}, sort_keys=True)

            by_r: dict[str, list] = {}
            for x in new_r:
                by_r.setdefault(key(x, known_r), []).append(x)
            by_s: dict[str, list] = {}
            for x in new_s:
                by_s.setdefault(key(x, known_s), []).append(x)
            groups = [(by_r[k], by_s[k]) for k in by_r if k in by_s and "\"?\"" not in k]
        n = 0
        for rs, ss in groups:
            for a, b in zip(rs, ss):
                pairs[a["id"]], back[b["id"]] = b["id"], a["id"]
                n += 1
        return n

    def linked(self, ir: dict) -> str | None:
        """D40: the ids a target gives the records of an unlinkable entity must not follow
        the order they were made in, which the interpreter's ids follow. With 8 records
        or more, ids in that order by chance are less likely than 1 in 40000."""
        for entity, e in ir["entities"].items():
            pairs = self.srv.get(entity) or {}
            if not e.get("unlinkable") or len(pairs) < 8:
                continue
            ids = [pairs[i] for i in sorted(pairs)]
            if all(idkey(a) < idkey(b) for a, b in zip(ids, ids[1:])):
                return (f"the ids of {entity}, which is unlinkable, follow the order its {len(ids)} records "
                        f"were made in: {ids[:8]}...")
        return None

    def dump(self, srv) -> object:
        """The server's data in the interpreter's ids, each entity's records by id."""
        if not isinstance(srv, dict):
            return srv
        out = {}
        for entity, rows in srv.items():
            if entity in self.ents and isinstance(rows, list):
                rows = sorted((self.record(entity, x, self.to_ref) if isinstance(x, dict) else x for x in rows),
                              key=lambda x: idkey(x.get("id", 0)) if isinstance(x, dict) else idkey(0))
            out[entity] = rows
        return out


def exchange(server, ids: Ids, step, ref_dump: dict):
    """Sends step to the server, in its ids, then asks for its data: (answer, dump), both
    in the interpreter's ids."""
    if isinstance(step, Step):
        raw = server.send(ids.step(step))
        shown = step
    else:  # sic fix's Replay puts its steps in the server's ids, and keeps them
        raw = server.send(step)
        shown = server.sent[-1]
    dump = server.send(DUMP)
    if isinstance(dump.get("ok"), dict):
        ids.learn(ref_dump, dump["ok"])
        dump = {"ok": ids.dump(dump["ok"])}
    return ids.answer(shown, raw), dump


def by_id(dump):
    """The interpreter's data with each entity's records by id, to compare."""
    if not isinstance(dump, dict):
        return dump
    return {e: sorted(rows, key=lambda x: x.get("id", 0)) if isinstance(rows, list) else rows for e, rows in dump.items()}


# What must hold.

class Properties:
    """The properties every target keeps, the interpreter included."""

    def __init__(self, ir: dict):
        self.ir = ir
        self.ents = contract.entities(ir)
        self.transitions = {e: {(f, t["to"]) for t in d["states"]["transitions"].values() for f in t["from"]}
                            for e, d in ir["entities"].items() if d.get("states")}

    def answer(self, step: Step, answer: dict) -> str | None:
        code = answer.get("error")
        if "ok" not in answer and not isinstance(code, str):
            return f"it answered {fmt(answer)}, neither ok nor an error"
        if code == "internal":
            return f"it failed with internal ({answer.get('detail')})"
        if step.kind == "together" and isinstance(answer.get("ok"), list) and isinstance(step.msg, dict):
            # each call as if alone; a retried one wrote nothing, and says nothing more
            for k, (c, a) in enumerate(zip(step.msg.get("together") or [], answer["ok"])):
                if isinstance(c, dict) and (not isinstance(a, dict) or a.get("error") != "retry"):
                    problem = self.answer(Step("call", c), a if isinstance(a, dict) else {"ok?": a})
                    if problem:
                        return f"call {k + 1} of those run together: {problem}"
            return None
        if step.kind == "allowed" and step.name in self.ir["operations"]:
            if code is not None:
                if code not in set(contract.ALLOWED_ERRORS) | DRIVER:
                    return (f"allowed {step.name} failed with {code!r} "
                            f"({', '.join(sorted(set(contract.ALLOWED_ERRORS) | DRIVER))} expected)")
            elif not isinstance(answer["ok"], bool):
                return f"allowed {step.name} answered {fmt(answer)}, not true or false"
            return None
        if step.kind == "call" and code is not None:
            op = self.ir["operations"].get(step.name)
            allowed = set(op["errors"] if op else []) | DRIVER
            if code not in allowed:
                return f"{step.name} failed with {code!r}, which it does not declare ({', '.join(sorted(allowed))})"
            # an error of the operation's own rules names the rule (docs/observability.md);
            # invalid_input may come from the driver, before the operation runs
            if code not in DRIVER and not answer.get("at"):
                return f"{step.name} failed with {code!r} without naming the rule that rejected (no \"at\")"
        return None

    def change(self, step: Step, answer: dict, before: dict, after: dict) -> str | None:
        if before is None or after is None:
            return None
        failed = "error" in answer
        if failed and before != after:
            return f"a request that failed ({answer['error']}) changed the data: {diff(before, after)}"
        if step.kind == "allowed" and before != after:
            return f"allowed {step.name} changed the data: {diff(before, after)}"
        op = self.ir["operations"].get(step.name) if step.kind == "call" else None
        if op and op["kind"] == "query" and before != after:
            return f"the query {step.name} changed the data: {diff(before, after)}"
        if step.kind in ("call", "schedule") and not failed:
            for entity, allowed in self.transitions.items():
                old = {r["id"]: r["state"] for r in before.get(entity, [])}
                for r in after.get(entity, []):
                    if r["id"] in old and old[r["id"]] != r["state"] and (old[r["id"]], r["state"]) not in allowed:
                        return (f"{entity}#{r['id']} went from {old[r['id']]} to {r['state']}, "
                                f"and no transition of {entity} does that")
        return None

    def data(self, dump) -> str | None:
        """The dump as records of an interpreter: types, constraints, references, keys,
        invariants."""
        if not isinstance(dump, dict) or set(dump) != set(self.ents):
            return f"the dump is not one list of records per entity: {str(dump)[:200]}"
        it = run.Interpreter(self.ir)
        raw = []
        for entity, records in dump.items():
            e = self.ents[entity]
            for rec in records:
                fields = {f: {**w, "default": False} for f, w in e["fields"].items()}
                try:
                    values = R.decode_object({**fields, "id": {"k": "int"}, "state": {"k": "text", "opt": True}},
                                                     rec, f"{entity}")
                except run.SpecError as x:
                    return f"{entity} record {str(rec)[:200]}: {x.detail}"
                row = {f: values.get(f) for f in e["fields"]}
                if e["states"]:
                    if rec.get("state") not in e["states"]:
                        return f"{entity}#{rec.get('id')} has state {rec.get('state')!r}"
                    row["state"] = rec["state"]
                it.store.rows.setdefault(entity, {})[values["id"]] = row
                raw.append((entity, values["id"], row))
        for entity, i, row in raw:
            for f, s in self.ir["entities"][entity]["fields"].items():
                try:
                    row[f] = it.coerce(s["type"], row[f], s.get("constraints"), f"{entity}#{i}.{f}")
                except run.SpecError as x:
                    return x.detail
        try:
            it.check_constraints()
        except run.SpecError as x:
            return x.detail
        return None


def diff(before: dict, after: dict) -> str:
    out = []
    for entity in sorted(set(before) | set(after)):
        if (entity in before) != (entity in after):
            # a driver of another build (another project's binary) gives other entities
            out.append(f"{entity}: {'no such entity in its data' if entity in before else 'not an entity of the spec'}")
            continue
        a = {r["id"]: r for r in before.get(entity, [])}
        b = {r["id"]: r for r in after.get(entity, [])}
        for i in sorted(set(a) | set(b)):
            if a.get(i) != b.get(i):
                out.append(f"{entity}#{i}: {a.get(i)} -> {b.get(i)}")
    return "; ".join(out)[:600]


def unordered(ir: dict) -> set[str]:
    """The calls whose list answer is a set: they return a read `all` without order_by
    (docs/syntax.md). A target may give it in any order: its ids, and so the order of its
    records, need not follow the interpreter's (D34, D40)."""
    def loose(steps) -> bool:
        for s in steps or []:
            read = s.get("read") or {}
            if s.get("op") == "return" and read.get("mode") == "all" and not read.get("order_by"):
                return True
            if loose(s.get("then")) or loose(s.get("else")):
                return True
        return False
    return {n for n, op in ir["operations"].items() if loose(op["steps"])}


def agree(expected: dict, got: dict, loose: bool = False) -> bool:
    if "error" in expected:
        # the same error, from the same rule of the spec
        return got.get("error") == expected["error"] and got.get("at") == expected.get("at")
    if "ok" not in got or "error" in got:
        return False
    if loose and isinstance(got["ok"], list) and isinstance(expected["ok"], list):
        key = lambda x: json.dumps(x, sort_keys=True)  # noqa: E731
        return sorted(got["ok"], key=key) == sorted(expected["ok"], key=key)
    return got["ok"] == expected["ok"]


_UNORDERED: dict[int, set[str]] = {}


def loose_for(ir: dict, step) -> bool:
    if id(ir) not in _UNORDERED:
        _UNORDERED[id(ir)] = unordered(ir)
    return getattr(step, "kind", None) == "call" and getattr(step, "name", None) in _UNORDERED[id(ir)]


# A session.

class Failure:
    def __init__(self, who: str, step: int, kind: str, message: str):
        self.who, self.step, self.kind, self.message = who, step, kind, message


def count(stats: dict | None, step: Step, answer: dict, compared: bool) -> None:
    """What a session sent and got, for the summary line."""
    if stats is None:
        return
    failed = "error" in answer
    stats["sent"] = stats.get("sent", 0) + 1
    stats["errors"] = stats.get("errors", 0) + failed
    stats["ruled"] = stats.get("ruled", 0) + (failed and bool(answer.get("at")))
    stats["compared"] = stats.get("compared", 0) + compared
    key = f"{step.kind}:" + (str(answer["error"]) if failed else "ok")
    codes = stats.setdefault("codes", {})
    codes[key] = codes.get(key, 0) + 1


def together(i: int, step: Step, reference, server, ids: Ids, props: Properties):
    """Calls run at the same time on the server: its answers and its data must be those of
    some serial order of the calls it did not give up (retry) on the interpreter. Each
    order is tried (there are at most 3 calls: 6 orders); the reference is left in the one
    that matches. (failure or None, the reference's data, the server's data)."""
    calls = step.msg["together"]
    inner = [Step("call", c) for c in calls]
    raw = server.send(ids.step(step))
    s_dump = server.send(DUMP)
    answers = raw.get("ok")
    if not (isinstance(answers, list) and len(answers) == len(calls) and all(isinstance(a, dict) for a in answers)):
        expected = reference.send(step)
        return (Failure(server.name, i, "differs", f"answered {fmt(raw)} to {len(calls)} calls run together "
                                                   f"(a list of {len(calls)} answers expected); the interpreter, "
                                                   f"one after the other: {fmt(expected)}"),
                reference.send(DUMP)["ok"], None)
    it = reference.driver.it
    snap = it.store.snapshot()
    rest = [k for k, a in enumerate(answers) if a.get("error") != "retry"]
    first = None
    for order in itertools.permutations(rest):
        trial = ids.copy()
        expected: list = [{"error": "retry"}] * len(calls)
        for k in order:
            expected[k] = reference.driver.handle(calls[k])
        e_dump = reference.driver.dump()
        got_dump = s_dump
        if isinstance(s_dump.get("ok"), dict):
            trial.learn(e_dump, s_dump["ok"])
            got_dump = {"ok": trial.dump(s_dump["ok"])}
        got = [trial.answer(s, a) for s, a in zip(inner, answers)]
        wrong = next((k for k in rest if not agree(expected[k], got[k], loose_for(props.ir, inner[k]))), None)
        if wrong is None and got_dump == {"ok": by_id(e_dump)}:
            ids.srv, ids.ref = trial.srv, trial.ref
            problem = props.answer(step, {"ok": expected}) or props.data(e_dump)
            if problem:
                return Failure(reference.name, i, "property", problem), e_dump, got_dump["ok"]
            problem = props.answer(step, {"ok": got})
            if problem:
                return Failure(server.name, i, "property", problem), e_dump, got_dump["ok"]
            return None, e_dump, got_dump["ok"]
        if first is None:
            first = (wrong, expected, got, e_dump, got_dump)
        it.store.restore(snap)
    wrong, expected, got, e_dump, got_dump = first
    why = (f"in the order of the requests, call {wrong + 1} ({calls[wrong].get('call')}) answered {fmt(got[wrong])}, "
           f"the interpreter {fmt(expected[wrong])}" if wrong is not None else
           "in the order of the requests, its data after them differs from the interpreter's: "
           + (diff(e_dump, got_dump["ok"]) if isinstance(got_dump.get("ok"), dict) else fmt(got_dump)))
    retried = len(calls) - len(rest)
    return (Failure(server.name, i, "differs",
                    f"{len(calls)} calls run together ({retried} retried): no serial order of the "
                    f"{len(rest)} not retried gives its answers and its data; {why}"), e_dump, None)


def play(steps, reference, server, props: Properties, stop_at_first: bool = True, *,
         done: list | None = None, stats: dict | None = None, linked: bool = False):
    """Sends the steps to the reference and to the server (None: the reference alone).
    Returns the first failure, or None. kind: 'differs' or 'property'. steps may be any
    iterable, drawn one by one after the one before is played (a session's generator,
    which reads the reference); done collects the steps played; stats counts them;
    linked: the ids of an unlinkable entity must not follow the interpreter's (D40)."""
    before = {"ref": None, "srv": None}
    ids = Ids(props.ir, text=getattr(server, "text_ids", False))
    for i, step in enumerate(steps):
        if done is not None:
            done.append(step)
        if (server and step.kind == "together" and isinstance(step.msg.get("together"), list)
                and all(isinstance(c, dict) for c in step.msg["together"])):
            f, e_dump, s_dump = together(i, step, reference, server, ids, props)
            count(stats, step, {"ok": None}, True)
            if f:
                return f
            before = {"ref": e_dump, "srv": s_dump}
            continue
        expected = reference.send(step)
        e_dump = reference.send(DUMP)["ok"]
        count(stats, step, expected, bool(server))
        for who, ans, dump, key in [(reference.name, expected, e_dump, "ref")] + (
                [(server.name, None, None, "srv")] if server else []):
            if key == "srv":
                ans, dump = exchange(server, ids, step, e_dump)
                if not agree(expected, ans, loose_for(props.ir, step)):
                    return Failure(server.name, i, "differs",
                                   f"answered {fmt(ans)}, the interpreter {fmt(expected)}")
                if dump != {"ok": by_id(e_dump)}:
                    return Failure(server.name, i, "differs",
                                   f"its data after the request differs from the interpreter's: "
                                   f"{diff(e_dump, dump['ok']) if isinstance(dump.get('ok'), dict) else fmt(dump)}")
                if linked and ids.linked(props.ir):
                    return Failure(server.name, i, "differs", ids.linked(props.ir))
                dump = dump["ok"]
            # the data's properties once: the server's data are the interpreter's by now, and
            # data that did not change still have them
            checked = key == "srv" or step.kind == "dump" or dump == before[key]
            problem = (props.answer(step, ans) or props.change(step, ans, before[key], dump)
                       or (None if checked else props.data(dump)))
            if problem:
                return Failure(who, i, "property", problem)
            before[key] = dump
    return None


def fmt(answer: dict) -> str:
    return json.dumps(answer, ensure_ascii=False)[:300]


def shrink(steps: list[Step], failure: Failure, make, props: Properties, seconds: float, **opts) -> list[Step]:
    """The shortest sublist of steps that still fails the same way at its last step
    (ddmin on the steps before the failing one), within the time budget. make() gives
    a fresh (reference, server) pair; opts go to play."""
    deadline = time.monotonic() + seconds

    def fails(candidate: list[Step]) -> bool:
        reference, server = make()
        try:
            f = play(candidate, reference, server, props, **opts)
        finally:
            if server:
                server.stop()
        return f is not None and f.kind == failure.kind and f.step == len(candidate) - 1

    prefix, last = steps[:failure.step], steps[failure.step]
    n = 2
    while prefix and time.monotonic() < deadline:
        size = -(-len(prefix) // n)
        chunks = [(i, min(i + size, len(prefix))) for i in range(0, len(prefix), size)]
        for a, b in chunks:
            if time.monotonic() >= deadline:
                break
            candidate = prefix[:a] + prefix[b:]
            if fails(candidate + [last]):
                prefix, n = candidate, max(n - 1, 2)
                break
        else:
            if size == 1:
                break
            n = min(len(prefix), n * 2)
    return prefix + [last]


# The example a failure becomes.

def snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def example(ir: dict, steps: list[Step], seed: int, title: str | None = None) -> str | None:
    """The steps as an example of the spec: seeds become given, the last request when,
    the interpreter's answer then. None when the steps do not fit that shape."""
    *seeds, last = steps
    if last.kind not in ("call", "schedule") or any(s.kind != "seed" for s in seeds):
        return None
    reference = Reference(ir)
    names: dict[int, str] = {}
    given = []
    for s in seeds:
        answer = reference.send(s)
        if "ok" not in answer:
            return None
        body = s.msg
        entity = body["seed"]
        alias = f"{snake(entity)}_{answer['ok']}"
        names[answer["ok"]] = alias
        decl = ir["entities"][entity]
        values = {f: data(ir, decl["fields"][f]["type"], v, names) for f, v in (body.get("values") or {}).items()
                  if v is not None}
        if "state" in body and body["state"] is not None:
            values["state"] = body["state"]
        given.append({"create": entity, "as": alias, "set": values})
    user = last.msg.get("user")
    if user is not None and (isinstance(user, bool) or not isinstance(user, int) or user not in names):
        return None
    now = last.msg.get("now")
    try:
        R.parse_time(now, "now")
    except run.SpecError:
        return None
    before = reference.send(DUMP)["ok"]
    answer = reference.send(last)
    after = reference.send(DUMP)["ok"]
    lines = [f"example: {title or f'found by sic verify (seed {seed})'}", "given:"]
    for g in given:
        lines += [f"  - create: {g['create']}", f"    as: {g['as']}", f"    set: {yaml_flow(g['set'])}"]
    if user is not None:
        lines.append(f"actor: {names[user]}")
    lines.append(f'now: "{now}"')
    if last.kind == "allowed":  # a permission asked alone: no example says that
        return None
    if last.kind == "schedule":
        if last.name not in ir["schedules"]:
            return None
        lines += ["when:", f"  schedule: {last.name}"]
    else:
        body = last.msg.get("input")
        body = {} if body is None else body
        if not isinstance(body, dict) or last.name not in ir["operations"]:
            return None
        op = ir["operations"][last.name]
        if any(k not in op["input"] for k in body):
            return None
        args = {k: data(ir, op["input"][k]["type"], v, names) for k, v in body.items() if v is not None}
        if any(a is NOPE for a in args.values()):
            return None
        lines += ["when:", f"  call: {last.name}", f"  with: {yaml_flow(args)}"]
    if "error" in answer:
        lines += ["then:", f"  error: {answer['error']}"]
        return "\n".join(lines)
    checks = []
    for entity in ir["entities"]:
        a = {r["id"]: r for r in before.get(entity, [])}
        b = {r["id"]: r for r in after.get(entity, [])}
        if len(a) != len(b):
            checks += [f"  - count: {entity}", f"    equals: {len(b)}"]
        for i, rec in b.items():
            if i not in a or i not in names:
                continue
            for f, v in rec.items():
                if f != "id" and v != a[i].get(f):
                    checks.append(f"  - expect: {expectation(ir, entity, names[i], f, v, names)}")
        for i in a:
            if i not in b and i in names:
                row = snake(entity)
                checks += [f"  - none: {entity}", f"    where: {row} == {names[i]}"]
    if not checks:
        checks.append(f"  - count: {next(iter(ir['entities']))}\n    equals: {len(after.get(next(iter(ir['entities'])), []))}")
    lines += ["then:"] + checks
    return "\n".join(lines)


NOPE = object()


def data(ir: dict, tref: dict, v, names: dict):
    """A JSON value as example data: records by their alias."""
    kind = tref["kind"]
    if kind == "alias":
        return data(ir, ir["types"][tref["name"]]["base"], v, names)
    if kind == "entity":
        return names.get(v, NOPE) if isinstance(v, int) else NOPE
    if kind == "scalar" and tref["name"] == "Duration" and isinstance(v, int):
        return duration_text(v)
    if kind == "list" and isinstance(v, list):
        return [data(ir, tref["of"], x, names) for x in v]
    if kind == "struct" and isinstance(v, dict):
        fields = ir["types"][tref["name"]]["fields"]
        return {k: data(ir, fields[k]["type"], x, names) if k in fields else x for k, x in v.items()}
    return v


def duration_text(ms: int):
    """Milliseconds as example data: 5400000 -> '90 minutes' (NOPE below a minute)."""
    for unit, size in (("week", 604_800_000), ("day", 86_400_000), ("hour", 3_600_000), ("minute", 60_000)):
        if ms % size == 0 and ms > 0:
            n = ms // size
            return f"{n} {unit}{'s' if n != 1 else ''}"
    return NOPE


def yaml_flow(v) -> str:
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k}: {yaml_flow(x)}" for k, x in v.items()) + " }" if v else "{}"
    if isinstance(v, list):
        return "[" + ", ".join(yaml_flow(x) for x in v) + "]"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str) and (re.fullmatch(r"[A-Za-z_][\w.@-]*", v) and v.lower() not in ("true", "false", "null", "yes", "no", "on", "off")):
        return v
    if v is NOPE:
        return "?"
    return json.dumps(v, ensure_ascii=False)


def expectation(ir: dict, entity: str, alias: str, field: str, v, names: dict) -> str:
    if field == "state":
        return f'{alias}.state == "{v}"'
    t = ir["entities"][entity]["fields"][field]["type"]
    base = ir["types"][t["name"]]["base"] if t["kind"] == "alias" else t
    if v is None:
        return f"!has({alias}.{field})"
    if base["kind"] == "scalar" and base["name"] == "Timestamp":
        return f"has({alias}.{field})"
    if base["kind"] == "entity":
        return f"{alias}.{field} == {names.get(v, v)}"
    if base["kind"] == "list" and base["of"]["kind"] == "entity":
        return f"same_elements({alias}.{field}, [{', '.join(str(names.get(x, x)) for x in v)}])"
    if isinstance(v, dict):
        return " && ".join(f"{alias}.{field}.{k} == {json.dumps(x)}" for k, x in v.items())
    return f"{alias}.{field} == {json.dumps(v, ensure_ascii=False)}"


# Building the targets.

class Build:
    """A target with its driver, in <project>/.sic/verify/<target>. How it builds, runs
    its examples and starts its driver, its pack says (docs/targets.md): sic does not
    know which pack it is."""

    def __init__(self, project: Path, ir: dict, target: str, env: dict):
        import sic

        self.project, self.target = project, target
        self.ir = copy.deepcopy(ir)
        self.mod = sic.load_pack(target, ir, project=project)
        self.env = getattr(self.mod, "tool_env", lambda e: e)(dict(env))
        self.fragments, self.problems = sic.read_lock(project, ir, target, self.mod.PACK)
        self.dir = project / ".sic" / "verify" / target

    def write(self):
        import sic_native

        files = sic_native.files(self.project, self.ir, self.target, self.mod, self.fragments)
        keep = getattr(self.mod, "KEEP", set())
        if self.dir.exists():
            for child in self.dir.iterdir():
                if child.name not in keep:
                    shutil.rmtree(child) if child.is_dir() and not child.is_symlink() else child.unlink()
        for rel, content in files.items():
            sic_native.write(self.dir / rel, content)

    def sh(self, cmd, env=None, timeout=900):
        env = env or self.env
        return subprocess.run(program(cmd, env), cwd=self.dir, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, timeout=timeout)

    def errors(self, tool: str, output: str, again: str, blocks: list[str] | None = None) -> str:
        return compiler_errors(tool, output, self.dir, again, blocks)

    def compile(self) -> str | None:
        """None, or why it does not build."""
        if self.problems:
            return "\n".join(self.problems)
        for program, what in getattr(self.mod, "NEEDS", {}).items():
            if shutil.which(program, path=self.env.get("PATH")) is None:
                return f"{program} is not in the PATH: the {self.target} target needs {what} to build and run"
        self.write()
        return self.mod.compile(self)

    def examples(self, url: str | None) -> tuple[bool, str]:
        return self.mod.examples(self, {**self.env, "SIC_DATABASE_URL": url} if url else self.env)

    def driver(self, store: str, url: str | None) -> Target:
        cmd, cwd = self.mod.driver(self)
        return Target(f"{self.target}/{store}", cmd, cwd, self.env, url)


# The command.

def verify(project: Path, ir: dict, targets: list[str], sessions: int = 3, steps: int = 300, seed: int = 0,
           database: str | None = None, shrink_seconds: float = 120, out=print) -> int:
    from sic_lock import toolchain_env

    env = toolchain_env()
    props = Properties(ir)
    builds, bad = [], 0
    for target in targets:
        b = Build(project, ir, target, env)
        why = b.compile()
        if why:
            out(f"FAIL {target}: build\n{why}")
            bad += 1
            continue
        checked = getattr(b.mod, "CHECKED", "")
        out(f"OK   {target}: build" + (f" and {checked}" if checked else ""))
        builds.append(b)
    if not builds:
        return 1
    # the database the manifest names, as its pack says (docs/targets.md): memory always
    import sic_packs

    db = sic_packs.database_pack(project, ir)
    stores = [("memory", None)]
    if db is not None and not database:
        out(f"SKIP {db.NAME}: no SIC_DATABASE_URL, the examples and sessions run on memory only")
    elif db is not None and not database.startswith(tuple(getattr(db, "URLS", ()) or ("",))):
        out(f"FAIL {db.NAME}: SIC_DATABASE_URL is not a URL the {db.NAME} pack takes ({', '.join(db.URLS)}): "
            f"the examples and sessions ran on memory only")
        bad += 1
    elif db is not None:
        stores.append((db.NAME, database))
    sequence = {store: store != "memory" and bool(getattr(db, "SEQUENCE", False)) for store, _ in stores}
    for b in builds:
        for store, url in stores:
            ok, msg = b.examples(url)
            bad += not ok
            out(f"{'OK  ' if ok else 'FAIL'} {b.target}: the spec's examples on {store}" + (f" ({msg})" if ok else f"\n{msg}"))

    sent = errors = ruled = compared = 0
    codes: dict[str, int] = {}
    failures: list[tuple[Failure, list[Step], object]] = []
    for session in range(sessions):
        rnd = random.Random(f"{seed}:{session}")
        refs = {store: Reference(ir, sequence=sequence[store]) for store, _ in stores}
        servers = []
        try:
            for b in builds:
                for store, url in stores:
                    s = b.driver(store, url)
                    s.ref, s.store, s.failed, s.ids = refs[store], store, None, Ids(ir, text=s.text_ids)
                    servers.append(s)
            gen = Requests(ir, rnd, refs["memory"])
            done: list[Step] = []
            befores = {id(x): None for x in list(refs.values()) + servers}
            world = gen.world()
            left = steps
            while True:
                step = next(world, None)
                if step is None:
                    if left == 0:
                        break
                    left -= 1
                    step = gen.next()
                done.append(step)
                i = len(done) - 1
                answers = {store: r.send(step) for store, r in refs.items()}
                dumps = {store: r.send(DUMP)["ok"] for store, r in refs.items()}
                sent += 1
                failed = "error" in answers["memory"]
                errors += failed
                ruled += failed and bool(answers["memory"].get("at"))
                key = f"{step.kind}:" + (answers["memory"]["error"] if failed else "ok")
                codes[key] = codes.get(key, 0) + 1
                for store, r in refs.items():
                    if getattr(r, "failed", None):
                        continue
                    problem = (props.answer(step, answers[store])
                               or props.change(step, answers[store], befores[id(r)], dumps[store])
                               or props.data(dumps[store]))
                    if problem:
                        r.failed = Failure(r.name, i, "property", problem)
                        failures.append((r.failed, list(done), (r, None)))
                    befores[id(r)] = dumps[store]
                for s in servers:
                    if s.failed:
                        continue
                    got, dump = exchange(s, s.ids, step, dumps[s.store])
                    compared += 1
                    if not agree(answers[s.store], got, loose_for(ir, step)):
                        s.failed = Failure(s.name, i, "differs", f"answered {fmt(got)}, the interpreter {fmt(answers[s.store])}")
                    elif dump != {"ok": by_id(dumps[s.store])}:
                        s.failed = Failure(s.name, i, "differs", "its data after the request differs from the interpreter's: "
                                           + (diff(dumps[s.store], dump["ok"]) if isinstance(dump.get("ok"), dict) else fmt(dump)))
                    elif s.ids.linked(ir):
                        s.failed = Failure(s.name, i, "differs", s.ids.linked(ir))
                    else:
                        problem = (props.answer(step, got) or props.change(step, got, befores[id(s)], dump["ok"])
                                   or props.data(dump["ok"]))
                        if problem:
                            s.failed = Failure(s.name, i, "property", problem)
                    befores[id(s)] = dump.get("ok")
                    if s.failed:
                        failures.append((s.failed, list(done), (s.ref, s)))
        finally:
            for s in servers:
                s.stop()
        if failures:
            break

    for b in builds:
        for store, _ in stores:
            name = f"{b.target}/{store}"
            f = next((f for f, _, (_, s) in failures if s is not None and s.name == name), None)
            out(f"{'FAIL' if f else 'OK  '} {name}: random sessions" + (f" (step {f.step}: {f.message})" if f else ""))
    ref_failures = [f for f, _, (_, s) in failures if s is None]
    for f in ref_failures:
        out(f"FAIL {f.who}: a property of the spec does not hold (step {f.step}: {f.message})")
    out(f"{sessions if not failures else session + 1} sessions, seed {seed}: {sent} requests ({errors} answered with an error, {ruled} naming the rule), "
        f"{compared} answers and as many dumps compared, {len(failures)} failing")
    if os.environ.get("SIC_VERIFY_CODES"):
        out("  " + ", ".join(f"{k} {v}" for k, v in sorted(codes.items(), key=lambda kv: -kv[1])))

    for f, steps_, (ref, server) in failures[:2]:
        out(f"\nshrinking the failure of {f.who} ({f.kind}: {f.message})")

        def make(ref=ref, server=server):
            return ref.fresh(), (server.fresh() if server else None)

        small = shrink(steps_, f, make, props, shrink_seconds)
        reference, srv = make()
        try:
            last = play(small, reference, srv, props)
        finally:
            if srv:
                srv.stop()
        out(f"{len(small)} requests reproduce it" + (f": {last.message}" if last else " (no longer: flaky?)"))
        for s in small:
            out(f"  {s!r}")
        ex = example(ir, small, seed) if f.kind == "differs" else None
        if ex:
            out("\nas an example for the spec (what the interpreter does):\n\n```yaml sic\n" + ex + "\n```")
    return 1 if bad or failures else 0


# A project's own backend (project.yaml, backend:), checked only through its drivers.

def given(ir: dict, ex: dict) -> tuple[run.Interpreter, dict]:
    """An example's given on a fresh interpreter: (the interpreter, its records by alias)."""
    it = run.Interpreter(ir)
    names: dict = {}
    for g in ex["given"]:
        fields = it.entity_fields(g["create"])
        values = {k: it.data(fields[k]["type"], v, names) for k, v in g["set"].items() if k != "state"}
        names[g["as"]] = it.create(g["create"], values, g["at"], state=g["set"].get("state"))
    return it, names


def logic_input(ir: dict, it: run.Interpreter, name: str, args: dict) -> dict:
    """A `logic` request's input: the values, records whole (contract.logics)."""
    wires = next(c for c in contract.logics(ir) if c["name"] == name)["input"]
    enc = R.Encoder(it, contract.entities(ir))
    return {p: enc.value(wires[p], v) for p, v in args.items() if v is not None}


def logic_args(ir: dict, it: run.Interpreter, name: str, with_: dict, names: dict) -> dict:
    """A logic's input from an example's data, as the interpreter takes it."""
    decl = ir["logic"][name]
    return {p: it.coerce(s["type"], it.data(s["type"], with_.get(p), names), s.get("constraints"), f"input.{p}")
            for p, s in decl["input"].items()}


def example_steps(ir: dict, ex: dict) -> list[Step]:
    """An example as requests to a driver: a seed for each record of its given (as the
    interpreter holds it), then its call, its schedule, or its logic. A logic carries
    its records in its input, and needs no seed."""
    when = ex["when"]
    it, names = given(ir, ex)
    now = ex.get("now", run.DEFAULT_NOW)
    if when.get("kind") == "logic":
        try:
            args = logic_args(ir, it, when["call"], when.get("with") or {}, names)
        except run.SpecError:
            # a value the logic's types reject: as written, records whole
            decl = ir["logic"][when["call"]]
            args = {p: it.data(s["type"], (when.get("with") or {}).get(p), names) for p, s in decl["input"].items()}
        return [Step("logic", {"logic": when["call"], "input": logic_input(ir, it, when["call"], args)})]
    enc = R.Encoder(it, contract.entities(ir))
    steps = []
    for g in ex["given"]:
        me = names[g["as"]]
        rec = enc.record(me)
        msg = {"seed": me.entity, "values": {k: v for k, v in rec.items() if k not in ("id", "state")}}
        if "state" in rec:
            msg["state"] = rec["state"]
        steps.append(Step("seed", msg))
    if "schedule" in when:
        return steps + [Step("schedule", {"schedule": when["schedule"], "now": now})]
    op = ir["operations"][when["call"]]
    actor = names[ex["actor"]].id if ex.get("actor") in names else None
    body = {k: example_wire(ir, op["input"][k]["type"], v, names) for k, v in (when.get("with") or {}).items()}
    return steps + [Step("call", {"call": when["call"], "input": body, "user": actor, "now": now})]


def example_wire(ir: dict, tref: dict, raw, names: dict):
    """An example's value as JSON: records by their id."""
    if raw is None:
        return None
    k = tref["kind"]
    if k == "alias":
        return example_wire(ir, ir["types"][tref["name"]]["base"], raw, names)
    if k == "entity":
        return names[raw].id
    if k == "list":
        return [example_wire(ir, tref["of"], x, names) for x in raw]
    if k == "struct":
        fields = ir["types"][tref["name"]]["fields"]
        return {f: example_wire(ir, fields[f]["type"], x, names) for f, x in raw.items()}
    return raw


class NotStarted(Exception):
    pass


class Backend:
    """A driver of the project's backend: the command project.yaml gives it, run in the
    project's folder with SIC_IR (tools/sic_backend.py). start() gives a fresh one, or
    raises NotStarted with why. start(lenient=True), for shrinking: None instead."""

    def __init__(self, name: str, cmd: list[str], project: Path, env: dict):
        self.name, self.cmd, self.project, self.env = name, cmd, project, env

    def start(self, lenient: bool = False) -> Target | None:
        try:
            return Target(self.name, self.cmd, self.project, self.env, None)
        except (SystemExit, OSError) as e:
            if lenient:
                return None
            raise NotStarted(str(e).removeprefix("sic verify: ").strip()) from None


def backend_examples(ir: dict, driver: Backend, props: Properties) -> tuple[bool, str]:
    """Every example of the spec through the driver, each on a fresh one: its answers and
    the whole data after each request must be the interpreter's."""
    bad = []
    for ex in ir["examples"]:
        steps = example_steps(ir, ex)
        server = driver.start()
        try:
            f = play(steps, Reference(ir), server, props)
        finally:
            server.stop()
        if f:
            who = "" if f.who == server.name else f" ({f.who})"
            bad.append(f"  {ex['at']}  {ex['name']}\n     step {f.step} ({steps[f.step].kind}){who}: {f.message[:400]}")
    if bad:
        return False, f"{len(bad)} of {len(ir['examples'])} differ\n" + "\n".join(bad)
    return True, f"{len(ir['examples'])} examples"


def output_value(it: run.Interpreter, enc, w: dict, v, where: str):
    """A logic's output from the wire to the interpreter: a record must be one the input
    gave, unchanged. SpecError says what is wrong."""
    if v is None:
        return None
    k = w["k"]
    if k == "record":
        rid = v.get("id") if isinstance(v, dict) else None
        rows = it.store.rows.get(w["entity"], {})
        if isinstance(rid, bool) or rid not in rows:
            raise run.SpecError("invalid_output", f"{where} is {fmt(v)}, not a {w['entity']} of the input")
        ref = run.Ref(w["entity"], rid)
        if enc.record(ref) != v:
            raise run.SpecError("invalid_output", f"{where} is {fmt(v)}, not {w['entity']}#{rid} as the input gave it: "
                                                  f"{fmt(enc.record(ref))}")
        return ref
    if k == "list":
        if not isinstance(v, list):
            raise run.SpecError("invalid_output", f"{where} is not a list")
        return [output_value(it, enc, w["of"], x, f"{where}[{i}]") for i, x in enumerate(v)]
    if k == "struct":
        if not isinstance(v, dict) or set(v) - set(w["fields"]):
            raise run.SpecError("invalid_output", f"{where} is not a {w['name']}")
        return {f: output_value(it, enc, fw, v.get(f), f"{where}.{f}") for f, fw in w["fields"].items()}
    return R.decode(w, v, where)


def backend_logic(ir: dict, driver: Backend, n_cases: int) -> list[tuple[bool, str]]:
    """Each logic block through `logic`, on the cases sic lock's gate made (records and
    inputs that meet its `requires` and the constraints): the output must meet every
    guarantee. One driver for all: a `logic` request touches no data."""
    import sic_lock

    if not ir["logic"]:
        return []
    server = driver.start()
    results = []
    ids = Ids(ir, text=server.text_ids)
    wires = {c["name"]: c for c in contract.logics(ir)}
    try:
        for name, decl in ir["logic"].items():
            try:
                cases = sic_lock.cases(ir, name, n_cases)
            except run.Unsupported as e:
                results.append((False, f"logic {name}: sic cannot make its cases: {e}"))
                continue
            if not cases:
                results.append((False, f"logic {name}: no input meets requires and the constraints: nothing to check"))
                continue
            broken = []
            for i, c in enumerate(cases, 1):
                ex = c["example"]
                it, names = given(ir, ex)
                inputs = logic_args(ir, it, name, ex["when"]["with"], names)
                if not all(it.eval(e, {"input": inputs}) for e in decl["requires"].values()):
                    continue  # the gate keeps only inputs that meet requires
                step = Step("logic", {"logic": name, "input": logic_input(ir, it, name, inputs)})
                answer = ids.answer(step, server.send(ids.step(step)))
                if "ok" not in answer:
                    broken.append((i, c, f"it answered {fmt(answer)}"))
                    continue
                enc = R.Encoder(it, contract.entities(ir))
                try:
                    out = it.coerce(decl["output"], output_value(it, enc, wires[name]["output"], answer["ok"], "output"),
                                    None, "output")
                    unmet = [g for g, e in decl["guarantees"].items() if not it.eval(e, {"input": inputs, "output": out})]
                except run.SpecError as e:
                    broken.append((i, c, f"its output {fmt(answer)}: {e.detail}"))
                    continue
                if unmet:
                    broken.append((i, c, f"it answered {run.show(out, it.store)}\n    guarantees not met: "
                                         f"{', '.join(unmet)}"))
            if not broken:
                results.append((True, f"logic {name}: {len(cases)} cases meet its guarantees"))
                continue
            lines = [f"logic {name}: {len(broken)} of {len(cases)} cases break its guarantees"]
            for i, c, why in broken[:5]:
                lines.append(f"  case {i}: {c['shown']}\n    {why}")
                if c["expected"]:
                    lines.append(f"    the only result the guarantees admit: {c['expected']}")
            results.append((False, "\n".join(lines)))
    finally:
        server.stop()
    return results


def backend_semantics(ir: dict, driver: Backend, props: Properties) -> tuple[bool, str]:
    """The language's semantics (tools/sic_semantics.py): a fixed list of requests from the
    IR, on a fresh driver, each compared with the interpreter."""
    import sic_semantics

    server = driver.start()
    try:
        n, bad = sic_semantics.check(ir, server, props)
    finally:
        server.stop()
    if bad:
        return False, f"{len(bad)} case(s) differ (of the first {n})\n" + "\n".join(bad)
    return True, f"{n} cases"


def backend_session(ir: dict, server, rnd: random.Random, steps: int, props: Properties, stats: dict):
    """A random session on one driver: the records of the world, then steps requests,
    now and then a few run together. (failure or None, the steps played)."""
    ref = Reference(ir)
    gen = Requests(ir, rnd, ref, together=True)

    def stream():
        yield from gen.world()
        for _ in range(steps):
            yield gen.next()

    done: list[Step] = []
    return play(stream(), ref, server, props, done=done, stats=stats, linked=True), done


def verify_backend(project: Path, ir: dict, backend, drivers: list[str] | None = None, sessions: int = 3,
                   steps: int = 300, seed: int = 0, shrink_seconds: float = 120, cases: int = 40, out=print) -> int:
    """sic verify on a project whose backend is its own code (tools/sic_backend.py): the
    build, then for each driver the spec's examples, the logic's cases and the random
    sessions, all through sic-driver@0.1 against the reference interpreter."""
    import shlex

    import sic_backend

    names = drivers or list(backend.drivers)
    unknown = [n for n in names if n not in backend.drivers]
    if unknown:
        out(f"FAIL the backend has no driver {', '.join(unknown)} (project.yaml names {', '.join(backend.drivers)})")
        return 2
    env = sic_backend.environment(sic_backend.write_ir(ir, project / sic_backend.IR_FILE))
    if backend.build:
        why = sic_backend.build(project, backend.build, env)
        if why:
            out(f"FAIL build\n{why}")
            return 1
        out(f"OK   build: {shlex.join(backend.build)}")
    props = Properties(ir)
    bad = 0
    shown = set()
    stats: dict = {}
    failures: list[tuple[Failure, list[Step], Backend | None]] = []
    played = 0
    for name in names:
        driver = Backend(name, backend.drivers[name], project, env)
        failure = None
        try:
            ok, msg = backend_examples(ir, driver, props)
            bad += not ok
            out(f"{'OK  ' if ok else 'FAIL'} {name}: the spec's examples" + (f" ({msg})" if ok else f": {msg}"))
            for ok, msg in backend_logic(ir, driver, cases):
                bad += not ok
                out(f"{'OK  ' if ok else 'FAIL'} {name}: {msg}")
            ok, msg = backend_semantics(ir, driver, props)
            bad += not ok
            out(f"{'OK  ' if ok else 'FAIL'} {name}: the language's semantics" + (f" ({msg})" if ok else f": {msg}"))
            for session in range(sessions):
                server = driver.start()
                try:
                    f, done = backend_session(ir, server, random.Random(f"{seed}:{session}"), steps, props, stats)
                finally:
                    server.stop()
                played = max(played, session + 1)
                if f:
                    failure = f
                    if f.who == name or f.message not in shown:
                        failures.append((f, done, driver if f.who == name else None))
                    break
        except NotStarted as e:
            out(f"FAIL {name}: {e}")
            bad += 1
            continue
        mine = failure if failure and failure.who == name else None
        bad += mine is not None
        out(f"{'FAIL' if mine else 'OK  '} {name}: random sessions"
            + (f" (step {mine.step}: {mine.message})" if mine else ""))
        if failure and failure.who != name and failure.message not in shown:
            # the interpreter breaks a property: the spec's problem, the same for every driver
            shown.add(failure.message)
            out(f"FAIL {failure.who}: a property of the spec does not hold (step {failure.step}: {failure.message})")
            bad += 1
    out(f"{played} sessions, seed {seed}: {stats.get('sent', 0)} requests ({stats.get('errors', 0)} answered with an "
        f"error, {stats.get('ruled', 0)} naming the rule), {stats.get('compared', 0)} answers and as many dumps compared, "
        f"{len(failures)} failing")
    if os.environ.get("SIC_VERIFY_CODES"):
        out("  " + ", ".join(f"{k} {v}" for k, v in sorted(stats.get("codes", {}).items(), key=lambda kv: -kv[1])))

    for f, done, driver in failures[:2]:
        out(f"\nshrinking the failure of {f.who} ({f.kind}: {f.message})")

        def make(driver=driver):
            return Reference(ir), (driver.start(lenient=True) if driver else None)

        small = shrink(done, f, make, props, shrink_seconds, linked=True)
        reference, srv = make()
        try:
            last = play(small, reference, srv, props, linked=True)
        finally:
            if srv:
                srv.stop()
        out(f"{len(small)} requests reproduce it" + (f": {last.message}" if last else " (no longer: flaky?)"))
        for s in small:
            out(f"  {s!r}")
        ex = example(ir, small, seed) if f.kind == "differs" else None
        if ex:
            out("\nas an example for the spec (what the interpreter does):\n\n```yaml sic\n" + ex + "\n```")
    return 1 if bad else 0
