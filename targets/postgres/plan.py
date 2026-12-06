"""postgres@0.1 database pack, neutral layer: the IR's data and reads as plans that any
library can render.

A plan says what a read asks of the database, not how a library writes it. Each library
is a renderer of the same plans:

  targets/postgres/sql.py           SQL text, for drivers that take SQL (Rust's postgres)
  targets/typescript/drizzle.py     Drizzle's query builder

so the decisions (which conditions the database can evaluate, which values are
parameters, how text is compared and ordered, where missing values go) are taken once,
here, and every library inherits them.

Model(ir).tables()       the tables: columns, storage, references, enum values
Model(ir).select(sel)    a read: the conditions the database evaluates (`where`), the
                         ones left to the app (`rest`), the parameters, the order
Model(ir).unique(..)     a unique constraint as "groups of more than one record"
Model(ir).invariant(..)  an invariant as "a record where the condition is not true"
Model(ir).fallbacks()    the reads and constraints the database cannot evaluate, which the
                         app evaluates record by record: sic build warns (W0525)

Values that do not depend on the row (input.list, now - days(7), me) are parameters:
the app computes them, the renderer binds them. Each parameter has a kind:

  int    an integer: Integer, Duration in milliseconds, a record's id
  float  a number
  text   text
  bool   true or false
  time   a Timestamp
  ints   a list of records
  json   a struct or another list

Storage of a field:

  entity           bigint, foreign key          many<Entity>   bigint[]
  Text, Email      text                         Integer        bigint
  Decimal          double precision             Boolean        boolean
  Timestamp        timestamptz                  Duration       bigint (milliseconds)
  enum, state      text with a check            struct, list   jsonb

Order and equality follow the interpreter: text in code point order (collation "C"),
case-insensitive text through lower(), missing values last (first when descending),
ties by id.

Plan nodes, each a dict with "q":

  col    row, entity, name           a column of a row of the read ("id" for its id)
  sub    alias, entity, name, id     a column of the record whose id is `id`
  json   of, name, as                a field of a struct; `as` is its storage
  param  i, kind                     the i-th parameter (from 1)
  lit    value                       a constant
  isnull of, not                     of IS NULL (IS NOT NULL)
  eq     l, r, not, ci, nullsafe     l = r (<>); ci: through lower(); nullsafe: NULL
                                     equals NULL (IS NOT DISTINCT FROM)
  cmp    op, l, r, text, ci          l < r ...; text: in code point order
  and    l, r                        also: or
  not    of                          also: neg (numeric minus)
  case   if, then, else
  in     item, list                  item is one of the ids in list
  arith  op, l, r                    + - * / % on numbers
  shift  op, time, ms                a timestamp plus or minus milliseconds
  since  l, r                        milliseconds from r to l
  concat l, r                        text or id lists joined
  size   of, how                     how: ids, json (array length), text (characters)
  ms     of, unit                    of * unit (days(), hours(), minutes())
"""

from __future__ import annotations

import re

PACK = "postgres@0.1"
BOOL = {"kind": "scalar", "name": "Boolean"}


class Untranslatable(Exception):
    pass


def snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def conjuncts(n: dict) -> list[dict]:
    if n.get("k") == "binary" and n.get("op") == "&&":
        return conjuncts(n["left"]) + conjuncts(n["right"])
    return [n]


def conjoin(ns: list[dict]) -> dict | None:
    out = None
    for n in ns:
        out = n if out is None else {"k": "binary", "op": "&&", "left": out, "right": n, "type": BOOL}
    return out


SCALAR_STORAGE = {"Text": "text", "Email": "text", "Date": "text", "Integer": "int",
                  "Decimal": "float", "Boolean": "bool", "Timestamp": "time", "Duration": "int"}
SCALAR_PARAM = {"Text": "text", "Email": "text", "Date": "text", "Integer": "int",
                "Decimal": "float", "Boolean": "bool", "Timestamp": "time", "Duration": "int"}
TEXT = ("Text", "Email", "Date")


class Model:
    def __init__(self, ir: dict):
        self.ir = ir

    # Types.

    def base(self, t: dict) -> dict:
        """An alias resolved to what it stands for, optionality kept."""
        while t.get("kind") == "alias":
            t = {**self.ir["types"][t["name"]]["base"], "optional": t.get("optional", False)}
        return t

    def is_ci(self, t: dict) -> bool:
        alias = t.get("alias") or (t.get("name") if t.get("kind") == "alias" else None)
        return (self.ir["types"].get(alias or "", {}).get("constraints") or {}).get("case") == "insensitive"

    def field_decl(self, entity: str, name: str) -> dict:
        if name == "state":
            return {"type": {"kind": "enum", "name": f"{entity}.state"}}
        return self.ir["entities"][entity]["fields"][name]

    def storage(self, t: dict) -> str:
        """How a field is stored: id, ids, text, int, float, bool, time, enum, json."""
        t = self.base(t)
        k = t["kind"]
        if k == "entity":
            return "id"
        if k == "list":
            return "ids" if self.base(t["of"])["kind"] == "entity" else "json"
        if k == "enum":
            return "enum"
        if k == "scalar":
            return SCALAR_STORAGE[t["name"]]
        return "json"

    def columns(self, entity: str) -> list[tuple[str, str, bool]]:
        """(field, storage, optional) for every column but id, state last."""
        e = self.ir["entities"][entity]
        cols = [(f, self.storage(s["type"]), bool(s["type"].get("optional"))) for f, s in e["fields"].items()]
        if "states" in e:
            cols.append(("state", "enum", False))
        return cols

    def tables(self) -> list[dict]:
        """Every table, in the IR's order:
          {entity, name, at, columns: [{name, storage, optional, scalar?, values?,
                                         references?: {entity, table, on_delete}}],
           keys: [{columns, ci}], lists: [column]}
        keys: the fields of each unique without where, which the database indexes:
        the end of a transaction groups the rows by them, a login looks a User up by email.
        lists: the many<...> columns, indexed for "contains" (GIN).
        on_delete is cascade, clear or restrict. A many<Entity> column lists ids: the
        app removes a deleted id from it."""
        out = []
        for name, e in self.ir["entities"].items():
            cols = []
            for f, s in e["fields"].items():
                t = self.base(s["type"])
                col = {"name": f, "storage": self.storage(t), "optional": bool(t.get("optional"))}
                if t["kind"] == "scalar":
                    col["scalar"] = t["name"]
                if t["kind"] == "enum":
                    col["values"] = list(self.ir["types"][t["name"]]["values"])
                if col["storage"] == "id":
                    col["references"] = {"entity": t["name"], "table": snake(t["name"]),
                                         "on_delete": s.get("on_delete", "restrict")}
                if col["storage"] == "ids":
                    target = self.base(t["of"])["name"]
                    col["references"] = {"entity": target, "table": snake(target), "on_delete": "clear"}
                cols.append(col)
            if "states" in e:
                cols.append({"name": "state", "storage": "enum", "optional": False,
                             "values": list(e["states"]["values"])})
            t = {"entity": name, "name": snake(name), "at": e.get("at", "built-in"), "columns": cols}
            keys = [{"columns": list(u["fields"]),
                     "ci": [self.is_ci(self.field_decl(name, f)["type"]) for f in u["fields"]]}
                    for u in e.get("unique") or [] if "where" not in u]
            if keys:
                t["keys"] = keys
            lists = [c["name"] for c in cols if c["storage"] == "ids"]
            if lists:
                t["lists"] = lists
            if e.get("unlinkable"):
                t["ids"] = "random"  # D40: ids that do not follow the order of creation
            out.append(t)
        return out

    def param_kind(self, t: dict) -> str:
        t = self.base(t)
        k = t["kind"]
        if k == "entity":
            return "int"
        if k == "enum":
            return "text"
        if k == "scalar":
            return SCALAR_PARAM[t["name"]]
        if k == "list":
            return "ints" if self.base(t["of"])["kind"] == "entity" else "json"
        if k == "struct":
            return "json"
        raise Untranslatable(f"parameter of kind {k}")

    # Reads.

    def select(self, sel: dict) -> dict:
        """A read as a plan:
          entity, table, row   the entity read, its table, its row variable
          where    the conditions the database evaluates, as plan nodes (all must hold)
          params   [{"ast", "kind"}]: the app's values for parameters 1, 2...
          rest     the conditions left to the app, as one AST (or None)
          order    [{"expr", "desc", "text", "ci"}], then by id; [] when ordered is False
          ordered  True when the database gives the order the read asks for
          counts   how many conditions went to the database, out of how many
        """
        entity, row = sel["entity"], sel["row"]
        params: list[dict] = []
        done, rest = [], []
        parts = conjuncts(sel["where"]["ast"]) if "where" in sel else []
        for c in parts:
            trial = list(params)
            try:
                node = Ctx(self, {row: ("r0", entity)}, trial).x(c)
            except Untranslatable:
                rest.append(c)
                continue
            params[:] = trial
            done.append(node)
        keys, ordered = [], True
        for o in sel.get("order_by") or []:
            trial = list(params)
            try:
                keys.append(Ctx(self, {row: ("r0", entity)}, trial).order_key(o["expr"]["ast"], o["desc"]))
                params[:] = trial
            except Untranslatable:
                ordered = False
                keys = []
                break
        return {"entity": entity, "table": snake(entity), "row": row, "where": done, "params": params,
                "rest": conjoin(rest), "order": keys, "ordered": ordered, "counts": (len(done), len(parts))}

    def fallbacks(self) -> list[str]:
        """`<at>: warning: W0525 ...` for each read whose conditions or order the database
        cannot evaluate, and each unique or invariant it cannot check: on a database these
        load the records they read one by one, which a large table makes slow."""
        out: list[str] = []

        def walk(n, at):
            if isinstance(n, list):
                for v in n:
                    walk(v, at)
                return
            if not isinstance(n, dict):
                return
            at = n.get("at") or at
            if {"mode", "entity", "row"} <= n.keys():
                p = self.select(n)
                done, total = p["counts"]
                where = f" where {n['where']['src']}" if "where" in n else ""
                if done < total:
                    which = "none of its conditions" if done == 0 else f"{total - done} of its {total} conditions"
                    out.append(f"{at}: warning: W0525 the read of {n['entity']}{where}: the database cannot evaluate "
                               f"{which}: the app checks {'it' if total - done == 1 else 'them'} on each record it reads")
                elif not p["ordered"]:
                    out.append(f"{at}: warning: W0525 the read of {n['entity']}{where}: the database cannot give "
                               f"its order, the app sorts the records it reads")
            for v in n.values():
                walk(v, at)

        for kind in ("operations", "reactions", "schedules", "rules"):
            for decl in (self.ir.get(kind) or {}).values():
                walk(decl, decl.get("at"))
        for name, e in self.ir["entities"].items():
            row = e.get("row", "user")
            for u in e.get("unique") or []:
                if self.unique(name, u, row) is None:
                    out.append(f"{u.get('at') or e.get('at')}: warning: W0525 unique ({', '.join(u['fields'])}) of "
                               f"{name}: the database cannot check it, the app reads every {name} at the end of "
                               f"each transaction that writes one")
            for iname, inv in (e.get("invariants") or {}).items():
                if self.invariant(name, inv["ast"], row) is None:
                    out.append(f"{inv.get('at') or e.get('at')}: warning: W0525 the invariant {iname} of {name}: the "
                               f"database cannot check it, the app reads every {name} at the end of each "
                               f"transaction that writes one")
        return sorted(set(out))

    def page(self, sel: dict, after: bool) -> dict | None:
        """A page of a page<E> query in the database: the read's plan with, when `after`,
        the records after the one whose id is `after` in the read's order (its keys read in
        the database, ties by id), and `limit` (the input's limit plus one, to know if a
        page follows). None when the database cannot give the whole page: a condition or
        the order is left to the app.

        Parameters: the read's, then `after` (when given), then the limit."""
        p = Model.select(self, sel)
        if p["rest"] is not None or not p["ordered"]:
            return None
        entity = sel["entity"]
        params = list(p["params"])
        where = list(p["where"])
        inp = lambda name, t: {"k": "field", "of": {"k": "var", "name": "input", "type": {"kind": "record"}},  # noqa: E731
                               "name": name, "type": t}
        if after:
            params.append({"ast": inp("after", {"kind": "entity", "name": entity}), "kind": "int"})
            a = {"q": "param", "i": len(params), "kind": "int"}

            def at_after(n):
                """The same key, of the record `after`."""
                if isinstance(n, dict):
                    if n.get("q") == "col" and n.get("row") == "r0":
                        return {"q": "sub", "alias": "ra", "entity": entity, "name": n["name"], "id": a}
                    return {k: at_after(v) for k, v in n.items()}
                if isinstance(n, list):
                    return [at_after(v) for v in n]
                return n

            def both(x, y):
                return y if x is None else {"q": "and", "l": x, "r": y}

            chain, ties = None, None
            for o in p["order"]:
                e, v = o["expr"], at_after(o["expr"])
                cmp = {"q": "cmp", "op": "<" if o["desc"] else ">", "l": e, "r": v, "text": o["text"], "ci": o["ci"]}
                if o["desc"]:  # descending, missing first: after v come the present values below it
                    beyond = {"q": "and", "l": {"q": "isnull", "of": e, "not": True},
                              "r": {"q": "or", "l": {"q": "isnull", "of": v, "not": False}, "r": cmp}}
                else:  # ascending, missing last: after v come the values above it, then the missing
                    beyond = {"q": "and", "l": {"q": "isnull", "of": v, "not": True},
                              "r": {"q": "or", "l": {"q": "isnull", "of": e, "not": False}, "r": cmp}}
                step = both(ties, beyond)
                chain = step if chain is None else {"q": "or", "l": chain, "r": step}
                ties = both(ties, {"q": "eq", "l": e, "r": v, "not": False, "ci": o["ci"], "nullsafe": True})
            last = both(ties, {"q": "cmp", "op": ">", "l": {"q": "col", "row": "r0", "entity": entity, "name": "id"},
                               "r": a, "text": False, "ci": False})
            where.append(last if chain is None else {"q": "or", "l": chain, "r": last})
        params.append({"ast": {"k": "binary", "op": "+", "left": inp("limit", {"kind": "scalar", "name": "Integer"}),
                               "right": {"k": "lit", "value": 1, "type": {"kind": "scalar", "name": "Integer"}},
                               "type": {"kind": "scalar", "name": "Integer"}}, "kind": "int"})
        return {**p, "where": where, "params": params, "limit": len(params)}

    def unique(self, entity: str, u: dict, row: str) -> dict | None:
        """{entity, table, where: node or None, keys: [{expr, ci}]}: the constraint is
        broken when a group of records with the same keys (among those where holds) has
        more than one. None when the database cannot say."""
        params: list[dict] = []
        try:
            ctx = Ctx(self, {row: ("r0", entity)}, params)
            where = ctx.x(u["where"]["ast"]) if "where" in u else None
            keys = []
            for f in u["fields"]:
                t = self.field_decl(entity, f)["type"]
                keys.append({"expr": {"q": "col", "row": "r0", "entity": entity, "name": f}, "ci": self.is_ci(t)})
        except Untranslatable:
            return None
        if params:
            return None
        return {"entity": entity, "table": snake(entity), "where": where, "keys": keys}

    def invariant(self, entity: str, ast: dict, row: str) -> dict | None:
        """{entity, table, cond}: broken when a record exists where cond is not true."""
        params: list[dict] = []
        try:
            cond = Ctx(self, {row: ("r0", entity)}, params).x(ast)
        except Untranslatable:
            return None
        if params:
            return None
        return {"entity": entity, "table": snake(entity), "cond": cond}


class Ctx:
    """Planning of one condition. rows: variable -> (alias, entity)."""

    def __init__(self, model: Model, rows: dict, params: list):
        self.m = model
        self.rows = rows
        self.params = params
        self.n = len(rows)

    def alias(self) -> str:
        a = f"r{self.n}"
        self.n += 1
        return a

    def uses_row(self, n) -> bool:
        if isinstance(n, dict):
            if n.get("k") == "var" and n.get("name") in self.rows:
                return True
            if n.get("k") == "rule":
                return any(self.uses_row(a) for a in n["args"])
            if n.get("k") == "me":  # the caller's record: its own read, a parameter here
                return False
            return any(self.uses_row(v) for key, v in n.items() if key != "type")
        if isinstance(n, list):
            return any(self.uses_row(v) for v in n)
        return False

    def param(self, n: dict) -> dict:
        if n.get("k") == "lit" and (n.get("type") or {}).get("name") != "Timestamp":
            return {"q": "lit", "value": n["value"]}
        kind = self.m.param_kind(n.get("type") or {})
        self.params.append({"ast": n, "kind": kind})
        return {"q": "param", "i": len(self.params), "kind": kind}

    def ty(self, n: dict) -> dict:
        return self.m.base(n.get("type") or {})

    def x(self, n: dict) -> dict:
        if not self.uses_row(n):
            return self.param(n)
        k = n["k"]
        if k == "var":
            alias, entity = self.rows[n["name"]]
            return {"q": "col", "row": alias, "entity": entity, "name": "id"}
        if k == "lit":
            return {"q": "lit", "value": n["value"]}
        if k == "field":
            return self.field(n)
        if k == "binary":
            return self.binary(n)
        if k == "not":
            return {"q": "not", "of": self.x(n["of"])}
        if k == "neg":
            return {"q": "neg", "of": self.x(n["of"])}
        if k == "cond":
            return {"q": "case", "if": self.x(n["if"]), "then": self.x(n["then"]), "else": self.x(n["else"])}
        if k == "rule":
            return self.x(self.inline(n))
        if k == "call":
            return self.call(n)
        if k == "method" and n["name"] == "size":
            return self.size(n["of"])
        if k == "method" and n["name"] in ("startsWith", "endsWith", "contains"):
            arg = n["args"][0]
            ci = self.m.is_ci(n["of"].get("type") or {}) or self.m.is_ci(arg.get("type") or {})
            return {"q": "texthas", "how": n["name"], "l": self.x(n["of"]), "r": self.x(arg), "ci": ci}
        raise Untranslatable(k)

    def inline(self, n: dict) -> dict:
        """A rule's expression with its parameters replaced by the arguments."""
        rule = self.m.ir["rules"][n["name"]]
        binding = dict(zip(rule["params"], n["args"]))

        def sub(m):
            if isinstance(m, dict):
                if m.get("k") == "var" and m.get("name") in binding:
                    return binding[m["name"]]
                if m.get("k") == "macro" and m.get("var") in binding:
                    raise Untranslatable("shadowed rule parameter")
                return {key: (v if key == "type" else sub(v)) for key, v in m.items()}
            if isinstance(m, list):
                return [sub(v) for v in m]
            return m

        return sub(rule["expr"]["ast"])

    def field(self, n: dict) -> dict:
        of = n["of"]
        ot = self.ty(of)
        name = n["name"]
        if ot["kind"] == "entity":
            entity = ot["name"]
            if of.get("k") == "var" and of["name"] in self.rows:
                return {"q": "col", "row": self.rows[of["name"]][0], "entity": entity, "name": name}
            a = self.alias()
            return {"q": "sub", "alias": a, "entity": entity, "name": name, "id": self.x(of)}
        if ot["kind"] == "struct":
            inner = self.x(of)
            return {"q": "json", "of": inner, "name": name, "as": self.m.storage(self.ty(n))}
        raise Untranslatable("field of " + ot["kind"])

    def binary(self, n: dict) -> dict:
        op, l, r = n["op"], n["left"], n["right"]
        if op in ("&&", "||"):
            return {"q": "and" if op == "&&" else "or", "l": self.x(l), "r": self.x(r)}
        lt, rt = self.ty(l), self.ty(r)
        if op in ("==", "!="):
            null_l = l.get("k") == "lit" and l.get("value") is None
            null_r = r.get("k") == "lit" and r.get("value") is None
            if null_l or null_r:
                other = r if null_l else l
                return {"q": "isnull", "of": self.x(other), "not": op == "!="}
            a, b = self.x(l), self.x(r)
            ci = self.m.is_ci(l.get("type") or {}) or self.m.is_ci(r.get("type") or {})
            nullsafe = bool(lt.get("optional") or rt.get("optional") or self.maybe_null(l) or self.maybe_null(r))
            return {"q": "eq", "l": a, "r": b, "not": op == "!=", "ci": ci, "nullsafe": nullsafe}
        if op == "in":
            if self.m.storage(rt) != "ids":
                raise Untranslatable("in on a JSON list")
            return {"q": "in", "item": self.x(l), "list": self.x(r)}
        if op in ("<", "<=", ">", ">="):
            a, b = self.x(l), self.x(r)
            if lt.get("kind") == "scalar" and lt.get("name") in TEXT:
                ci = self.m.is_ci(l.get("type") or {}) or self.m.is_ci(r.get("type") or {})
                return {"q": "cmp", "op": op, "l": a, "r": b, "text": True, "ci": ci}
            if lt.get("kind") not in ("scalar", "enum"):
                raise Untranslatable("order of " + lt.get("kind", "?"))
            return {"q": "cmp", "op": op, "l": a, "r": b, "text": False, "ci": False}
        a, b = self.x(l), self.x(r)
        ln, rn = lt.get("name"), rt.get("name")
        if op in ("+", "-") and ln == "Timestamp" and rn == "Duration":
            return {"q": "shift", "op": op, "time": a, "ms": b, "at": n.get("at")}
        if op == "+" and ln == "Duration" and rn == "Timestamp":
            return {"q": "shift", "op": "+", "time": b, "ms": a, "at": n.get("at")}
        if op == "-" and ln == "Timestamp" and rn == "Timestamp":
            return {"q": "since", "l": a, "r": b}
        if op == "+" and (ln in ("Text", "Email") or lt.get("kind") == "list"):
            if lt.get("kind") == "list" and self.m.storage(lt) != "ids":
                raise Untranslatable("+ on a JSON list")
            return {"q": "concat", "l": a, "r": b}
        if op in ("+", "-", "*", "/", "%") and ln in ("Integer", "Decimal", "Duration"):
            return {"q": "arith", "op": op, "l": a, "r": b}
        raise Untranslatable(f"operator {op}")

    def maybe_null(self, n: dict) -> bool:
        """A field read through an optional reference or struct can be NULL in the
        database even when the checker narrowed its type: compare it null-safely."""
        if n.get("k") != "field":
            return False
        of = n["of"]
        ot = self.ty(of)
        decl = {}
        if ot.get("kind") == "entity" and n["name"] != "state":
            decl = self.m.ir["entities"][ot["name"]]["fields"].get(n["name"], {})
        elif ot.get("kind") == "struct":
            decl = self.m.ir["types"][ot["name"]]["fields"].get(n["name"], {})
        return bool((decl.get("type") or {}).get("optional")) or self.maybe_null(of)

    def call(self, n: dict) -> dict:
        fn, args = n["fn"], n["args"]
        if fn == "has":
            f = args[0]
            if self.ty(f["of"]).get("kind") == "struct":
                return {"q": "isnull", "of": {"q": "json", "of": self.x(f["of"]), "name": f["name"], "as": "text"},
                        "not": True}
            return {"q": "isnull", "of": self.x(f), "not": True}
        if fn in ("days", "hours", "minutes"):
            unit = {"days": 86_400_000, "hours": 3_600_000, "minutes": 60_000}[fn]
            return {"q": "ms", "of": self.x(args[0]), "unit": unit}
        if fn == "size":
            return self.size(args[0])
        if fn == "date":
            return {"q": "dateof", "of": self.x(args[0]), "tz": self.m.ir["project"].get("timezone") or "UTC"}
        raise Untranslatable(fn)

    def size(self, n: dict) -> dict:
        t = self.ty(n)
        if t.get("kind") == "list":
            return {"q": "size", "of": self.x(n), "how": "ids" if self.m.storage(t) == "ids" else "json"}
        if t.get("name") in ("Text", "Email"):
            return {"q": "size", "of": self.x(n), "how": "text"}
        raise Untranslatable("size")

    def order_key(self, n: dict, desc: bool) -> dict:
        t = self.ty(n)
        if t.get("kind") not in ("scalar", "enum", "entity"):
            raise Untranslatable("order by " + t.get("kind", "?"))
        expr = self.x(n)
        text = t.get("kind") == "enum" or (t.get("kind") == "scalar" and t.get("name") in TEXT)
        ci = text and t.get("kind") == "scalar" and self.m.is_ci(n.get("type") or {})
        return {"expr": expr, "desc": desc, "text": text, "ci": ci}
