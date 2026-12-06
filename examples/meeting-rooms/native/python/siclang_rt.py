"""The semantics of SicLang for this project's Python backend: a small runtime, written by
the project (docs/runtime.md), standard library only. Nothing here is about meeting rooms:
everything it checks comes from the IR, the JSON that `sic ir` writes, whose path sic
passes in SIC_IR (without it: <project>/.sic/ir.json). The application (app.py) writes
what each operation does; this module gives it:

- the values of the language: Integer in +-(2^53-1) also on write, Decimal, Text with
  trim / length / case-insensitive comparison and ordering, Email, Date, Timestamp and
  Duration in range, the dates of the project's time zone, enums, structs, references,
  lists and many<...> sets, checked against the IR's types in two phases (the shape of
  the whole input, then constraints and records in the input's order);
- the errors: SpecError(code, at), with every `at` read from the IR by meaning (an
  input, a field, a transition, a `require` by its error, a unit's expression), never
  written by hand;
- the transaction of a call on the project's store (stores.py): a working copy of the
  records it touches, `unique` keys and invariants checked at the end, `on_delete`
  (cascade, clear, restrict), transitions, events and reactions after the commit;
- the order of the checks of a request: the time, the user, the name, the input, the
  permission, the steps;
- ordering (missing values last, ties in creation order) and pages by cursor;
- integrations with `on_failure`, incidents (sic-incident/0.1) for the `report` hook;
- the sic-driver@0.1 loop, with the `serve` and `session` hooks of the project.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import threading
import traceback
from datetime import date as _date, datetime, timedelta, timezone
from pathlib import Path

MAX_INT = 2 ** 53 - 1
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _ms(dt: datetime) -> int:
    d = dt - _EPOCH
    return (d.days * 86400 + d.seconds) * 1000 + d.microseconds // 1000


MIN_TS = _ms(datetime(1, 1, 1, tzinfo=timezone.utc))
MAX_TS = _ms(datetime(9999, 12, 31, 23, 59, 59, 999000, tzinfo=timezone.utc))
MAX_DURATION = MAX_TS - MIN_TS


# --------------------------------------------------------------------------- errors

class SpecError(Exception):
    """An error of the specification: a code and the line of the rule (`at`)."""

    def __init__(self, code: str, at: str | None = None, detail: str | None = None):
        super().__init__(f"{code} at {at}" + (f": {detail}" if detail else ""))
        self.code, self.at = code, at
        self.detail = detail or (f"at {at}" if at else code)


def bad(at, what="") -> SpecError:
    return SpecError("invalid_input", at, what or None)


# --------------------------------------------------------------------------- text

class CIText(str):
    """A text of a type with `case: insensitive`: kept as written, compared and ordered
    ignoring case (the code points of its lower-case form)."""

    __slots__ = ()

    def __eq__(self, o):
        return isinstance(o, str) and str.lower(self) == str.lower(o)

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash(str.lower(self))

    def __lt__(self, o):
        return str.lower(self) < str.lower(o)

    def __le__(self, o):
        return str.lower(self) <= str.lower(o)

    def __gt__(self, o):
        return str.lower(self) > str.lower(o)

    def __ge__(self, o):
        return str.lower(self) >= str.lower(o)

    def startswith(self, s, *a):
        return str.lower(self).startswith(str.lower(s))

    def endswith(self, s, *a):
        return str.lower(self).endswith(str.lower(s))

    def __contains__(self, s):
        return str.lower(s) in str.lower(self)


def text_key(v):
    """The ordering key of a value: insensitive texts by their lower case."""
    return str.lower(v) if isinstance(v, CIText) else v


# --------------------------------------------------------------------------- time

_TS = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,3}))?Z$")
_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+$")


def parse_timestamp(s, at=None) -> int:
    """'YYYY-MM-DDTHH:MM:SS[.s|.ss|.sss]Z' -> milliseconds since 1970 (UTC)."""
    m = _TS.match(s) if isinstance(s, str) else None
    if not m:
        raise bad(at, f"{s!r} is not an instant")
    y, mo, d, h, mi, se, frac = m.groups()
    try:
        dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(se), tzinfo=timezone.utc)
    except ValueError:
        raise bad(at, f"{s!r} is not an instant") from None
    return _ms(dt) + (int(frac.ljust(3, "0")) if frac else 0)


def format_timestamp(ms: int) -> str:
    dt = _EPOCH + timedelta(milliseconds=ms)
    return (f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}T{dt.hour:02d}:{dt.minute:02d}:"
            f"{dt.second:02d}.{dt.microsecond // 1000:03d}Z")


def parse_date(s, at=None) -> str:
    m = _DATE.match(s) if isinstance(s, str) else None
    if not m:
        raise bad(at, f"{s!r} is not a date")
    try:
        _date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        raise bad(at, f"{s!r} is not a date") from None
    return s


def check_instant(ms: int, at) -> int:
    if not MIN_TS <= ms <= MAX_TS:
        raise bad(at, "an instant outside years 1-9999")
    return ms


def check_duration(ms: int, at) -> int:
    if not -MAX_DURATION <= ms <= MAX_DURATION:
        raise bad(at, "a duration longer than years 1-9999")
    return ms


def days(n, at=None):
    return check_duration(n * 86_400_000, at)


def hours(n, at=None):
    return check_duration(n * 3_600_000, at)


def minutes(n, at=None):
    return check_duration(n * 60_000, at)


def plus(t, d, at=None):
    """Timestamp + Duration, in range (invalid_input at the expression's line)."""
    return check_instant(t + d, at)


def minus(t, d, at=None):
    return check_instant(t - d, at)


def date_of(ms: int, tz: str | None) -> str:
    """date(t): the day of the instant in the project's time zone (UTC without one)."""
    dt = _EPOCH + timedelta(milliseconds=ms)
    if tz:
        from zoneinfo import ZoneInfo
        dt = dt.astimezone(ZoneInfo(tz))
    return f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}"


def now_ms() -> int:
    return _ms(datetime.now(timezone.utc))


# --------------------------------------------------------------------------- numbers

def check_int(v, at):
    if isinstance(v, bool) or not isinstance(v, int) or not -MAX_INT <= v <= MAX_INT:
        raise bad(at, "an integer outside +-(2^53-1)")
    return v


def int_div(a, b, at=None):
    """Integer / Integer: truncated toward zero, as CEL."""
    if b == 0:
        raise bad(at, "division by zero")
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def int_mod(a, b, at=None):
    if b == 0:
        raise bad(at, "division by zero")
    return a - int_div(a, b, at) * b


def _is_num(v):
    return not isinstance(v, bool) and isinstance(v, (int, float)) and \
        (not isinstance(v, float) or math.isfinite(v))


# --------------------------------------------------------------------------- the IR

def default_ir_path() -> str:
    """SIC_IR, or the IR `sic ir` writes into the project (two folders up)."""
    return os.environ.get("SIC_IR") or str(Path(__file__).resolve().parents[2] / ".sic" / "ir.json")


class Spec:
    """The IR, with the lookups that give every rule its line (`at`)."""

    def __init__(self, ir: dict):
        self.ir = ir
        self.types = ir.get("types", {})
        self.entities = ir.get("entities", {})
        self.ops = ir.get("operations", {})
        self.events = ir.get("events", {})
        self.reactions = ir.get("reactions", {})
        self.schedules = ir.get("schedules", {})
        self.logic = ir.get("logic", {})
        self.integrations = ir.get("integrations", {})
        self.timezone = ir.get("project", {}).get("timezone")
        # the fields that point to each entity: (entity, field, declaration, many)
        self.pointing = {e: [] for e in self.entities}
        for en, ed in self.entities.items():
            for fname, f in ed["fields"].items():
                t, _ = self.resolve(f["type"])
                if t["kind"] == "entity" and t["name"] in self.pointing:
                    self.pointing[t["name"]].append((en, fname, f, False))
                elif t["kind"] == "list" and t["of"].get("kind") == "entity" and t["of"]["name"] in self.pointing:
                    self.pointing[t["of"]["name"]].append((en, fname, f, True))

    @classmethod
    def load(cls, path=None) -> "Spec":
        with open(path or default_ir_path(), encoding="utf-8") as f:
            return cls(json.load(f))

    # -- units and their lines
    def unit(self, name):
        for table in (self.ops, self.reactions, self.schedules):
            if name in table:
                return table[name]
        raise KeyError(f"no operation, reaction or schedule {name!r} in the IR")

    def steps(self, unit):
        """Every step of a unit, depth first (then/else included)."""
        out = []

        def walk(steps):
            for s in steps or []:
                out.append(s)
                walk(s.get("then"))
                walk(s.get("else"))
        walk(self.unit(unit)["steps"])
        return out

    def step(self, unit, op, nth=0, **match):
        """The nth step of `unit` with `op` and the given fields (a `require` by its
        `error`, an `apply` by its `transition`, a `let` by its `name`...)."""
        found = [s for s in self.steps(unit) if s["op"] == op and all(s.get(k) == v for k, v in match.items())]
        if len(found) <= nth:
            raise KeyError(f"{unit}: no step {op} {match}")
        return found[nth]

    def expr_at(self, step):
        """The line of the expressions of a step (an instant out of range is reported
        there): the first expression node with its own line, else the step's."""
        found = []

        def walk(x):
            if found:
                return
            if isinstance(x, dict):
                if "k" in x and x.get("at"):
                    found.append(x["at"])
                for k, v in x.items():
                    if k != "at":
                        walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk({k: v for k, v in step.items() if k not in ("then", "else")})
        return found[0] if found else step.get("at")

    def at_input(self, op, name):
        return self.ops[op]["input"][name].get("at")

    def at_field(self, entity, field):
        return self.entities[entity]["fields"][field].get("at")

    # -- types
    def resolve(self, t: dict, constraints=None):
        """A type reference -> (the type under its aliases, the merged constraints)."""
        cons = {}
        while t.get("kind") == "alias":
            d = self.types[t["name"]]
            cons = {**d.get("constraints", {}), **cons}
            t = {**d["base"], "optional": t.get("optional", False)}
        cons.update(constraints or {})
        return t, cons

    def enum_values(self, name):
        if name in self.types:
            return self.types[name]["values"]
        return self.entities[name.split(".")[0]]["states"]["values"]

    def permission_inputs(self, op) -> list[str]:
        """The inputs the permission of `op` reads (input.<name> in its tree), in the
        input's order."""
        names = set()

        def walk(x):
            if isinstance(x, dict):
                if x.get("k") == "field" and x.get("of", {}).get("k") == "var" and x["of"].get("name") == "input":
                    names.add(x["name"])
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(self.ops[op]["permission"].get("expr", {}).get("ast"))
        return [n for n in self.ops[op]["input"] if n in names]


# --------------------------------------------------------------------------- values

_ABSENT = object()


class Values:
    """Values entering inputs and fields, checked against the IR's types.

    phase 1: the shape and the JSON types (texts, numbers, objects, what is required);
    phase 2: the constraints (trim, length, min, max, an email's form) and the records
    a reference points to.
    """

    def __init__(self, spec: Spec, exists=None):
        self.spec = spec
        self.exists = exists  # (entity, id) -> bool

    def check(self, v, t, cons=None, at=None, phase=(1, 2), wire=False):
        """wire: v comes from JSON (an instant is a text); otherwise it is the
        runtime's own value (an instant is an int of milliseconds)."""
        t, cons = self.spec.resolve(t, cons)
        if v is None or v is _ABSENT:
            if t.get("optional"):
                return None
            raise bad(at, "a required value is missing")
        k = t["kind"]
        if k == "scalar":
            v = self._scalar(v, t["name"], at, phase, wire)
        elif k == "enum":
            if not isinstance(v, str) or v not in self.spec.enum_values(t["name"]):
                raise bad(at, f"{v!r} is not a value of {t['name']}")
            v = str(v)
        elif k == "entity":
            v = self.ref(v, t["name"], at, phase, wire)
        elif k == "struct":
            d = self.spec.types[t["name"]]
            if not isinstance(v, dict) or set(v) - set(d["fields"]):
                raise bad(at, f"not a {t['name']}")
            v = {f: self.check(v.get(f), fd["type"], fd.get("constraints"), at, phase, wire)
                 for f, fd in d["fields"].items()}
        elif k == "list":
            if not isinstance(v, list):
                raise bad(at, "not a list")
            v = [self.check(x, {**t["of"], "optional": False}, None, at, phase, wire) for x in v]
            if t.get("many"):
                seen, out = set(), []
                for x in v:
                    if x not in seen:
                        seen.add(x)
                        out.append(x)
                v = out
        else:
            raise bad(at, f"a value of {k} cannot be written")
        if 2 in phase:
            v = self._constraints(v, t, cons, at)
        return v

    def _scalar(self, v, name, at, phase, wire):
        if name in ("Text", "Email"):
            if not isinstance(v, str):
                raise bad(at, "not a text")
            if name == "Email" and 2 in phase and not _EMAIL.match(v):  # a constraint
                raise bad(at, "not an email")
            return v
        if name == "Integer":
            if not _is_num(v) or (isinstance(v, float) and not v.is_integer()):
                raise bad(at, "not an integer")
            return check_int(int(v), at)
        if name == "Decimal":
            # a binary64 number, as JSON's and JavaScript's
            try:
                f = float(v) if _is_num(v) else math.nan
            except OverflowError:
                f = math.nan
            if not math.isfinite(f):
                raise bad(at, "not a finite number")
            return f
        if name == "Boolean":
            if not isinstance(v, bool):
                raise bad(at, "not true or false")
            return v
        if name == "Date":
            return parse_date(v, at)
        if name == "Timestamp":
            if isinstance(v, str):
                return check_instant(parse_timestamp(v, at), at)
            if not wire and isinstance(v, int) and not isinstance(v, bool):
                return check_instant(v, at)
            raise bad(at, "not an instant")
        if name == "Duration":
            # milliseconds within the range of Integer, as the interpreter reads them: only
            # a span the spec computes (days(n), a sum) must fit in years 1-9999
            if not _is_num(v) or (isinstance(v, float) and not v.is_integer()) or not -MAX_INT <= v <= MAX_INT:
                raise bad(at, "not a duration in milliseconds within ±(2^53 - 1)")
            return int(v)
        raise bad(at, f"unknown type {name}")

    def ref(self, v, entity, at, phase=(1, 2), wire=False):
        """A reference: an id, an Integer; in phase 2 the record must exist."""
        if not wire and isinstance(v, Rec):
            v = v["id"]
        if not _is_num(v) or (isinstance(v, float) and not v.is_integer()):
            raise bad(at, f"not a reference to a {entity}")
        v = int(v)
        if not -MAX_INT <= v <= MAX_INT:
            raise bad(at, f"not a reference to a {entity}")
        if 2 in phase and self.exists and not self.exists(entity, v):
            raise SpecError("not_found", at, f"no {entity} {v}")
        return v

    def _constraints(self, v, t, cons, at):
        if v is None:
            return v
        if isinstance(v, str) and t["kind"] == "scalar":
            if cons.get("trim"):
                v = v.strip()
            if "length" in cons:
                n = len(v)
                lo, hi = cons["length"].get("min"), cons["length"].get("max")
                if (lo is not None and n < lo) or (hi is not None and n > hi):
                    raise bad(at, f"a length of {n}, outside {lo}..{hi}")
            v = CIText(v) if cons.get("case") == "insensitive" else str(v)
        if _is_num(v):
            if "min" in cons and v < cons["min"]:
                raise bad(at, f"{v} is less than {cons['min']}")
            if "max" in cons and v > cons["max"]:
                raise bad(at, f"{v} is more than {cons['max']}")
        return v

    def revive(self, v, t, cons=None):
        """A value read from a store, with its type's comparison (case-insensitive)."""
        if v is None:
            return None
        t, cons = self.spec.resolve(t, cons)
        if t["kind"] == "scalar" and isinstance(v, str) and cons.get("case") == "insensitive":
            return CIText(v)
        if t["kind"] == "list":
            return [self.revive(x, t["of"]) for x in v]
        if t["kind"] == "struct":
            d = self.spec.types[t["name"]]
            return {f: self.revive(v.get(f), fd["type"], fd.get("constraints")) for f, fd in d["fields"].items()}
        return v

    def to_json(self, v, t):
        """A value on the wire: instants with milliseconds, texts as written."""
        t, _ = self.spec.resolve(t)
        if v is None:
            return None
        k = t["kind"]
        if k == "scalar" and t["name"] == "Timestamp":
            return format_timestamp(v)
        if isinstance(v, str):
            return str(v)
        if k == "struct":
            d = self.spec.types[t["name"]]
            return {f: self.to_json(v.get(f), fd["type"]) for f, fd in d["fields"].items()}
        if k == "list":
            return [self.to_json(x, t["of"]) for x in v]
        return v


# --------------------------------------------------------------------------- a small evaluator

class Eval:
    """The record-local expressions of the IR the runtime enforces by itself: the
    `where` of `unique` keys, the `invariants`, the `set` of transitions. The rest of
    the specification is the application's code."""

    def __init__(self, tx):
        self.tx = tx

    def __call__(self, e, env):
        return self.ev(e["ast"] if "ast" in e else e, env)

    def ev(self, n, env):
        k = n["k"]
        if k == "lit":
            return n["value"]
        if k == "var":
            return env[n["name"]]
        if k == "field":
            of = self.ev(n["of"], env)
            if of is None:
                return None
            if not isinstance(of, dict):
                of = self.tx.get(n["of"]["type"]["name"], of)
            return of.get(n["name"])
        if k == "not":
            return not self.ev(n["of"], env)
        if k == "neg":
            return -self.ev(n["of"], env)
        if k == "list":
            return [self.ev(x, env) for x in n["items"]]
        if k == "call" and n["fn"] == "has":
            return self.ev(n["args"][0], env) is not None
        if k == "call" and n["fn"] in ("days", "hours", "minutes"):
            return {"days": days, "hours": hours, "minutes": minutes}[n["fn"]](self.ev(n["args"][0], env), n.get("at"))
        if k == "call" and n["fn"] == "date":
            return date_of(self.ev(n["args"][0], env), self.tx.spec.timezone)
        if k == "binary":
            op = n["op"]
            if op == "&&":
                return bool(self.ev(n["left"], env)) and bool(self.ev(n["right"], env))
            if op == "||":
                return bool(self.ev(n["left"], env)) or bool(self.ev(n["right"], env))
            a, b = self.ev(n["left"], env), self.ev(n["right"], env)
            a, b = (a["id"] if isinstance(a, Rec) else a), (b["id"] if isinstance(b, Rec) else b)
            if op == "==":
                return a == b
            if op == "!=":
                return a != b
            if op == "in":
                return a in b
            if op in ("<", "<=", ">", ">="):
                a, b = text_key(a), text_key(b)
                return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
            ts = n.get("type", {}).get("name") == "Timestamp"
            if op == "+":
                return plus(a, b, n.get("at")) if ts else a + b
            if op == "-":
                return minus(a, b, n.get("at")) if ts else a - b
        raise NotImplementedError(f"the runtime does not evaluate {k} {n.get('op') or n.get('fn') or ''}")


# --------------------------------------------------------------------------- records, order, pages

class Rec(dict):
    """A record in a transaction: {"id", <fields>, "state"?}; it knows its entity."""
    __slots__ = ("entity",)

    def __init__(self, entity, *a, **kw):
        super().__init__(*a, **kw)
        self.entity = entity


class _Key:
    """One order_by key: a missing value after every present one, and the whole order
    reversed by `desc` (so a missing value comes first in a descending key)."""
    __slots__ = ("v", "desc")

    def __init__(self, v, desc):
        self.v, self.desc = (None if v is None else text_key(v)), desc

    def __eq__(self, o):
        return self.v == o.v

    def __lt__(self, o):
        if self.v is None or o.v is None:
            if self.v is None and o.v is None:
                return False
            return (o.v is None) != self.desc
        return (self.v > o.v) if self.desc else (self.v < o.v)


def order(rows, *keys):
    """order_by: each key a function of the record, or (function, "desc"). Ties keep
    creation order (each store gives an entity's ids in increasing order). Returns the
    rows and the key, for page()."""
    ks = [(k, False) if callable(k) else (k[0], k[1] in ("desc", True)) for k in keys]

    def key(r):
        return [_Key(f(r), d) for f, d in ks] + [_Key(r["id"], False)]
    return sorted(rows, key=key), key


def page(ordered, after, limit):
    """A page cut from an ordered read: the records after `after` (wherever it falls
    in the order, even if it no longer satisfies the `where`), at most `limit`.
    {"items", "next"}: next is the last record if more follow."""
    rows, key = ordered
    if after is not None:
        ak = key(after)
        rows = [r for r in rows if ak < key(r)]
    items = rows[:limit]
    return {"items": items, "next": items[-1] if len(rows) > limit else None}


# --------------------------------------------------------------------------- transactions

class Tx:
    """One call, reaction or schedule on the store: the records it touched (read once,
    changed in place, written at commit), `me`, `now`, the events it emitted."""

    def __init__(self, service, me, now, unit):
        self.service, self.spec, self.store = service, service.spec, service.store
        self.me, self.now, self.unit = me, now, unit
        self.recs: dict[tuple, Rec] = {}
        self.gone: set[tuple] = set()
        self.new: list[tuple] = []
        self.dirty: set[tuple] = set()
        self.written: set[str] = set()
        self.events: list[tuple[str, dict]] = []
        self.touched: set[tuple] = set()  # what the request read, for an incident
        self.values = Values(self.spec, self.exists)
        self.eval = Eval(self)
        self.current = self.spec.unit(unit).get("at") if unit else None  # the step running

    # -- the lines of the running unit
    def step(self, op, nth=0, **match):
        """The step of the running unit; it becomes the step running (the `at` of an
        unexpected error)."""
        s = self.spec.step(self.unit, op, nth, **match)
        self.current = s.get("at")
        return s

    def at(self, op, nth=0, **match):
        return self.step(op, nth, **match).get("at")

    def expr_at(self, op, nth=0, **match):
        """The line of the expressions of a step: where an instant out of range is."""
        return self.spec.expr_at(self.step(op, nth, **match))

    def require(self, cond, error, nth=0):
        """`require: cond else: error`, at the line of that require."""
        at = self.at("require", nth, error=error)
        if not cond:
            raise SpecError(error, at)

    def forbid_unless(self, cond, nth=0):
        """The `require` a `crud` derives from its rule on the record."""
        self.require(cond, "forbidden", nth)

    # -- reads
    def _load(self, entity, row):
        ent = self.spec.entities[entity]
        rec = Rec(entity, id=row["id"])
        for f, fd in ent["fields"].items():
            rec[f] = self.values.revive(row.get(f), fd["type"], fd.get("constraints"))
        if "states" in ent:
            rec["state"] = row.get("state")
        return rec

    def find(self, entity, id_):
        """The record with that id, or None."""
        if isinstance(id_, dict):
            id_ = id_["id"]
        key = (entity, id_)
        if key in self.gone:
            return None
        rec = self.recs.get(key)
        if rec is None:
            row = self.store.get(entity, id_)
            if row is None:
                return None
            rec = self.recs[key] = self._load(entity, row)
        self.touched.add(key)
        return rec

    def get(self, entity, id_, at=None):
        rec = self.find(entity, id_)
        if rec is None:
            raise SpecError("not_found", at, f"no {entity} {id_}")
        return rec

    def exists(self, entity, id_):
        return self.find(entity, id_) is not None

    def all(self, entity, where=None, note=True):
        """An `all` read, in creation order (a set, unless ordered with order()). note:
        the records it keeps go into an incident (not those of the runtime's checks)."""
        out = []
        for row in self.store.scan(entity):
            key = (entity, row["id"])
            if key in self.gone:
                continue
            rec = self.recs.get(key)
            if rec is None:
                rec = self.recs[key] = self._load(entity, row)
            out.append(rec)
        out += [self.recs[k] for k in self.new if k[0] == entity and k not in self.gone]
        out.sort(key=lambda r: r["id"])
        kept = [r for r in out if where is None or where(r)]
        if note:
            self.touched.update((entity, r["id"]) for r in kept)
        return kept

    def one(self, entity, where):
        rs = self.all(entity, where)
        return rs[0] if rs else None

    def count(self, entity, where=None):
        return len(self.all(entity, where))

    def any(self, entity, where=None):
        return bool(self.all(entity, where))

    # -- writes
    def _field(self, entity, name, v):
        f = self.spec.entities[entity]["fields"][name]
        return self.values.check(v, f["type"], f.get("constraints"), f.get("at"))

    def create(self, entity, values: dict, state=None):
        """A new record: every field checked against its type (invalid_input at the
        field's line), defaults for the missing ones, the initial state."""
        ent = self.spec.entities[entity]
        if extra := set(values) - set(ent["fields"]):
            raise bad(None, f"unknown fields {sorted(extra)}")
        rec = Rec(entity)
        for name, f in ent["fields"].items():
            v = values.get(name)
            if v is None and "default" in f:
                v = f["default"]
            rec[name] = self._field(entity, name, v)
        if "states" in ent:
            rec["state"] = ent["states"]["initial"] if state is None else state
        rec["id"] = self.store.new_id(entity)
        key = (entity, rec["id"])
        self.recs[key] = rec
        self.new.append(key)
        self.touched.add(key)
        self.written.add(entity)
        return rec

    def update(self, rec, values: dict | None = None, clear=()):
        rec = self.get(rec.entity, rec["id"])
        for name, v in (values or {}).items():
            rec[name] = self._field(rec.entity, name, v)
        for name in clear:
            rec[name] = None
        self.dirty.add((rec.entity, rec["id"]))
        self.written.add(rec.entity)
        return rec

    def apply(self, transition, rec):
        """`apply: transition` on a record: from one of its states (otherwise
        invalid_transition at the transition's line), with its `set` and `clear`."""
        ent = self.spec.entities[rec.entity]
        tr = ent["states"]["transitions"][transition]
        rec = self.get(rec.entity, rec["id"])
        if rec["state"] not in tr["from"]:
            raise SpecError("invalid_transition", tr.get("at"), f"{transition} from {rec['state']}")
        env = {"now": self.now, "me": self.me, ent.get("row", "row"): rec}
        self.update(rec, {f: self.eval(e, env) for f, e in tr.get("set", {}).items()}, tr.get("clear", ()))
        rec["state"] = tr["to"]
        return rec

    def apply_all(self, transition, recs):
        """`apply` on a read: every record, or none if one cannot make the transition."""
        for r in list(recs):
            self.apply(transition, r)

    def delete(self, rec):
        """Deletion with `on_delete`: cascade, clear, restrict (restricted at the
        field's line); the record also leaves every many<...> set."""
        self._delete(rec.entity, rec["id"], set())

    def _delete(self, entity, id_, seen):
        key = (entity, id_)
        if key in seen or self.find(entity, id_) is None:
            return
        seen.add(key)
        for en, fname, f, many in self.spec.pointing[entity]:
            if many:
                for r in self.all(en, lambda r: id_ in (r.get(fname) or [])):
                    r[fname] = [x for x in r[fname] if x != id_]
                    self.dirty.add((en, r["id"]))
                    self.written.add(en)
                continue
            for r in self.all(en, lambda r: r.get(fname) == id_):
                if (en, r["id"]) in seen:
                    continue
                mode = f.get("on_delete", "restrict")
                if mode == "cascade":
                    self._delete(en, r["id"], seen)
                elif mode == "clear":
                    r[fname] = None
                    self.dirty.add((en, r["id"]))
                    self.written.add(en)
                else:
                    raise SpecError("restricted", f.get("at"), f"a {en} points to this {entity}")
        self.gone.add(key)
        self.written.add(entity)

    # -- events and integrations
    def emit(self, event, **fields):
        self.step("emit", event=event)
        self.events.append((event, {f: (v["id"] if isinstance(v, dict) else v) for f, v in fields.items()}))

    def integrate(self, name, action, *args):
        """An action of an integration: the project's implementation if it wired one;
        if it has none, or it fails, `on_failure` decides (absent: None; {error: e}: e at
        the integration's line; {return: value}: the value the application computes)."""
        integ = self.spec.integrations[name]
        impl = self.service.integrations.get((name, action))
        if impl is not None:
            try:
                out = impl(*args)
                return self.values.check(out, integ["actions"][action]["output"], None, integ.get("at"))
            except Exception:  # noqa: BLE001 - any failure goes to on_failure
                pass
        of = integ.get("on_failure", "absent")
        if of == "absent":
            return None
        if isinstance(of, dict) and "error" in of:
            raise SpecError(of["error"], integ.get("at"))
        raise SpecError("internal", integ.get("at"), f"on_failure {of!r} is the application's to compute")

    # -- the end
    def check_constraints(self):
        """The `unique` keys and invariants that read an entity this transaction wrote:
        conflict at the key's line, invalid_input at the invariant's."""
        for en, ed in self.spec.entities.items():
            row = ed.get("row", en.lower())
            uniques = [u for u in ed.get("unique", []) if self.written & set(u.get("reads", [en]))]
            invariants = [i for i in (ed.get("invariants") or {}).values() if self.written & set(i.get("reads", [en]))]
            if not uniques and not invariants:
                continue
            recs = self.all(en, note=False)
            for u in uniques:
                seen = set()
                for r in recs:
                    if u.get("where") is not None and not self.eval(u["where"], {row: r, "now": self.now, "me": self.me}):
                        continue
                    k = tuple(tuple(r.get(f)) if isinstance(r.get(f), list) else r.get(f) for f in u["fields"])
                    if k in seen:
                        raise SpecError("conflict", u.get("at"), f"two {en} with the same {', '.join(u['fields'])}")
                    seen.add(k)
            for inv in invariants:
                for r in recs:
                    if not self.eval(inv, {row: r, "now": self.now, "me": self.me}):
                        # a broken invariant is a value that does not fit, not a clash
                        raise SpecError("invalid_input", inv.get("at"), f"a {en} breaks {inv['src']}")

    def commit(self):
        puts = [(k[0], self.recs[k]) for k in dict.fromkeys(self.new + sorted(self.dirty)) if k not in self.gone]
        deletes = [k for k in self.gone if k not in self.new]
        self.store.commit(puts, deletes)

    def record_json(self, rec):
        if not isinstance(rec, Rec):
            raise SpecError("internal", self.current, f"not a record: {rec!r}")
        ent = self.spec.entities[rec.entity]
        out = {"id": rec["id"]}
        for f, fd in ent["fields"].items():
            out[f] = self.values.to_json(rec.get(f), fd["type"])
        if "states" in ent:
            out["state"] = rec["state"]
        return out


# --------------------------------------------------------------------------- the application

class App:
    """What the application wrote for each name of the IR: operations and queries,
    permissions, reactions, schedules, logic. No store: a Service runs it on one."""

    def __init__(self, spec: Spec | None = None):
        self.spec = spec or Spec.load()
        self.handlers, self.permissions = {}, {}
        self.reaction_fns, self.schedule_fns, self.logic_fns = {}, {}, {}

    def _register(self, table, known, name):
        def deco(fn):
            if name not in known:
                raise KeyError(f"{name} is not in the IR")
            table[name] = fn
            return fn
        return deco

    def operation(self, name):
        """An operation or a query: fn(tx, input) -> its output."""
        return self._register(self.handlers, self.spec.ops, name)

    def permission(self, name):
        """The permission of an operation whose `allow` is an expression: fn(tx, input)."""
        return self._register(self.permissions, self.spec.ops, name)

    def reaction(self, name):
        """fn(tx, event fields)."""
        return self._register(self.reaction_fns, self.spec.reactions, name)

    def schedule(self, name):
        """fn(tx)."""
        return self._register(self.schedule_fns, self.spec.schedules, name)

    def logic(self, name):
        """fn(tx, input) -> output."""
        return self._register(self.logic_fns, self.spec.logic, name)

    def missing(self):
        """What the IR declares and the application has not written."""
        s = self.spec
        out = [f"operation {n}" for n in s.ops if n not in self.handlers]
        out += [f"permission {n}" for n, o in s.ops.items() if o["permission"]["kind"] == "expr" and n not in self.permissions]
        out += [f"reaction {n}" for n in s.reactions if n not in self.reaction_fns]
        out += [f"schedule {n}" for n in s.schedules if n not in self.schedule_fns]
        out += [f"logic {n}" for n in s.logic if n not in self.logic_fns]
        return out


# --------------------------------------------------------------------------- the service

class Service:
    """The application on a store, called by name with JSON values: call, allowed,
    schedule, seed, dump, pin. Calls run one at a time, each in its own transaction
    (a serial order is a serializable one); the transport may call from many threads.

    report: the project's hook for incidents (sic-incident/0.1, docs/autofix.md).
    integrations: {(integration, action): fn}; without them every call fails and
    on_failure decides."""

    def __init__(self, app: App, store, target="python", report=None, integrations=None):
        self.app, self.spec, self.store = app, app.spec, store
        self.target, self.report = target, report
        self.integrations = integrations or {}
        self.lock = threading.RLock()
        self.pinned = None

    # -- who and when
    def _now(self, now):
        if now is None:
            return now_ms()
        return check_instant(parse_timestamp(now, None), None)

    def _user(self, tx, user):
        if user is None:
            return None
        if isinstance(user, dict):
            if set(user) != {"email"} or not isinstance(user["email"], str):
                raise SpecError("unauthenticated", None, "a user is an id or {\"email\": e}")
            found = tx.one("User", lambda u: u["email"] == user["email"])
            if found is None:
                raise SpecError("unauthenticated", None, "no User with that email")
            return found["id"]
        if not _is_num(user) or (isinstance(user, float) and not user.is_integer()) or abs(user) > MAX_INT:
            raise SpecError("unauthenticated", None, "a user is an id or {\"email\": e}")
        if tx.find("User", int(user)) is None:
            raise SpecError("unauthenticated", None, f"no User {int(user)}")
        return int(user)

    def _when(self, user, now):
        return self.pinned if self.pinned is not None else (user, now)

    # -- inputs
    def _input(self, tx, name, raw, needed=None):
        """The input, checked: first its whole shape and JSON types (invalid_input, no
        line), then constraints and records in the order of the input (at the input's
        line). needed: for `allowed`, the inputs the permission reads; the others are
        only checked against their type, if present."""
        decl = self.spec.ops[name]["input"]
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise bad(None, "the input is not an object")
        if extra := set(raw) - set(decl):
            raise bad(None, f"unknown inputs {sorted(extra)}")
        out = {}
        for n, d in decl.items():
            v = raw.get(n)
            if needed is not None and n not in needed:
                if v is not None:
                    tx.values.check(v, d["type"], d.get("constraints"), None, phase=(1,), wire=True)
                continue
            if v is None and "default" in d:
                v = d["default"]
            out[n] = tx.values.check(v, d["type"], d.get("constraints"), None, phase=(1,), wire=True)
        for n in out:
            d = decl[n]
            out[n] = tx.values.check(out[n], d["type"], d.get("constraints"), d.get("at"), phase=(2,))
        return out

    def _allow(self, tx, name, inp):
        a = self.spec.ops[name]["allow"]
        if a["kind"] == "anyone":
            return
        if tx.me is None:
            raise SpecError("forbidden", a.get("at"), "nobody")
        if a["kind"] == "expr" and not self.app.permissions[name](tx, inp):
            raise SpecError("forbidden", a.get("at"))

    # -- the transaction of a unit
    def _run(self, request, me, now, unit, body, reactions=True):
        """body(tx) inside a transaction on the store: committed if it returns (after
        the `unique` keys and invariants), rolled back if it raises. An unexpected
        error is `internal`, at the step that was running, with its incident."""
        tx = Tx(self, me, now, unit)
        self.store.begin()
        try:
            out, write = body(tx)
            if write:
                tx.check_constraints()
                tx.commit()
            else:
                self.store.rollback()
        except SpecError:
            self.store.rollback()
            raise
        except Exception as e:  # noqa: BLE001 - an unexpected error
            self.store.rollback()
            err = SpecError("internal", tx.current, f"{type(e).__name__}: {e}")
            self._incident(request, tx, err, traceback.format_exc())
            raise err from e
        if reactions:
            self._reactions(request, tx)
        return out

    def _reactions(self, request, tx):
        """After the commit, in the order of the events, each reaction in its own
        transaction: a failed reaction does not change the operation's outcome."""
        for event, fields in tx.events:
            for rname, r in self.spec.reactions.items():
                if r["on_event"] != event:
                    continue
                fn = self.app.reaction_fns[rname]
                try:
                    self._run({**request, "reaction": rname}, None, tx.now, rname,
                              lambda rtx: (fn(rtx, fields), True), reactions=True)
                except SpecError:
                    pass

    def _incident(self, request, tx, err, trace):
        if self.report is None:
            return
        try:
            unlinkable = bool(self.spec.ops.get(request.get("name"), {}).get("unlinkable"))
            reaction = request.get("reaction")
            req = {k: v for k, v in request.items() if k != "reaction"}
            if unlinkable:
                req["user"] = None
            incident = {"incident": "sic-incident/0.1", "target": self.target,
                        "time": format_timestamp(now_ms()), "at": err.at,
                        "error": f"internal: {err.detail}\n{trace}", "request": req,
                        "data": {} if unlinkable else self._read_back(tx.touched)}
            if reaction:
                incident["reaction"] = reaction
            self.report(incident)
        except Exception as e:  # noqa: BLE001 - the incident is lost, the call answers
            print(f"the incident could not be prepared: {e!r}", file=sys.stderr)

    def _read_back(self, keys):
        """The records a request read, and those they point to, again, read-only: in
        the dump's format."""
        tx = Tx(self, None, 0, None)
        self.store.begin()
        try:
            todo, seen, data = list(keys), set(), {}
            while todo:
                key = todo.pop()
                if key in seen:
                    continue
                seen.add(key)
                rec = tx.find(*key)
                if rec is None:
                    continue
                data.setdefault(key[0], []).append(tx.record_json(rec))
                for f, fd in self.spec.entities[key[0]]["fields"].items():
                    t, _ = self.spec.resolve(fd["type"])
                    if t["kind"] == "entity":
                        todo += [(t["name"], rec[f])] if rec.get(f) is not None else []
                    elif t["kind"] == "list" and t["of"].get("kind") == "entity":
                        todo += [(t["of"]["name"], x) for x in rec.get(f) or []]
            return {e: sorted(rs, key=lambda r: r["id"]) for e, rs in data.items()}
        finally:
            self.store.rollback()

    # -- the requests
    def call(self, name, raw, user=None, now=None):
        """An operation or a query. The checks, in order: the time, the user, the
        name, the input, the permission; then the steps."""
        user, now = self._when(user, now)
        n = self._now(now)
        with self.lock:
            request = {"kind": "call", "name": name, "user": user, "now": format_timestamp(n), "input": raw}
            tx0 = Tx(self, None, n, None)
            self.store.begin()
            try:
                me = self._user(tx0, user)
            finally:
                self.store.rollback()
            if not isinstance(name, str) or name not in self.spec.ops or name not in self.app.handlers:
                raise SpecError("no_such_call", None, f"no operation or query {name}")
            op = self.spec.ops[name]
            request["user"] = me

            def body(tx):
                if me is not None:
                    tx.touched.add(("User", me))  # the request's user goes into an incident
                inp = self._input(tx, name, raw)
                self._allow(tx, name, inp)
                result = self.app.handlers[name](tx, inp)
                return self._output(tx, op["output"], result), op["kind"] == "operation"
            return self._run(request, me, n, name, body)

    def allowed(self, name, raw, user=None, now=None):
        """The permission alone, without the steps: true or false."""
        user, now = self._when(user, now)
        n = self._now(now)
        with self.lock:
            tx = Tx(self, None, n, None)
            self.store.begin()
            try:
                me = self._user(tx, user)
                if not isinstance(name, str) or name not in self.spec.ops:
                    raise SpecError("no_such_call", None, f"no operation or query {name}")
                tx = Tx(self, me, n, name)
                inp = self._input(tx, name, raw, needed=self.spec.permission_inputs(name))
                if me is None:
                    return False
                p = self.spec.ops[name]["permission"]
                if p["kind"] in ("anyone", "authenticated"):
                    return True
                try:
                    return bool(self.app.permissions[name](tx, inp))
                except SpecError:
                    return False
            finally:
                self.store.rollback()

    def schedule(self, name, now=None):
        """A scheduled task, run now."""
        now = self.pinned[1] if self.pinned is not None else now
        n = self._now(now)
        if not isinstance(name, str) or name not in self.spec.schedules or name not in self.app.schedule_fns:
            raise SpecError("no_such_call", None, f"no schedule {name}")
        with self.lock:
            request = {"kind": "schedule", "name": name, "user": None, "now": format_timestamp(n), "input": None}
            fn = self.app.schedule_fns[name]
            return self._run(request, None, n, name, lambda tx: (fn(tx), True))

    def seed(self, entity, values, state=None, now=None):
        """A record written directly, as `given` does: its id. The time, the entity,
        the values (their shape, then their constraints and records), the state."""
        self._now(self.pinned[1] if self.pinned is not None else now)
        if not isinstance(entity, str) or entity not in self.spec.entities:
            raise SpecError("no_such_call", None, f"no entity {entity}")
        ent = self.spec.entities[entity]
        if values is None:
            values = {}
        if not isinstance(values, dict):
            raise bad(None, "the values are not an object")
        if extra := set(values) - set(ent["fields"]):
            raise bad(None, f"unknown fields {sorted(extra)}")
        if state is not None and ("states" not in ent or state not in ent["states"]["values"]):
            raise bad(None, f"{state!r} is not a state of {entity}")
        with self.lock:
            def body(tx):
                vals = {}
                for f, fd in ent["fields"].items():
                    v = values.get(f)
                    if v is None and "default" in fd:
                        v = fd["default"]
                    vals[f] = tx.values.check(v, fd["type"], fd.get("constraints"), None, phase=(1,), wire=True)
                for f, fd in ent["fields"].items():
                    vals[f] = tx.values.check(vals[f], fd["type"], fd.get("constraints"), fd.get("at"), phase=(2,))
                return tx.create(entity, vals, state)["id"], True
            return self._run({"kind": "seed", "name": entity}, None, now_ms(), None, body, reactions=False)

    def dump(self):
        with self.lock:
            tx = Tx(self, None, 0, None)
            self.store.begin()
            try:
                return {e: [tx.record_json(r) for r in tx.all(e)] for e in self.spec.entities}
            finally:
                self.store.rollback()

    def pin(self, p):
        """From now on every call runs as that user at that time; None unpins."""
        if p is None:
            self.pinned = None
            return None
        if not isinstance(p, dict) or set(p) - {"user", "now"}:
            raise bad(None, "a pin is {\"user\": u, \"now\": t} or null")
        self._now(p.get("now"))
        with self.lock:
            tx = Tx(self, None, 0, None)
            self.store.begin()
            try:
                self._user(tx, p.get("user"))
            finally:
                self.store.rollback()
        self.pinned = (p.get("user"), p.get("now"))
        return None

    def run_logic(self, name, raw):
        """A `logic` on its own, on the wire input (records whole, with their id). This
        spec has none: the application's function would check the input, its `requires`
        (invalid_input at their line) and the guarantees (internal at theirs)."""
        if not isinstance(name, str) or name not in self.spec.logic or name not in self.app.logic_fns:
            raise SpecError("no_such_call", None, f"no logic {name}")
        with self.lock:
            def body(tx):
                return self.app.logic_fns[name](tx, raw), False
            return self._run({"kind": "logic", "name": name, "input": raw}, None, now_ms(), None, body, reactions=False)

    def _output(self, tx, t, result):
        if t is None:
            return None
        if t.get("kind") == "page":
            return {"items": [tx.record_json(r) for r in result["items"]],
                    "next": None if result["next"] is None else result["next"]["id"]}
        rt, _ = self.spec.resolve(t)
        if rt["kind"] == "entity":
            return None if result is None else tx.record_json(result)
        if rt["kind"] == "list" and rt["of"].get("kind") == "entity":
            return [tx.record_json(r) for r in result]
        return tx.values.to_json(result, t)


# --------------------------------------------------------------------------- the driver

def _no_constant(c):
    raise ValueError(f"{c} is not JSON")


class Driver:
    """sic-driver@0.1 on a service: one JSON request per line, one answer per line.
    hooks: the project's `serve(service, port) -> address` and `session(service, user)`."""

    KINDS = ("call", "allowed", "seed", "schedule", "logic")

    def __init__(self, service: Service, target: str, hooks: dict | None = None):
        self.service, self.target, self.hooks = service, target, hooks or {}

    def handle(self, req):
        s = self.service
        if not isinstance(req, dict):
            raise bad(None, "the request is not an object")
        kind = next((k for k in self.KINDS if k in req), None)
        if kind and not isinstance(req[kind], str):
            raise SpecError("no_such_call", None, f"no request {sorted(req)}")
        if kind == "call":
            return s.call(req["call"], req.get("input"), req.get("user"), req.get("now"))
        if kind == "allowed":
            return s.allowed(req["allowed"], req.get("input"), req.get("user"), req.get("now"))
        if kind == "seed":
            return s.seed(req["seed"], req.get("values"), req.get("state"), req.get("now"))
        if kind == "schedule":
            return s.schedule(req["schedule"], req.get("now"))
        if kind == "logic":
            return s.run_logic(req["logic"], req.get("input"))
        if "dump" in req:
            return s.dump()
        if "pin" in req:
            return s.pin(req["pin"])
        if "together" in req:
            return self.together(req["together"])
        if "serve" in req and "serve" in self.hooks:
            p = req["serve"]
            port = p.get("port", 0) if isinstance(p, dict) else None
            if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port < 65536:
                raise bad(None, "serve takes {\"port\": n}")
            return self.hooks["serve"](s, port)
        if "session" in req and "session" in self.hooks:
            p = req["session"]
            if not isinstance(p, dict) or "user" not in p:
                raise bad(None, "session takes {\"user\": record}")
            return self.hooks["session"](s, p["user"])
        raise SpecError("no_such_call", None, f"no request {sorted(req)}")

    def together(self, reqs):
        """Calls run at the same time, each in its own transaction: the answers in the
        order of the requests."""
        if not isinstance(reqs, list):
            raise bad(None, "together takes a list of calls")
        answers = [None] * len(reqs)

        def run(i, r):
            if isinstance(r, dict) and isinstance(r.get("call"), str):
                answers[i] = self.answer(r)
            else:
                answers[i] = {"error": "no_such_call", "detail": "together takes calls", "at": None}
        threads = [threading.Thread(target=run, args=(i, r)) for i, r in enumerate(reqs)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return answers

    def answer(self, req):
        try:
            return {"ok": self.handle(req)}
        except SpecError as e:
            return {"error": e.code, "detail": e.detail, "at": e.at}
        except Exception as e:  # noqa: BLE001 - an unexpected error: internal
            return {"error": "internal", "detail": repr(e), "at": None}

    def respond(self, line):
        try:
            req = json.loads(line, parse_constant=_no_constant)  # NaN, Infinity: not JSON
        except ValueError:
            return {"error": "invalid_input", "detail": "the line is not JSON", "at": None}
        return self.answer(req)

    def run(self, lines=None):
        fd = os.environ.get("SIC_DRIVER_OUT")
        out = os.fdopen(int(fd), "w", buffering=1, encoding="utf-8") if fd else sys.stdout
        out.write(json.dumps({"ready": "sic-driver@0.1", "target": self.target}) + "\n")
        out.flush()
        for line in lines or sys.stdin:
            if not line.strip():
                continue
            out.write(json.dumps(self.respond(line)) + "\n")
            out.flush()
