"""The edges of a specification, read from its IR: the values where a backend written by
hand most easily differs from the interpreter, which sic verify's random sessions aim at
(tools/sic_verify.py, Requests). Nothing here knows a project: everything comes from the
IR's expressions, types and constraints.

  - time anchors: a Timestamp compared with `now`, or with `now` plus or minus a constant
    span (`item.bought_at < now - days(7)`, `input.booking.starts_at > now`): a request
    then runs at the instant on the edge for a record, or 1 ms either side;
  - spans: the constant spans the spec writes (hours(8), days(7)): two times of a
    request or of a record are often one span apart, or 1 ms more or less;
  - integer operands: the Integer fields and inputs that `+` or `-` adds up, which often
    take ±(2^53 - 1), so that a result out of the range of Integer gets written;
  - case-insensitive texts: the fields and inputs whose type says `case: insensitive`,
    which often take another case of a text already in the data, of a record with the
    same parent first (a unique key, a merge, an order);
  - sort keys: the fields an order_by or the guarantees of a logic compare, which often
    take a value a record already has, so that records tie on them and the tie-break
    decides;
  - compared inputs: an input compared with a field of the records a read goes through
    (`room.price_per_hour <= input.max_price`), which often takes a value of that field
    in the data: the edge of the comparison;
  - paired inputs: two inputs of a call compared with each other, maybe one span apart
    (`input.ends_at > input.starts_at`, `input.ends_at <= input.starts_at + hours(8)`),
    which often take values exactly that far apart, or 1 more or less;
  - input limits: an input compared with a constant (`input.by > minutes(0)`,
    `input.count <= 10`), which often takes it, or 1 either side.
"""

from __future__ import annotations

from datetime import timedelta

CMP = {"<", "<=", ">", ">=", "==", "!="}
UNITS = {"days": timedelta(days=1), "hours": timedelta(hours=1), "minutes": timedelta(minutes=1)}


def walk(node):
    """Every dict in a tree of the IR."""
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v)


def expressions(node, sel=None):
    """(ast, read) for each expression under node: read is the read (entity, row, where,
    order_by) whose row the expression may name, or None."""
    if isinstance(node, list):
        for v in node:
            yield from expressions(v, sel)
        return
    if not isinstance(node, dict):
        return
    if "ast" in node:
        yield node["ast"], sel
        return
    if "entity" in node and "row" in node and ("where" in node or "order_by" in node):
        sel = node
    for v in node.values():
        yield from expressions(v, sel)


def span(n) -> timedelta | None:
    """A constant span: days(7), hours(8), minutes(30)."""
    if (isinstance(n, dict) and n.get("k") == "call" and n.get("fn") in UNITS and len(n.get("args") or []) == 1
            and n["args"][0].get("k") == "lit" and isinstance(n["args"][0].get("value"), int)
            and not isinstance(n["args"][0]["value"], bool)):
        return UNITS[n["fn"]] * n["args"][0]["value"]
    return None


def top_input(n) -> str | None:
    """input.x -> x (an input of the call itself, not a field of its record)."""
    if (isinstance(n, dict) and n.get("k") == "field" and isinstance(n.get("of"), dict)
            and n["of"].get("k") == "var" and n["of"].get("name") == "input"):
        return n["name"]
    return None


def shifted(n) -> tuple[str | None, int]:
    """input.x -> (x, 0); input.x + span, input.x - span -> (x, ±ms); else (None, 0)."""
    if top_input(n):
        return top_input(n), 0
    if isinstance(n, dict) and n.get("k") == "binary" and n.get("op") in ("+", "-") and top_input(n["left"]):
        d = span(n["right"])
        if d is not None:
            ms = int(d / timedelta(milliseconds=1))
            return top_input(n["left"]), ms if n["op"] == "+" else -ms
    return None, 0


def constant(n):
    """A constant a value is compared with: a span (in ms, as the wire writes a Duration)
    or a number written in the spec; None otherwise."""
    if span(n) is not None:
        return int(span(n) / timedelta(milliseconds=1))
    if (isinstance(n, dict) and n.get("k") == "lit" and isinstance(n.get("value"), (int, float))
            and not isinstance(n.get("value"), bool)):
        return n["value"]
    return None


def is_now(n) -> bool:
    return isinstance(n, dict) and n.get("k") == "var" and n.get("name") == "now"


def offset(n) -> timedelta | None:
    """now -> 0; now + span, span + now -> span; now - span -> -span; otherwise None."""
    if is_now(n):
        return timedelta(0)
    if isinstance(n, dict) and n.get("k") == "binary" and n.get("op") in ("+", "-"):
        if is_now(n["left"]) and span(n["right"]) is not None:
            return span(n["right"]) if n["op"] == "+" else -span(n["right"])
        if n["op"] == "+" and is_now(n["right"]) and span(n["left"]) is not None:
            return span(n["left"])
    return None


def root(n) -> str | None:
    """The variable a chain of fields starts from (item in item.list.name), or None."""
    while isinstance(n, dict) and n.get("k") == "field":
        n = n.get("of")
    return n.get("name") if isinstance(n, dict) and n.get("k") == "var" else None


def type_name(n) -> str | None:
    t = n.get("type") if isinstance(n, dict) else None
    return t.get("name") if isinstance(t, dict) else None


def base(ir: dict, tref: dict) -> tuple[dict, dict]:
    """A type with its aliases resolved: (the type, the constraints of the aliases)."""
    c: dict = {}
    while tref.get("kind") == "alias":
        alias = ir["types"][tref["name"]]
        c = {**(alias.get("constraints") or {}), **c}
        tref = alias["base"]
    return tref, c


def insensitive(ir: dict, spec: dict) -> bool:
    t, c = base(ir, spec["type"])
    c = {**c, **(spec.get("constraints") or {})}
    return t.get("kind") == "scalar" and t.get("name") == "Text" and c.get("case") == "insensitive"


class Anchor:
    """A Timestamp (field, an expression of a row or of the input) compared with now +
    offset, in the read sel (None outside a read)."""

    def __init__(self, field: dict, offset: timedelta, sel: dict | None):
        self.field, self.offset, self.sel = field, offset, sel
        self.root = root(field)


class Edges:
    def __init__(self, ir: dict):
        self.ir = ir
        self.anchors: dict[tuple[str, str], list[Anchor]] = {}  # ("call"|"schedule", name) -> anchors
        self.spans: set[timedelta] = set()
        self.big_fields: set[tuple[str, str]] = set()  # (entity, field)
        self.big_inputs: set[tuple[str, str]] = set()  # (operation, input)
        self.sort_fields: set[tuple[str, str]] = set()
        self.compared: dict[tuple[str, str], set[tuple[str, str]]] = {}  # (operation, input) -> {(entity, field)}
        self.pairs: dict[str, set[tuple[str, str, int]]] = {}  # operation -> {(input, input, ms)}: a vs b + ms
        self.limits: dict[tuple[str, str], set] = {}  # (operation, input) -> {constant}: ms for a Duration
        self.ci_fields = {(e, f) for e, d in ir["entities"].items() for f, s in d["fields"].items()
                          if insensitive(ir, s)}
        self.ci_inputs = {(o, p) for o, d in ir["operations"].items() for p, s in d["input"].items()
                          if insensitive(ir, s)}
        self.times = [(e, f) for e, d in ir["entities"].items() for f, s in d["fields"].items()
                      if base(ir, s["type"])[0].get("name") == "Timestamp"]
        scopes = [(("call", n), d, n) for n, d in ir["operations"].items()] + \
                 [(("schedule", n), d, None) for n, d in ir["schedules"].items()] + \
                 [(("reaction", n), d, None) for n, d in ir["reactions"].items()]
        for scope, decl, op in scopes:
            for ast, sel in expressions(decl.get("steps") or []):
                self.read(scope, ast, sel, op)
        for decl in ir["logic"].values():
            for g in decl["guarantees"].values():
                for n in walk(g["ast"]):
                    self.sorted_by(n)
        for decl in (ir.get("rules") or {}).values():
            for n in walk(decl["expr"]["ast"]):
                if span(n) is not None:
                    self.spans.add(abs(span(n)))
        self.spans.discard(timedelta(0))

    def read(self, scope, ast: dict, sel: dict | None, op: str | None):
        for n in walk(ast):
            if span(n) is not None:
                self.spans.add(abs(span(n)))
            if n.get("k") == "binary" and n.get("op") in CMP and op and sel is not None:
                for x, y in ((n["left"], n["right"]), (n["right"], n["left"])):
                    if (x.get("k") == "field" and x["of"].get("k") == "var" and x["of"].get("name") == "input"
                            and y.get("k") == "field" and root(y) == sel["row"]
                            and (y["of"].get("type") or {}).get("kind") == "entity"):
                        self.compared.setdefault((op, x["name"]), set()).add((y["of"]["type"]["name"], y["name"]))
            if n.get("k") == "binary" and n.get("op") in CMP and op:
                for x, y in ((n["left"], n["right"]), (n["right"], n["left"])):
                    a, (b, ms) = top_input(x), shifted(y)
                    if a and b and a != b and type_name(x) == type_name(y):
                        self.pairs.setdefault(op, set()).add((a, b, ms))
                for x, y in ((n["left"], n["right"]), (n["right"], n["left"])):
                    c = constant(y)
                    if top_input(x) and c is not None:
                        self.limits.setdefault((op, top_input(x)), set()).add(c)
            if n.get("k") == "binary" and n.get("op") in CMP:
                for field, now in ((n["left"], n["right"]), (n["right"], n["left"])):
                    off = offset(now)
                    if off is None or type_name(field) != "Timestamp" or any(is_now(x) for x in walk(field)):
                        continue
                    a = Anchor(field, off, sel)
                    if a.root == "input" or (sel is not None and a.root == sel["row"]):
                        self.anchors.setdefault(scope, []).append(a)
            if n.get("k") == "binary" and n.get("op") in ("+", "-") and type_name(n) == "Integer":
                for x in (n["left"], n["right"]):
                    if x.get("k") != "field":
                        continue
                    of = x["of"]
                    if (of.get("type") or {}).get("kind") == "entity":
                        self.big_fields.add((of["type"]["name"], x["name"]))
                    elif op and of.get("k") == "var" and of.get("name") == "input":
                        self.big_inputs.add((op, x["name"]))
        if sel is not None:
            for key in sel.get("order_by") or []:
                for n in walk(key["expr"]["ast"]):
                    self.sorted_by(n)

    def sorted_by(self, n: dict):
        if n.get("k") == "field" and (n["of"].get("type") or {}).get("kind") == "entity":
            entity = n["of"]["type"]["name"]
            if entity in self.ir["entities"] and n["name"] in self.ir["entities"][entity]["fields"]:
                self.sort_fields.add((entity, n["name"]))


_CACHE: dict[int, tuple[dict, Edges]] = {}


def edges(ir: dict) -> Edges:
    hit = _CACHE.get(id(ir))
    if hit is None or hit[0] is not ir:
        hit = _CACHE[id(ir)] = (ir, Edges(ir))
    return hit[1]
