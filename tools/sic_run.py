"""Reference interpreter of SicLang: runs the IR in memory.

It is the semantics of the language written as code, and the oracle of the tests:
every backend must behave like it on every example. It is slow and simple on purpose.

  - The store is a dict of records per entity; every operation runs in a transaction
    (a copy of the store, restored on error).
  - `logic` blocks have no implementation here. The interpreter finds their output by
    search: among the permutations of the list named by a `same_elements(output, ...)`
    guarantee, it keeps the ones that satisfy every guarantee. More than one result
    is E0412, none is E0413.
  - Integrations have no binding: every call fails and `on_failure` decides.

Used by tools/sic.py (commands `test` and `check`).
"""

from __future__ import annotations

import copy
import functools
import itertools
import math
import random
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

DEFAULT_NOW = "2026-01-01T00:00:00Z"
MAX_PERMUTED = 8
MAX_INT = 2**53 - 1  # the range of Integer: what JSON numbers and JavaScript hold exactly
# The range of Timestamp: years 1 to 9999, UTC, what common databases and languages hold; a
# Duration is at most as long as that range.
MIN_TIME = datetime(1, 1, 1, tzinfo=timezone.utc)
MAX_TIME = datetime(9999, 12, 31, 23, 59, 59, 999000, tzinfo=timezone.utc)
MAX_SPAN = MAX_TIME - MIN_TIME
EMAIL = re.compile(r"[^@\s]+@[^@\s]+")  # used whole (fullmatch): no final line feed (#51)
UNITS = {"days": timedelta(days=1), "hours": timedelta(hours=1), "minutes": timedelta(minutes=1)}


class SpecError(Exception):
    """An error the spec declares: forbidden, invalid_transition, a require's else..."""

    def __init__(self, code: str, detail: str = "", at: str | None = None):
        super().__init__(code)
        self.code = code
        self.detail = detail
        self.at = at  # the spec line of the rule that rejected: docs/runtime.md


def located(at: str | None, fn):
    """fn(), with `at` as the rule of a SpecError that has none yet."""
    try:
        return fn()
    except SpecError as e:
        if e.at is None:
            e.at = at
        raise


class Ambiguous(Exception):
    def __init__(self, logic: str, results: list, inputs: dict):
        super().__init__(logic)
        self.logic, self.results, self.inputs = logic, results, inputs


class Unsatisfiable(Exception):
    def __init__(self, logic: str, inputs: dict):
        super().__init__(logic)
        self.logic, self.inputs = logic, inputs


class Unsupported(Exception):
    pass


# Values.

class CIText(str):
    """Text compared without case (`case: insensitive`); keeps what was written."""

    def _k(self):
        return self.lower()

    def __eq__(self, other):
        return isinstance(other, str) and self.lower() == other.lower()

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return hash(self.lower())

    def __lt__(self, other):
        return self.lower() < str(other).lower()

    def __le__(self, other):
        return self.lower() <= str(other).lower()

    def __gt__(self, other):
        return self.lower() > str(other).lower()

    def __ge__(self, other):
        return self.lower() >= str(other).lower()


@dataclass(frozen=True)
class Ref:
    entity: str
    id: int

    def __lt__(self, other):
        return (self.entity, self.id) < (other.entity, other.id)


@dataclass(frozen=True)
class Struct:
    name: str
    items: tuple  # ((field, value), ...), in declaration order

    def get(self, field):
        return dict(self.items).get(field)


def decimal(n: dict) -> bool:
    """The checker typed this expression Decimal (an Integer with a Decimal is a Decimal)."""
    t = n.get("type") or {}
    return t.get("kind") == "scalar" and t.get("name") == "Decimal"


def instant_text(v: datetime) -> str:
    """An instant as the spec writes it: UTC, to the second, with milliseconds when it has
    any (2026-03-10T09:00:00Z, 2026-03-10T09:00:00.001Z)."""
    v = v.astimezone(timezone.utc) if v.tzinfo else v
    ms = v.microsecond // 1000
    return v.strftime("%Y-%m-%dT%H:%M:%S") + (f".{ms:03d}" if ms else "") + "Z"


def parse_time(text) -> datetime:
    if isinstance(text, datetime):
        return text
    return datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(timezone.utc)


def show(v, store=None, fields=()) -> str:
    """A value for messages. Records show their name and, if given, some fields."""
    if v is None:
        return "none"
    if isinstance(v, Ref):
        row = store.rows.get(v.entity, {}).get(v.id) if store is not None else None
        if row is None:
            return f"{v.entity}#{v.id}"
        label = row.get("name") or row.get("email") or f"#{v.id}"
        shown = [f"{f}: {show(row.get(f), store)}" for f in fields if f in row and f != "name"]
        return f"{label}" + (f" ({', '.join(shown)})" if shown else "")
    if isinstance(v, Struct):
        return "{" + ", ".join(f"{k}: {show(x)}" for k, x in v.items) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(show(x, store, fields) for x in v) + "]"
    if isinstance(v, dict):  # a page
        return "{" + ", ".join(f"{k}: {show(x, store, fields)}" for k, x in v.items()) + "}"
    if isinstance(v, datetime):
        return instant_text(v)
    if isinstance(v, str):
        return repr(str(v))
    return repr(v)


def fields_read(node, out=None) -> list:
    """Names of the record fields an expression reads, in order of appearance."""
    out = [] if out is None else out
    if isinstance(node, dict):
        if node.get("k") == "field" and (node["of"].get("type") or {}).get("kind") == "entity":
            if node["name"] not in out:
                out.append(node["name"])
        for v in node.values():
            fields_read(v, out)
    elif isinstance(node, list):
        for v in node:
            fields_read(v, out)
    return out


# Store.

class Store:
    def __init__(self):
        self.rows: dict[str, dict[int, dict]] = {}
        self.next_id = 1  # the ids taken in a transaction that fails go back with the data

    def snapshot(self):
        return copy.deepcopy(self.rows), self.next_id

    def restore(self, snap):
        self.rows = copy.deepcopy(snap[0])
        self.next_id = snap[1]

    def insert(self, entity: str, values: dict) -> Ref:
        ref = Ref(entity, self.next_id)
        self.next_id += 1
        self.rows.setdefault(entity, {})[ref.id] = dict(values)
        return ref

    def row(self, ref: Ref) -> dict:
        try:
            return self.rows[ref.entity][ref.id]
        except KeyError:
            raise SpecError("not_found", f"{ref.entity}#{ref.id} does not exist")

    def all(self, entity: str) -> list[Ref]:
        return [Ref(entity, i) for i in sorted(self.rows.get(entity, {}))]


# The interpreter.

class Interpreter:
    def __init__(self, ir: dict):
        self.ir = ir
        self.store = Store()
        self.events: list = []

    # Types and values.

    def coerce(self, tref: dict, value, constraints: dict | None = None, where: str = "value"):
        """Bring a value to its declared type: trim, case, constraints."""
        if value is None:
            if tref.get("optional"):
                return None
            raise SpecError("invalid_input", f"{where} is required")
        kind = tref["kind"]
        if kind == "alias":
            alias = self.ir["types"][tref["name"]]
            value = self.coerce({**alias["base"], "optional": False}, value, None, where)
            value = self.constrain(value, alias.get("constraints") or {}, where)
        elif kind == "scalar":
            value = self.scalar(tref["name"], value, where)
        elif kind == "struct":
            decl = self.ir["types"][tref["name"]]
            if isinstance(value, Struct):
                value = dict(value.items)
            if not isinstance(value, dict):
                raise SpecError("invalid_input", f"{where} is not a {tref['name']}")
            items = []
            for f, spec in decl["fields"].items():
                items.append((f, self.coerce(spec["type"], value.get(f), spec.get("constraints"),
                                             f"{where}.{f}")))
            value = Struct(tref["name"], tuple(items))
        elif kind == "enum":
            if value not in self.ir["types"][tref["name"]]["values"]:
                raise SpecError("invalid_input", f"{where}: {value!r} is not a {tref['name']}")
        elif kind == "entity":
            if not isinstance(value, Ref) or value.entity != tref["name"]:
                raise SpecError("invalid_input", f"{where} is not a {tref['name']}")
            self.store.row(value)
        elif kind == "page":
            value = {"items": self.coerce({"kind": "list", "of": tref["of"]}, value["items"], None, f"{where}.items"),
                     "next": self.coerce({**tref["of"], "optional": True}, value["next"], None, f"{where}.next")}
        elif kind == "list":
            if not isinstance(value, list):
                raise SpecError("invalid_input", f"{where} is not a list")
            value = [self.coerce(tref["of"], v, None, f"{where}[{i}]") for i, v in enumerate(value)]
            if tref.get("many"):
                unique = []
                for v in value:
                    if v not in unique:
                        unique.append(v)
                value = unique
        return self.constrain(value, constraints or {}, where)

    def scalar(self, name, value, where):
        if name in ("Text", "Email"):
            if not isinstance(value, str):
                raise SpecError("invalid_input", f"{where} is not text")
            if name == "Email" and not EMAIL.fullmatch(value):
                raise SpecError("invalid_input", f"{where} is not an email")
            return str(value)  # a plain text: case: insensitive belongs to the type, not to the value
        if name == "Integer":
            # a Decimal with no fraction goes where an Integer goes (D50, #50)
            if isinstance(value, float) and math.isfinite(value) and value.is_integer():
                value = int(value)
            if isinstance(value, bool) or not isinstance(value, int) or abs(value) > MAX_INT:
                raise SpecError("invalid_input", f"{where} is not an integer")
            return value
        if name == "Decimal":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise SpecError("invalid_input", f"{where} is not a number")
            try:
                value = float(value)  # a Decimal is a binary64 number, whole or not (#50)
            except OverflowError:
                value = math.inf
            if not math.isfinite(value):
                raise SpecError("invalid_input", f"{where} is not a number")
            return value
        if name == "Boolean":
            if not isinstance(value, bool):
                raise SpecError("invalid_input", f"{where} is not a boolean")
            return value
        if name == "Timestamp":
            try:
                return parse_time(value)
            except (TypeError, ValueError):
                raise SpecError("invalid_input", f"{where} is not a timestamp")
        if name == "Date":
            try:
                if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                    date.fromisoformat(value)
                    return value
            except ValueError:
                pass
            raise SpecError("invalid_input", f"{where} is not a date (YYYY-MM-DD)")
        if name == "Duration":
            if not isinstance(value, timedelta) or abs(value) > MAX_SPAN:
                raise SpecError("invalid_input", f"{where} is not a duration")
        return value

    def cased(self, spec: dict, value):
        """A text passed to a parameter declared `case: insensitive` (or of such a type) is
        compared without case inside, as the parameter's type says."""
        t = spec.get("type") or {}
        ci = (spec.get("constraints") or {}).get("case") == "insensitive" or (
            t.get("kind") == "alias"
            and (self.ir["types"][t["name"]].get("constraints") or {}).get("case") == "insensitive")
        return CIText(value) if ci and isinstance(value, str) else value

    def constrain(self, value, c: dict, where):
        if not c or value is None:
            return value
        if isinstance(value, str):
            if c.get("trim"):
                value = value.strip()
            if c.get("case") == "insensitive":
                value = CIText(value)
            length = c.get("length") or {}
            if "min" in length and len(value) < length["min"]:
                raise SpecError("invalid_input", f"{where} is shorter than {length['min']}")
            if "max" in length and len(value) > length["max"]:
                raise SpecError("invalid_input", f"{where} is longer than {length['max']}")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "min" in c and value < c["min"]:
                raise SpecError("invalid_input", f"{where} is below {c['min']}")
            if "max" in c and value > c["max"]:
                raise SpecError("invalid_input", f"{where} is above {c['max']}")
        return value

    def data(self, tref: dict, raw, names: dict):
        """Test data (given, when.with) -> runtime value, by the declared type."""
        if raw is None:
            return None
        kind = tref["kind"]
        if kind == "entity":
            if raw not in names:
                raise SpecError("invalid_input", f"'{raw}' is not a record created in given")
            return names[raw]
        if kind == "list":
            return [self.data(tref["of"], r, names) for r in raw]
        if kind == "struct":
            decl = self.ir["types"][tref["name"]]
            return {k: self.data(decl["fields"][k]["type"], v, names) for k, v in raw.items()}
        if kind == "alias":
            return self.data(self.ir["types"][tref["name"]]["base"], raw, names)
        if kind == "scalar" and tref["name"] == "Duration" and isinstance(raw, int) and not isinstance(raw, bool):
            return timedelta(milliseconds=raw)  # the IR writes test durations in milliseconds
        return raw

    def entity_fields(self, entity: str) -> dict:
        return self.ir["entities"][entity]["fields"]

    # Expressions.

    def eval(self, e, env):
        return self.ev(e["ast"], env)

    def ev(self, n, env):
        k = n["k"]
        if k == "lit":
            return n["value"]
        if k == "var":
            if n["name"] not in env:
                raise RuntimeError(f"unbound variable {n['name']}")
            return env[n["name"]]
        if k == "field":
            return self.get_field(self.ev(n["of"], env), n["name"])
        if k == "me":  # me.<field>: the caller's record (D39)
            mine = self.read(n["read"], {"me": env.get("me")}) if env.get("me") is not None else None
            if mine is None:
                raise SpecError("forbidden", f"the caller has no {n['entity']}", n.get("at"))
            return self.get_field(mine, n["name"])
        if k == "binary":
            return self.binary(n, env)
        if k == "not":
            return not self.ev(n["of"], env)
        if k == "neg":
            return -self.ev(n["of"], env)
        if k == "cond":
            return self.ev(n["then"] if self.ev(n["if"], env) else n["else"], env)
        if k == "list":
            return [self.ev(a, env) for a in n["items"]]
        if k == "struct":  # a value of a type with fields written in the expression (D48)
            raw = {f: self.ev(v, env) for f, v in n["fields"].items()}
            return located(n.get("at"), lambda: self.coerce({**n["type"], "optional": False}, raw, None, n["type"]["name"]))
        if k == "index":
            return self.ev(n["of"], env)[self.ev(n["key"], env)]
        if k == "call":
            return self.builtin(n, env)
        if k == "rule":
            rule = self.ir["rules"][n["name"]]
            args = [self.ev(a, env) for a in n["args"]]
            local = {"me": env.get("me"), "now": env.get("now"),
                     **{p: self.cased(spec, a) for (p, spec), a in zip(rule["params"].items(), args)}}
            return bool(self.eval(rule["expr"], local))
        if k == "logic":
            return self.logic(n["name"], [self.ev(a, env) for a in n["args"]], env)
        if k == "integration":
            return self.integration(n, env)
        if k == "macro":
            items = self.ev(n["of"], env)
            body = lambda x: self.ev(n["body"], {**env, n["var"]: x})  # noqa: E731
            name = n["name"]
            if name == "all":
                return all(body(x) for x in items)
            if name == "exists":
                return any(body(x) for x in items)
            if name == "exists_one":
                return sum(1 for x in items if body(x)) == 1
            if name == "map":
                return [body(x) for x in items]
            if name == "filter":
                return [x for x in items if body(x)]
        if k == "method":
            obj = self.ev(n["of"], env)
            if n["name"] == "size":
                return len(obj)
            if n["name"] in ("startsWith", "endsWith", "contains"):
                arg = self.ev(n["args"][0], env)
                if obj is None or arg is None:
                    raise RuntimeError(f"{n['name']}() on a missing value")
                a, b = str(obj), str(arg)
                if isinstance(obj, CIText) or isinstance(arg, CIText):  # case: insensitive, as ==
                    a, b = a.lower(), b.lower()
                return {"startsWith": a.startswith, "endsWith": a.endswith,
                        "contains": a.__contains__}[n["name"]](b)
        raise Unsupported(f"expression {k} {n.get('name', '')}")

    def get_field(self, obj, name):
        if obj is None:
            raise RuntimeError(f"read of '{name}' on a missing value")
        if isinstance(obj, Ref):
            if obj.entity == "User" and name == "email":
                return self.store.row(obj).get("email")
            return self.store.row(obj).get(name)
        if isinstance(obj, Struct):
            return obj.get(name)
        if isinstance(obj, dict):
            return obj.get(name)
        raise RuntimeError(f"cannot read '{name}' of {show(obj)}")

    def binary(self, n, env):
        op = n["op"]
        if op == "&&":
            return bool(self.ev(n["left"], env)) and bool(self.ev(n["right"], env))
        if op == "||":
            return bool(self.ev(n["left"], env)) or bool(self.ev(n["right"], env))
        a, b = self.ev(n["left"], env), self.ev(n["right"], env)
        if isinstance(a, datetime) and isinstance(b, str):  # an instant written as text is that instant
            b = parse_time(b)
        elif isinstance(b, datetime) and isinstance(a, str):
            a = parse_time(a)
        if op == "==":
            return equal(a, b)
        if op == "!=":
            return not equal(a, b)
        if op == "in":
            return any(equal(a, x) for x in b)
        if op == "<":
            return a < b
        if op == "<=":
            return a <= b
        if op == ">":
            return a > b
        if op == ">=":
            return a >= b
        if op in ("+", "-") and (isinstance(a, (datetime, timedelta)) or isinstance(b, (datetime, timedelta))):
            try:
                out = a + b if op == "+" else a - b
            except OverflowError:
                out = None
            if out is None or (isinstance(out, datetime) and not MIN_TIME <= out <= MAX_TIME) \
                    or (isinstance(out, timedelta) and abs(out) > MAX_SPAN):
                raise SpecError("invalid_input", "a time out of the range of years 1 to 9999", n.get("at"))
            return out
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op in ("/", "%"):
            if b == 0:
                raise RuntimeError("division by zero")
            if decimal(n) or isinstance(a, float) or isinstance(b, float):
                # binary64: the fraction stays, % takes the sign of the dividend (#50)
                return float(a) / float(b) if op == "/" else math.fmod(a, b)
            if op == "/":
                q = abs(a) // abs(b)
                return q if (a >= 0) == (b >= 0) else -q
            r = abs(a) % abs(b)
            return r if a >= 0 else -r
        raise Unsupported(f"operator {op}")

    def builtin(self, n, env):
        fn = n["fn"]
        if fn == "has":
            target = n["args"][0]
            if target["k"] == "me":
                return self.ev(target, env) is not None
            return self.ev(target["of"], env) is not None and \
                self.get_field(self.ev(target["of"], env), target["name"]) is not None
        args = [self.ev(a, env) for a in n["args"]]
        if fn == "size":
            return len(args[0])
        if fn == "date":  # the day of an instant in the project's time zone (D38)
            zone = ZoneInfo(self.ir["project"].get("timezone") or "UTC")
            return args[0].astimezone(zone).date().isoformat()
        if fn in UNITS:
            if abs(args[0]) > MAX_SPAN // UNITS[fn]:
                raise SpecError("invalid_input", f"{fn}({args[0]}) is longer than any span of time", n.get("at"))
            return UNITS[fn] * args[0]
        if fn == "consecutive":
            xs = args[0]
            return [{"a": xs[i], "b": xs[i + 1]} for i in range(len(xs) - 1)]
        if fn == "all_distinct":
            xs = args[0]
            return all(not equal(xs[i], xs[j]) for i in range(len(xs)) for j in range(i + 1, len(xs)))
        if fn == "same_elements":
            return same_elements(args[0], args[1])
        raise Unsupported(f"function {fn}")

    def integration(self, n, env):
        decl = self.ir["integrations"][n["integration"]]
        failure = decl.get("on_failure", "absent")
        # No binding in the reference interpreter: the call fails.
        if failure == "absent":
            return None
        if "error" in failure:
            raise SpecError(failure["error"], f"{n['integration']}.{n['action']} failed", decl.get("at"))
        raise Unsupported("on_failure: return")

    # Logic by search.

    def logic(self, name, args, env, check_unique=True):
        decl = self.ir["logic"][name]
        inputs = {p: located(spec.get("at"), lambda spec=spec, a=a, p=p: self.coerce(
                      spec["type"], a, spec.get("constraints"), f"{name}.{p}"))
                  for (p, spec), a in zip(decl["input"].items(), args)}
        local = {"input": inputs}
        for rname, e in decl["requires"].items():
            if not self.eval(e, local):
                raise SpecError("invalid_input", f"{name}: requires {rname}", e.get("at"))
        results = self.solve(name, decl, inputs)
        if not results:
            raise Unsatisfiable(name, inputs)
        if len(results) > 1 and check_unique:
            raise Ambiguous(name, results, inputs)
        return results[0]

    def candidates(self, name, decl, inputs):
        for g in decl["guarantees"].values():
            a = g["ast"]
            if a["k"] == "call" and a["fn"] == "same_elements":
                left, right = a["args"]
                for out, src in ((left, right), (right, left)):
                    if out["k"] == "var" and out["name"] == "output":
                        pool = self.ev(src, {"input": inputs})
                        if len(pool) > MAX_PERMUTED:
                            raise Unsupported(f"{name}: more than {MAX_PERMUTED} items to permute")
                        return itertools.permutations(pool)
        raise Unsupported(f"{name}: the reference interpreter needs a guarantee same_elements(output, ...)")

    def solve(self, name, decl, inputs) -> list:
        results = []
        for cand in self.candidates(name, decl, inputs):
            out = list(cand)
            env = {"input": inputs, "output": out}
            if all(self.eval(g, env) for g in decl["guarantees"].values()):
                if not any(equal(out, r) for r in results):
                    results.append(out)
        return results

    # Reads.

    def read(self, sel: dict, env):
        rows = self.store.all(sel["entity"])
        if "where" in sel:
            rows = [r for r in rows if self.eval(sel["where"], {**env, sel["row"]: r})]
        keys = sel.get("order_by") or []

        def cmp(x, y):
            for key in keys:
                a = self.eval(key["expr"], {**env, sel["row"]: x})
                b = self.eval(key["expr"], {**env, sel["row"]: y})
                c = compare(a, b)
                if c:
                    # missing values last in either direction (D53): only present values reverse
                    return -c if key["desc"] and a is not None and b is not None else c
            return compare(x, y)

        if keys:
            rows = sorted(rows, key=functools.cmp_to_key(cmp))
        if sel.get("page"):
            # the query's page (docs/syntax.md): the records after `after` in this order,
            # which need not match the where any more, and at most `limit` of them
            after, limit = env["input"]["after"], env["input"]["limit"]
            if after is not None:
                rows = [r for r in rows if cmp(r, after) > 0]
            items = rows[:limit]
            return {"items": items, "next": items[-1] if len(rows) > limit else None}
        mode = sel["mode"]
        if mode == "one":
            if len(rows) > 1:
                raise RuntimeError(f"one: {sel['entity']} matched {len(rows)} records")
            return rows[0] if rows else None
        if mode == "all":
            return rows
        if mode == "count":
            return len(rows)
        if mode == "exists":
            return bool(rows)
        if mode == "none":
            return not rows
        raise Unsupported(mode)

    # Writes.

    def write_fields(self, entity, row: dict, values: dict, where: str):
        fields = self.entity_fields(entity)
        for f, v in values.items():
            spec = fields[f]
            row[f] = located(spec.get("at"), lambda: self.coerce(spec["type"], v, spec.get("constraints"), f"{where}.{f}"))

    def create(self, entity, values: dict, where: str, state=None) -> Ref:
        decl = self.ir["entities"][entity]
        row = {}
        for f, spec in decl["fields"].items():
            if f not in values and "default" in spec:
                values = {**values, f: spec["default"]}
            elif f not in values:
                values = {**values, f: None}
        self.write_fields(entity, row, values, where)
        if "states" in decl:
            row["state"] = state if state is not None else decl["states"]["initial"]
            if row["state"] not in decl["states"]["values"]:
                raise SpecError("invalid_input", f"{where}: unknown state {row['state']!r}", decl.get("at"))
        return self.store.insert(entity, row)

    def delete(self, ref: Ref):
        if ref.id not in self.store.rows.get(ref.entity, {}):
            return
        for entity, decl in self.ir["entities"].items():
            for f, spec in decl["fields"].items():
                t = spec["type"]
                if t["kind"] == "entity" and t["name"] == ref.entity:
                    for other in self.store.all(entity):
                        if self.store.row(other).get(f) == ref:
                            rule = spec.get("on_delete", "restrict")
                            if rule == "cascade":
                                self.delete(other)
                            elif rule == "clear":
                                self.store.row(other)[f] = None
                            else:
                                raise SpecError("restricted", f"{show(other)} still points to {show(ref)}",
                                                spec.get("at"))
                elif t["kind"] == "list" and t["of"].get("name") == ref.entity:
                    for other in self.store.all(entity):
                        row = self.store.row(other)
                        if row.get(f):
                            row[f] = [x for x in row[f] if x != ref]
        self.store.rows[ref.entity].pop(ref.id, None)

    def check_constraints(self, written: set | None = None):
        """Unique constraints and invariants, after every transaction: those that read an
        entity the transaction wrote (`reads` in the IR), all of them without written."""
        def needed(c):
            return written is None or not set(c.get("reads") or self.ir["entities"]).isdisjoint(written)

        for entity, decl in self.ir["entities"].items():
            refs = self.store.all(entity)
            for u in decl.get("unique") or []:
                if not needed(u):
                    continue
                seen = []
                for r in refs:
                    row = self.store.row(r)
                    if "where" in u and not self.eval(u["where"], {decl.get("row", "user"): r}):
                        continue
                    key = tuple(row.get(f) for f in u["fields"])
                    if any(equal(list(key), list(k)) for k in seen):
                        raise SpecError("conflict", f"two {entity} with the same {', '.join(u['fields'])}",
                                        u.get("at"))
                    seen.append(key)
            for name, e in (decl.get("invariants") or {}).items():
                if not needed(e):
                    continue
                for r in refs:
                    if not self.eval(e, {decl["row"]: r}):
                        raise SpecError("invalid_input", f"{entity} breaks invariant {name}", e.get("at"))

    # Steps.

    def run_steps(self, steps, env, ctx):
        for s in steps:
            op = s["op"]
            if op == "let":
                env[s["name"]] = self.read(s["read"], env) if "read" in s else self.eval(s["value"], env)
            elif op == "require":
                if not self.eval(s["cond"], env):
                    raise SpecError(s["error"], f"at {s['at']}", s["at"])
            elif op == "if":
                branch = s["then"] if self.eval(s["cond"], env) else s["else"]
                done, value = self.run_steps(branch, env, ctx)
                if done:
                    return done, value
            elif op == "create":
                values = {f: self.eval(e, env) for f, e in s["set"].items()}
                ref = self.create(s["entity"], values, s["at"])
                if "bind" in s:
                    env[s["bind"]] = ref
            elif op == "update":
                for ref, scope in self.each(s, env):
                    row = self.store.row(ref)
                    values = {f: self.eval(e, scope) for f, e in s["set"].items()}
                    if s.get("only_present"):
                        values = {f: v for f, v in values.items() if v is not None}
                    self.write_fields(ref.entity, row, values, s["at"])
                    for f in s.get("clear") or []:
                        row[f] = None
            elif op == "apply":
                for ref, _ in self.each(s, env):
                    self.apply(s, ref, env)
            elif op == "delete":
                targets = self.read({**s["read"], "mode": "all"}, env) if "read" in s else [self.eval(s["target"], env)]
                for ref in targets:
                    self.delete(ref)
            elif op == "emit":
                decl = self.ir["events"][s["event"]]
                values = {f: self.eval(e, env) for f, e in s["with"].items()}
                payload = {f: located(decl["fields"][f].get("at"), lambda f=f, v=v: outgoing(lambda: self.coerce(
                               decl["fields"][f]["type"], v, decl["fields"][f].get("constraints"), f)))
                           for f, v in values.items()}
                self.events.append((s["event"], payload))
            elif op == "return":
                value = self.read(s["read"], env) if "read" in s else self.eval(s["value"], env)
                if ctx.get("output") is not None and value is not None:
                    value = located(s["at"], lambda: outgoing(lambda: self.coerce(ctx["output"], value, None, "output")))
                return True, value
        return False, None

    def each(self, s: dict, env: dict):
        """The records a step works on: its target, or every record its read finds (read
        once, before the first change), with the scope where the read's row is each."""
        if "read" not in s:
            yield self.eval(s["target"], env), env
            return
        for ref in self.read({**s["read"], "mode": "all"}, env):
            yield ref, {**env, s["read"]["row"]: ref}

    def apply(self, s: dict, ref, env: dict):
        decl = self.ir["entities"][ref.entity]
        t = decl["states"]["transitions"][s["transition"]]
        row = self.store.row(ref)
        if row["state"] not in t["from"]:
            raise SpecError("invalid_transition",
                            f"{s['transition']} from {row['state']} at {s['at']}", t.get("at"))
        row["state"] = t["to"]
        local = {"now": env.get("now"), "me": env.get("me"), decl["row"]: ref}
        self.write_fields(ref.entity, row, {f: self.eval(e, local) for f, e in t["set"].items()}, s["at"])
        for f in t["clear"]:
            row[f] = None

    def transaction(self, body):
        snap = self.store.snapshot()
        events = len(self.events)
        try:
            value = body()
            # only the constraints that read what the transaction wrote
            written = {e for e in self.ir["entities"] if self.store.rows.get(e, {}) != snap[0].get(e, {})}
            self.check_constraints(written)
            return value
        except Exception:
            self.store.restore(snap)
            del self.events[events:]
            raise

    def call(self, name: str, raw_inputs: dict, me, now, view=None):
        """Run an operation or query; reactions follow, each in its own transaction.
        view, if given, turns the output into the result inside the transaction (the
        HTTP server reads the records there, before the reactions)."""
        op = self.ir["operations"][name]

        def body():
            inputs = {}
            for p, spec in op["input"].items():
                value = raw_inputs.get(p, spec.get("default"))
                inputs[p] = located(spec.get("at"), lambda: self.coerce(
                    spec["type"], value, spec.get("constraints"), f"input.{p}"))
            env = {"input": inputs, "me": me, "now": now}
            allow = op["allow"]
            if allow["kind"] == "authenticated" and me is None:
                raise SpecError("forbidden", "no user", allow.get("at"))
            if allow["kind"] == "expr" and (me is None or not self.eval(allow["expr"], env)):
                raise SpecError("forbidden", f"allow is false at {op['at']}", allow.get("at"))
            _, value = self.run_steps(op["steps"], env, {"output": op.get("output")})
            return view(value) if view is not None else value

        value = self.transaction(body)
        self.react(now)
        return value

    def allowed(self, name: str, raw_inputs: dict, needs: list[str], me, now) -> bool:
        """POST /allowed/<Name>: the operation's permission alone, on the inputs it reads
        (needs), which are checked as the operation checks them; nothing changes."""
        op = self.ir["operations"][name]
        perm = op.get("permission") or op["allow"]

        def body():
            inputs = {}
            for p in needs:
                spec = op["input"][p]
                value = raw_inputs.get(p, spec.get("default"))
                inputs[p] = located(spec.get("at"), lambda: self.coerce(
                    spec["type"], value, spec.get("constraints"), f"input.{p}"))
            if perm["kind"] == "anyone":
                return True
            if me is None:
                return False
            if perm["kind"] == "authenticated":
                return True
            try:
                return bool(self.eval(perm["expr"], {"input": inputs, "me": me, "now": now}))
            except SpecError as e:
                if e.code == "forbidden":  # me.<field> of a caller without the record (D39)
                    return False
                raise

        return self.transaction(body)

    def react(self, now):
        while self.events:
            event, payload = self.events.pop(0)
            for name, r in self.ir["reactions"].items():
                if r["on_event"] != event:
                    continue
                try:
                    self.transaction(lambda r=r: self.run_steps(r["steps"], {"event": payload, "now": now}, {}))
                except (Unsupported, Ambiguous):
                    raise  # the interpreter cannot say what the reaction does
                except Exception:
                    pass  # a failed reaction, for any reason, leaves the operation's result alone

    def run_schedule(self, name: str, now):
        s = self.ir["schedules"][name]
        self.transaction(lambda: self.run_steps(s["steps"], {"now": now}, {}))
        self.react(now)


def outgoing(check):
    """check() of a value an operation returns or emits: a value that does not fit its type
    is the specification's fault, not the caller's, so invalid_input becomes invalid_output (D51)."""
    try:
        return check()
    except SpecError as e:
        if e.code == "invalid_input":
            raise SpecError("invalid_output", e.detail, e.at) from None
        raise


def equal(a, b) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    if isinstance(a, CIText) or isinstance(b, CIText):
        return isinstance(a, str) and isinstance(b, str) and a.lower() == b.lower()
    return a == b


def same_elements(a: list, b: list) -> bool:
    if len(a) != len(b):
        return False
    rest = list(b)
    for x in a:
        for i, y in enumerate(rest):
            if equal(x, y):
                del rest[i]
                break
        else:
            return False
    return True


def compare(a, b) -> int:
    """Order for order_by: missing values last."""
    if a is None and b is None:
        return 0
    if a is None:
        return 1
    if b is None:
        return -1
    if isinstance(a, CIText) or isinstance(b, CIText):
        a, b = str(a).lower(), str(b).lower()
    return (a > b) - (a < b)


# Examples.

@dataclass
class Outcome:
    example: dict
    ok: bool
    message: str = ""


def run_example(ir: dict, ex: dict) -> Outcome:
    it = Interpreter(ir)
    names: dict = {}
    now = parse_time(ex.get("now", DEFAULT_NOW))
    try:
        for g in ex["given"]:
            entity = g["create"]
            fields = it.entity_fields(entity)
            values = {k: it.data(fields[k]["type"], v, names) for k, v in g["set"].items() if k != "state"}
            names[g["as"]] = it.create(entity, values, g["at"], state=g["set"].get("state"))
        it.check_constraints()
    except SpecError as e:
        return Outcome(ex, False, f"given is not valid: {e.code} {e.detail}")
    me = names.get(ex["actor"]) if "actor" in ex else None
    when = ex["when"]
    output, error = None, None
    try:
        if "schedule" in when:
            it.run_schedule(when["schedule"], now)
        elif when["kind"] == "logic":
            decl = ir["logic"][when["call"]]
            args = [it.data(spec["type"], when["with"].get(p), names) for p, spec in decl["input"].items()]
            output = it.logic(when["call"], args, {"now": now})
        else:
            op = ir["operations"][when["call"]]
            raw = {p: it.data(op["input"][p]["type"], v, names) for p, v in when["with"].items()}
            output = it.call(when["call"], raw, me, now)
    except SpecError as e:
        error = e
    except Ambiguous as e:
        return Outcome(ex, False, f"E0412 the guarantees of {e.logic} admit {len(e.results)} results: "
                                  + "; ".join(show(r, it.store) for r in e.results[:3]))
    except Unsatisfiable as e:
        return Outcome(ex, False, f"E0413 no result satisfies the guarantees of {e.logic}")
    except Unsupported as e:
        return Outcome(ex, False, f"not supported by the reference interpreter: {e}")

    then = ex["then"]
    if "error" in then:
        if error is None:
            return Outcome(ex, False, f"expected error {then['error']}, but it succeeded")
        if error.code != then["error"]:
            return Outcome(ex, False, f"expected error {then['error']}, got {error.code} ({error.detail})")
        return Outcome(ex, True)
    if error is not None:
        return Outcome(ex, False, f"failed with {error.code}: {error.detail}")
    env = {**names, "now": now, "me": me, "output": output}
    for c in then["checks"]:
        if "expect" in c:
            if not it.eval(c["expect"], env):
                return Outcome(ex, False, f"{c['at']}: expect {c['expect']['src']} is false"
                                          + (f" (output = {show(output, it.store)})" if output is not None else ""))
        else:
            sel = {**c["read"], "mode": "count" if c["check"] == "count" else c["check"]}
            got = it.read(sel, env)
            if c["check"] == "count" and got != c["equals"]:
                return Outcome(ex, False, f"{c['at']}: count {sel['entity']} is {got}, expected {c['equals']}")
            if c["check"] in ("exists", "none") and not got:
                return Outcome(ex, False, f"{c['at']}: {c['check']} {sel['entity']} is false")
    return Outcome(ex, True)


def run_examples(ir: dict) -> list[Outcome]:
    return [run_example(ir, ex) for ex in ir["examples"]]


# E0412 / E0413 on generated inputs.

class Generator:
    """Small random values of a declared type; records go into the interpreter's store."""

    TEXTS = ["a", "b", "c", "d", "e", "f"]

    def __init__(self, it: Interpreter, rnd: random.Random):
        self.it, self.rnd = it, rnd
        self.users = 0

    def value(self, tref: dict, constraints=None, depth=0):
        if tref.get("optional") and self.rnd.random() < 0.3:
            return None
        kind = tref["kind"]
        if kind == "alias":
            alias = self.it.ir["types"][tref["name"]]
            return self.value({**alias["base"], "optional": False}, alias.get("constraints"), depth)
        if kind == "scalar":
            return self.scalar(tref["name"], constraints or {})
        if kind == "struct":
            decl = self.it.ir["types"][tref["name"]]
            return {f: self.value(s["type"], s.get("constraints"), depth) for f, s in decl["fields"].items()}
        if kind == "enum":
            return self.rnd.choice(self.it.ir["types"][tref["name"]]["values"])
        if kind == "entity":
            return self.record(tref["name"], depth)
        if kind == "list":
            n = self.rnd.randint(0, 5 if depth == 0 else 2)
            return [self.value(tref["of"], None, depth + 1) for _ in range(n)]
        raise Unsupported(f"cannot generate {kind}")

    def scalar(self, name, c):
        if name == "Email":
            self.users += 1
            return f"user{self.users}@example.com"
        if name == "Text":
            return self.rnd.choice(self.TEXTS)
        if name in ("Integer", "Decimal"):
            low = int(c.get("min", 0))
            return self.rnd.randint(low, min(int(c.get("max", low + 2)), low + 2))
        if name == "Boolean":
            return self.rnd.random() < 0.5
        if name == "Timestamp":
            return parse_time(DEFAULT_NOW) + timedelta(hours=self.rnd.randint(0, 48))
        raise Unsupported(f"cannot generate {name}")

    def record(self, entity, depth):
        existing = self.it.store.all(entity)
        if existing and (depth > 6 or self.rnd.random() < 0.6):
            return self.rnd.choice(existing)
        if depth > 6:
            raise Unsupported("records nested too deeply")
        decl = self.it.ir["entities"][entity]
        values = {f: self.value(s["type"], s.get("constraints"), depth + 1) for f, s in decl["fields"].items()}
        state = self.rnd.choice(decl["states"]["values"]) if "states" in decl else None
        return self.it.create(entity, values, "generated", state=state)


def check_logic(ir: dict, trials: int = 300, seed: int = 0) -> list[tuple[str, str, str]]:
    """E0412 and E0413 for each logic, on generated inputs. Returns (at, code, message)."""
    problems = []
    for name, decl in ir["logic"].items():
        rnd = random.Random(f"{seed}:{name}")
        for _ in range(trials):
            it = Interpreter(ir)
            gen = Generator(it, rnd)
            try:
                args = [gen.value(spec["type"], spec.get("constraints")) for spec in decl["input"].values()]
                it.logic(name, args, {})
            except SpecError:
                continue  # input outside `requires`, or not valid: not a counterexample
            except Ambiguous as e:
                f = fields_read([g["ast"] for g in decl["guarantees"].values()])
                shown = ", ".join(f"{k} = {show(v, it.store, f)}" for k, v in e.inputs.items())
                problems.append((decl["at"], "E0412",
                                 f"the guarantees of {name} admit {len(e.results)} results for {shown}: "
                                 + " or ".join(show(r, it.store) for r in e.results[:2])
                                 + ". Add a guarantee that picks one (a tie-break)"))
                break
            except Unsatisfiable as e:
                f = fields_read([g["ast"] for g in decl["guarantees"].values()])
                shown = ", ".join(f"{k} = {show(v, it.store, f)}" for k, v in e.inputs.items())
                problems.append((decl["at"], "E0413", f"no result satisfies the guarantees of {name} for {shown}"))
                break
            except Unsupported as e:
                problems.append((decl["at"], "W0414", f"{name} is not checked for ambiguity: {e}"))
                break
    return problems
