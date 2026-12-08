"""The reference interpreter behind the driver contract (targets/driver/contract.py).

The same requests, JSON values and errors as the drivers of a project's backend, on
the reference interpreter, in this process: the oracle of sic verify
(tools/sic_verify.py), of sic fix and of the screens' gate. Data in memory.
"""

from __future__ import annotations

import json
import math
import re
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "targets" / "driver"))
sys.path.insert(0, str(ROOT / "tools"))
import contract  # noqa: E402
import sic_run as run  # noqa: E402
from sic_run import SpecError  # noqa: E402

TIME = re.compile(contract.TIME_PATTERN)


def bad(where: str, what: str) -> SpecError:
    return SpecError("invalid_input", f"{where} is not {what}")


# Wire -> interpreter values.

def integer(v, where: str) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise bad(where, "an integer")
    if isinstance(v, float) and not (math.isfinite(v) and v.is_integer()):
        raise bad(where, "an integer")
    n = int(v)
    if abs(n) > contract.MAX_INT:
        raise bad(where, "an integer")
    return n


def parse_time(v, where: str) -> datetime:
    m = TIME.fullmatch(v) if isinstance(v, str) else None  # no final line feed (#51)
    if not m:
        raise bad(where, "a timestamp")
    y, mo, d, h, mi, s = (int(m.group(i)) for i in range(1, 7))
    ms = int((m.group(7) or ".0")[1:].ljust(3, "0"))
    try:
        return datetime(y, mo, d, h, mi, s, ms * 1000, tzinfo=timezone.utc)
    except ValueError:
        raise bad(where, "a timestamp")


def decode(w: dict, v, where: str):
    if v is None:
        if w.get("opt") or w.get("default"):
            return None
        raise SpecError("invalid_input", f"{where} is required")
    k = w["k"]
    if k in ("text", "enum"):
        if not isinstance(v, str):
            raise bad(where, "text")
        if k == "enum" and v not in w["values"]:
            raise bad(where, f"one of {', '.join(w['values'])}")
        return v
    if k == "int":
        return integer(v, where)
    if k == "ref":
        return run.Ref(w["entity"], integer(v, where))
    if k == "dur":
        d = timedelta(milliseconds=integer(v, where))
        if abs(d) > run.MAX_SPAN:  # no longer than years 1 to 9999 (#51)
            raise bad(where, "a duration")
        return d
    if k == "dec":
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise bad(where, "a number")
        # a JSON number is a double: 2^53 + 1 is 2^53, and 5 is 5.0 (#50)
        try:
            f = float(v)
        except OverflowError:
            raise bad(where, "a number") from None
        if not math.isfinite(f):
            raise bad(where, "a number")
        return f
    if k == "bool":
        if not isinstance(v, bool):
            raise bad(where, "a boolean")
        return v
    if k == "time":
        return parse_time(v, where)
    if k == "list":
        if not isinstance(v, list):
            raise bad(where, "a list")
        return [decode(w["of"], x, f"{where}[{i}]") for i, x in enumerate(v)]
    if k == "struct":
        return decode_object(w["fields"], v, where)
    raise SpecError("internal", f"no wire type {k}")


def decode_object(fields: dict, v, where: str) -> dict:
    """An object with only the given fields; absent values are left out."""
    if not isinstance(v, dict):
        raise bad(where, "an object")
    for key in v:
        if key not in fields:
            raise SpecError("invalid_input", f"{where}.{key} is not a field")
    out = {}
    for f, w in fields.items():
        x = decode(w, v.get(f), f"{where}.{f}")
        if x is not None:
            out[f] = x
    return out


# Interpreter values -> wire.

def show_time(t: datetime) -> str:
    t = t.astimezone(timezone.utc)
    return (f"{t.year:04d}-{t.month:02d}-{t.day:02d}T{t.hour:02d}:{t.minute:02d}:{t.second:02d}"
            f".{t.microsecond // 1000:03d}Z")


class Encoder:
    def __init__(self, it: run.Interpreter, ents: dict):
        self.it = it
        self.ents = ents

    def record(self, ref: run.Ref) -> dict:
        row = self.it.store.row(ref)
        e = self.ents[ref.entity]
        out = {"id": ref.id}
        for f, w in e["fields"].items():
            out[f] = self.value(w, row.get(f))
        if e["states"]:
            out["state"] = row["state"]
        return out

    def value(self, w: dict, v):
        if v is None:
            return None
        k = w["k"]
        if k == "record":
            return self.record(v)
        if k == "ref":
            return v.id
        if k == "list":
            return [self.value(w["of"], x) for x in v]
        if k == "struct":
            items = dict(v.items) if isinstance(v, run.Struct) else v
            return {f: self.value(fw, items.get(f)) for f, fw in w["fields"].items()}
        if k == "time":
            return show_time(v)
        if k == "dur":
            return int(v / timedelta(milliseconds=1))
        if k in ("text", "enum"):
            return str(v)
        if k == "dec" and isinstance(v, float) and v.is_integer() and abs(v) <= contract.MAX_INT:
            return int(v)  # a whole Decimal is written as JSON writes it in most languages: 5
        return v


# The driver.

def system_now() -> datetime:
    t = datetime.now(timezone.utc)
    return t.replace(microsecond=t.microsecond // 1000 * 1000)


def no_constant(name):
    raise ValueError(name)


def parse_line(line: str):
    """A driver line as JSON (NaN and Infinity are not JSON); ValueError otherwise."""
    return json.loads(line, parse_constant=no_constant)


class Own(dict):
    """The answer to a request wrong for the gate's own reasons, before the application's
    logic: the request line, the time, the user, a name, a seed's values and state. No user
    of the application can send one, so a backend must fail too, with any error (D58)."""

    own = True


def own(f, *args):
    """f(*args), its SpecError marked as the gate's own."""
    try:
        return f(*args)
    except SpecError as e:
        e.own = True
        raise


def refused(code: str, detail: str):
    e = SpecError(code, detail)
    e.own = True
    return e


class Driver:
    """The requests of sic-driver@0.1 on the interpreter: a request (a dict, or a line)
    -> its answer, {"ok": v} or {"error", "detail", "at"}. The checks come in the
    contract's order: the time, the user, the name, the input."""

    def __init__(self, ir: dict):
        self.ir = ir
        self.it = run.Interpreter(ir)
        self.calls = {c["name"]: c for c in contract.calls(ir)}
        self.allowed = {c["name"]: c for c in contract.allowed(ir)}
        self.logics = {c["name"]: c for c in contract.logics(ir)}
        self.ents = contract.entities(ir)
        self.enc = Encoder(self.it, self.ents)
        self.pinned: tuple | None = None  # (user id or None, time or None)

    def line(self, line: str) -> dict:
        try:
            m = parse_line(line)
        except ValueError:
            return Own(error="invalid_input", detail="the line is not JSON", at=None)
        if not isinstance(m, dict):
            return Own(error="invalid_input", detail="the line is not an object", at=None)
        return self.handle(m)

    def handle(self, m: dict) -> dict:
        try:
            return {"ok": self.one(m)}
        except SpecError as e:
            answer = {"error": e.code, "detail": e.detail, "at": e.at}
            return Own(answer) if getattr(e, "own", False) else answer
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            return {"error": "internal", "detail": str(e), "at": None}

    def one(self, m: dict):
        text = lambda k: m[k] if isinstance(m.get(k), str) else None  # noqa: E731
        if text("call") is not None:
            now = own(self.time, m.get("now"))
            return self.call(m["call"], m.get("input"), m.get("user"), now)
        if text("allowed") is not None:
            now = own(self.time, m.get("now"))
            return self.permission(m["allowed"], m.get("input"), m.get("user"), now)
        if text("seed") is not None:
            now = own(self.time, m.get("now"))
            return self.seed(m["seed"], m.get("values"), m.get("state"), now)
        if "dump" in m:
            return self.dump()
        if text("schedule") is not None:
            now = own(self.time, m.get("now"))
            me, now = own(self.who, None, now)
            if m["schedule"] not in self.ir["schedules"]:
                raise refused("no_such_call", f"no schedule {m['schedule']}")
            self.it.run_schedule(m["schedule"], now)
            return None
        if text("logic") is not None:
            return self.logic(m["logic"], m.get("input"))
        if "together" in m:
            return self.together(m["together"])
        if "pin" in m:
            p = m["pin"]
            if p is None:
                self.pinned = None
                return None
            if not isinstance(p, dict):
                raise refused("invalid_input", "pin is not an object")
            user = p.get("user")
            if user is not None:
                user = integer(user, "pin.user")
            self.pinned = (user, own(self.time, p.get("now")))
            return None
        if "serve" in m:
            raise refused("no_such_call", "the reference interpreter has no transport")
        raise refused("no_such_call", f"no request {sorted(m)}")

    def time(self, v) -> datetime | None:
        return None if v is None else parse_time(v, "now")

    def who(self, user, now: datetime | None):
        """The User and the time a call runs as: the pinned ones first."""
        if self.pinned is not None:
            user, now = self.pinned[0], self.pinned[1] or now
        return self.user(user), now or system_now()

    def user(self, u):
        if u is None:
            return None
        if isinstance(u, dict) and set(u) == {"email"} and isinstance(u["email"], str):
            for i, row in sorted(self.it.store.rows.get("User", {}).items()):
                if row.get("email") == u["email"]:
                    return run.Ref("User", i)
            raise SpecError("unauthenticated", f"no User has the email {u['email']}")
        try:
            i = integer(u, "user")
        except SpecError:
            raise SpecError("unauthenticated", f"user: {json.dumps(u)} is not an id or an email")
        if i < 0:
            raise SpecError("unauthenticated", f"user: {i} is not an id")
        if i not in self.it.store.rows.get("User", {}):
            raise SpecError("unauthenticated", f"no User#{i}")
        return run.Ref("User", i)

    def call(self, name: str, raw, user, now):
        me, now = own(self.who, user, now)
        c = self.calls.get(name)
        if c is None:
            raise refused("no_such_call", f"no operation or query {name}")
        inputs = decode_object(c["input"], {} if raw is None else raw, "input")
        view = (lambda out: self.enc.value(c["output"], out)) if c["output"] else None
        out = self.it.call(name, inputs, me, now, view)
        return out if c["output"] else None

    def permission(self, name: str, raw, user, now) -> bool:
        me, now = own(self.who, user, now)
        c = self.allowed.get(name)
        if c is None:
            raise refused("no_such_call", f"no operation {name}")
        inputs = decode_object(c["input"], {} if raw is None else raw, "input")
        return self.it.allowed(name, inputs, c["needs"], me, now)

    def seed(self, entity: str, values, state, now) -> int:
        now = now or system_now()
        if entity not in self.ents:
            raise refused("no_such_call", f"no entity {entity}")
        e = self.ents[entity]
        decoded = own(decode_object, e["fields"], {} if values is None else values, "values")
        if state is not None and not isinstance(state, str):
            raise refused("invalid_input", "state is not text")
        if state is not None and not e["states"]:
            raise refused("invalid_input", f"state: {entity} has no states")
        if state is not None and state not in e["states"]:
            raise refused("invalid_input", f"state: {state} is not a state of {entity}")
        return self.it.transaction(lambda: self.it.create(entity, decoded, "given", state)).id

    def dump(self) -> dict:
        return {e: [self.enc.record(ref) for ref in self.it.store.all(e)] for e in self.ents}

    def together(self, calls) -> list:
        """The calls one after the other, in the order given: a serial order, which the
        contract admits for calls run at the same time."""
        if not isinstance(calls, list) or not all(isinstance(c, dict) and isinstance(c.get("call"), str)
                                                  for c in calls):
            raise bad("together", "a list of call requests")
        return [self.handle(c) for c in calls]

    def logic(self, name: str, raw):
        """A logic block on its own, on the records its input carries whole: they are the
        only data it sees (an interpreter of its own, which the driver's data never
        meets)."""
        c = self.logics.get(name)
        if c is None:
            raise refused("no_such_call", f"no logic {name}")
        it = Given(self.ir)
        raw = {} if raw is None else raw
        if not isinstance(raw, dict):
            raise bad("input", "an object")
        taken = {p: self.take(it, c["input"][p], v, f"input.{p}") if p in c["input"] else v for p, v in raw.items()}
        values = decode_object({p: as_refs(w) for p, w in c["input"].items()}, taken, "input")
        decl = self.ir["logic"][name]
        out = it.logic(name, [values.get(p) for p in decl["input"]], {})
        return Encoder(it, self.ents).value(c["output"], out)

    def take(self, it: run.Interpreter, w: dict, v, where: str):
        """v with each whole record of the wire type w written into it's store under its id,
        and replaced by that id."""
        if v is None:
            return v
        k = w["k"]
        if k == "record":
            entity = w["entity"]
            e = self.ents[entity]
            shape = {**{f: {**fw, "default": False} for f, fw in e["fields"].items()}, "id": {"k": "int"},
                     "state": {"k": "enum", "values": e["states"]} if e["states"] else {"k": "text", "opt": True}}
            if not e["states"] and isinstance(v, dict) and "state" in v:
                raise SpecError("invalid_input", f"{where}.state: {entity} has no states")
            values = decode_object(shape, v, where)
            row = {f: it.coerce(s["type"], values.get(f), s.get("constraints"), f"{where}.{f}")
                   for f, s in self.ir["entities"][entity]["fields"].items()}
            if e["states"]:
                row["state"] = values["state"]
            rows = it.store.rows.setdefault(entity, {})
            if rows.get(values["id"], row) != row:
                raise SpecError("invalid_input", f"{where}: {entity}#{values['id']} is not the record given before "
                                                 f"with the same id")
            rows[values["id"]] = row
            return values["id"]
        if k == "list" and isinstance(v, list):
            return [self.take(it, w["of"], x, f"{where}[{i}]") for i, x in enumerate(v)]
        if k == "struct" and isinstance(v, dict):
            return {f: self.take(it, w["fields"][f], x, f"{where}.{f}") if f in w["fields"] else x for f, x in v.items()}
        return v


def as_refs(w: dict) -> dict:
    """The wire type with references where it has whole records."""
    if w["k"] == "record":
        return {**w, "k": "ref"}
    if w["k"] == "list":
        return {**w, "of": as_refs(w["of"])}
    if w["k"] == "struct":
        return {**w, "fields": {f: as_refs(x) for f, x in w["fields"].items()}}
    return w


class Given(run.Interpreter):
    """The interpreter of a `logic` request: its data are the records the request gives,
    and a reference among their fields may point to a record it was not given (the logic
    reads it only if its guarantees do: then it is not_found)."""

    def coerce(self, tref: dict, value, constraints: dict | None = None, where: str = "value"):
        if tref["kind"] == "entity" and isinstance(value, run.Ref) and value.entity == tref["name"]:
            return value
        return super().coerce(tref, value, constraints, where)
