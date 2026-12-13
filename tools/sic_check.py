"""Semantic checks of a SicLang project, run after the structural ones.

It resolves every name across modules, infers the types of CEL expressions, and
reports the compiler errors of language 0.1:

  E0101 unknown name               E0102 name from a module missing in `uses`
  E0103 unknown field              E0104 unknown variable or record name
  E0105 unknown function           E0106 wrong number of arguments
  E0107 name used twice            E0109 a bare word that is both a name and a value of the enum
  E0207 reference to a deletable entity without on_delete
  E0208 required field not set     E0209 clear on a field that is not optional
  E0210 type mismatch              E0215 `one` not covered by a unique constraint
  E0221 optional value read without has() or != null
  E0231 text in a unique constraint without `case`
  E0241 unknown state, value or transition
  E0242 state changed outside a transition
  E0251 example expects an error the target cannot produce
  E0261 a query that changes data
  E0262 page<E> on something that is not an entity, or `page` without an output page<E>
  E0263 a page<E> query that does not end by returning an `all` read of E with order_by
  W0108 optional field never assigned

E0412 (guarantees that admit several results) needs the reference interpreter: it is
checked by tools/sic_run.py on the IR.

Every expression the checker types is also kept, with the type of each node, in
Project.typed: tools/sic_ir.py builds the IR from it.
"""

from __future__ import annotations

import re
from datetime import date
from dataclasses import dataclass, field, replace

import celpy
from lark import Token, Tree

SCALARS = {"Text", "Integer", "Decimal", "Boolean", "Date", "Timestamp", "Duration", "Email"}
CATEGORY = {"Text": "text", "Email": "text", "Integer": "number", "Decimal": "number"}
DURATION_TEXT = re.compile(r"^(?:(\d+) )?(minute|hour|day|week)s?$")  # as in `every`
WORD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def real_date(text: str) -> bool:
    try:
        date.fromisoformat(text)
        return True
    except ValueError:
        return False


TEXT_METHODS = ("startsWith", "endsWith", "contains")  # CEL's, without matches (D37)
TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,3})?)?Z$")
FAMILY = {
    "type": "type", "entity": "type", "event": "type",
    "rule": "rule", "logic": "logic", "integration": "integration",
    "operation": "callable", "query": "callable",
    "schedule": "schedule", "fixture": "fixture",
}
WRITES = ("create", "update", "apply", "delete", "emit")
PAGE = re.compile(r"^page<(\w+)>$")
DEFAULT_PAGE = 50  # the size of a page<E> query without `page`


@dataclass(frozen=True)
class Ty:
    kind: str  # scalar entity struct enum list record map null any
    name: str | None = None
    elem: "Ty | None" = None
    opt: bool = False
    fields: tuple = ()  # record fields: ((name, Ty), ...)
    many: bool = False  # list declared as many<E>
    alias: str | None = field(default=None, compare=False)  # ItemName behind Text, for targets
    node: int | None = field(default=None, compare=False)  # a map: the id of its node (D48)

    def solid(self) -> "Ty":
        return replace(self, opt=False) if self.opt else self

    def show(self) -> str:
        if self.kind == "list":
            base = f"{'many' if self.many else 'list'}<{self.elem.show() if self.elem else '?'}>"
        elif self.kind in ("record", "map"):
            base = "{" + ", ".join(n for n, _ in self.fields) + "}"
        else:
            base = self.name or self.kind
        return base + ("?" if self.opt else "")


ANY = Ty("any")
NULL = Ty("null")
BOOL = Ty("scalar", "Boolean")
INT = Ty("scalar", "Integer")
TEXT = Ty("scalar", "Text")
TIME = Ty("scalar", "Timestamp")
DURATION = Ty("scalar", "Duration")
USER = Ty("entity", "User")
DAY = Ty("scalar", "Date")


def snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def to_cel(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return "[" + ", ".join(to_cel(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f'"{k}": {to_cel(v)}' for k, v in value.items()) + "}"
    return str(value)


# CEL parse tree (cel-python, lark) -> small tuple AST.

OPS = {
    "relation_eq": "==", "relation_ne": "!=", "relation_lt": "<", "relation_le": "<=",
    "relation_gt": ">", "relation_ge": ">=", "relation_in": "in",
    "addition_add": "+", "addition_sub": "-",
    "multiplication_mul": "*", "multiplication_div": "/", "multiplication_mod": "%",
}


def conv(t):
    if isinstance(t, Token):
        return ("id", str(t))
    d, ch = t.data, t.children
    if d == "expr":
        return conv(ch[0]) if len(ch) == 1 else ("cond", conv(ch[0]), conv(ch[1]), conv(ch[2]))
    if d in ("conditionalor", "conditionaland"):
        if len(ch) == 1:
            return conv(ch[0])
        return ("bin", "||" if d == "conditionalor" else "&&", conv(ch[0]), conv(ch[1]))
    if d in ("relation", "addition", "multiplication"):
        if len(ch) == 1:
            return conv(ch[0])
        op, rhs = ch
        return ("bin", OPS.get(op.data, op.data), conv(op.children[0]), conv(rhs))
    if d == "unary":
        if len(ch) == 1:
            return conv(ch[0])
        node = conv(ch[-1])
        for op in reversed(ch[:-1]):
            node = ("not", node) if op.data == "unary_not" else ("neg", node)
        return node
    if d in ("member", "primary", "paren_expr"):
        return conv(ch[0])
    if d == "member_dot":
        return ("sel", conv(ch[0]), str(ch[1]))
    if d == "member_dot_arg":
        return ("mcall", conv(ch[0]), str(ch[1]), args_of(ch[2] if len(ch) > 2 else None))
    if d == "member_index":
        return ("index", conv(ch[0]), conv(ch[1]))
    if d in ("ident", "dot_ident"):
        return ("id", str(ch[-1]))
    if d in ("ident_arg", "dot_ident_arg"):
        rest = [c for c in ch if isinstance(c, Tree)]
        name = [c for c in ch if isinstance(c, Token)][-1]
        return ("call", str(name), args_of(rest[0] if rest else None))
    if d == "literal":
        tok = ch[0]
        kind = tok.type
        if kind == "NULL_LIT":
            return ("lit", "null", None)
        if kind == "BOOL_LIT":
            return ("lit", "bool", tok == "true")
        if kind in ("INT_LIT", "UINT_LIT"):
            return ("lit", "int", tok)
        if kind == "FLOAT_LIT":
            return ("lit", "float", tok)
        if kind == "STRING_LIT":
            return ("lit", "string", str(tok)[1:-1])
        return ("lit", "other", tok)
    if d == "list_lit":
        return ("list", args_of(ch[0] if ch else None))
    if d == "map_lit":
        inits = ch[0].children if ch else []
        return ("map", [(conv(inits[i]), conv(inits[i + 1])) for i in range(0, len(inits), 2)])
    return ("unknown", d)


def args_of(t):
    return [conv(c) for c in t.children] if t is not None else []


def path_of(n) -> str | None:
    if n[0] == "id":
        return n[1]
    if n[0] == "sel":
        base = path_of(n[1])
        return f"{base}.{n[2]}" if base else None
    return None


def fmt(n, rename: dict) -> str:
    k = n[0]
    if k == "id":
        return rename.get(n[1], n[1])
    if k == "lit":
        return repr(n[2])
    if k == "sel":
        return f"{fmt(n[1], rename)}.{n[2]}"
    if k == "call":
        return f"{n[1]}({','.join(fmt(a, rename) for a in n[2])})"
    if k == "mcall":
        return f"{fmt(n[1], rename)}.{n[2]}({','.join(fmt(a, rename) for a in n[3])})"
    if k == "bin":
        return f"({fmt(n[2], rename)}{n[1]}{fmt(n[3], rename)})"
    if k in ("not", "neg"):
        return ("!" if k == "not" else "-") + fmt(n[1], rename)
    if k == "cond":
        return f"({fmt(n[1], rename)}?{fmt(n[2], rename)}:{fmt(n[3], rename)})"
    if k == "list":
        return "[" + ",".join(fmt(a, rename) for a in n[1]) + "]"
    return str(n)


def conjuncts(n) -> list:
    if n[0] == "bin" and n[1] == "&&":
        return conjuncts(n[2]) + conjuncts(n[3])
    return [n]


def facts(n) -> tuple[frozenset, frozenset]:
    """Paths known to be present when n is true (pos) and when n is false (neg)."""
    k = n[0]
    if k == "call" and n[1] == "has" and len(n[2]) == 1 and path_of(n[2][0]):
        return frozenset({path_of(n[2][0])}), frozenset()
    if k == "bin" and n[1] in ("==", "!="):
        left, right = n[2], n[3]
        other = right if left == ("lit", "null", None) else left if right == ("lit", "null", None) else None
        if other is not None and path_of(other):
            p = frozenset({path_of(other)})
            return (p, frozenset()) if n[1] == "!=" else (frozenset(), p)
    if k == "not":
        pos, neg = facts(n[1])
        return neg, pos
    if k == "bin" and n[1] in ("&&", "||"):
        pa, na = facts(n[2])
        pb, nb = facts(n[3])
        if n[1] == "&&":
            return pa | pb, na & nb
        return pa & pb, na | nb
    return frozenset(), frozenset()


def touches(n, name: str) -> bool:
    if n[0] == "id":
        return n[1] == name
    return any(touches(c, name) for c in n[1:] if isinstance(c, tuple)) or any(
        touches(a, name) for c in n[1:] if isinstance(c, list) for a in c
    )


# Project and checks.

class Project:
    def __init__(self, decls, report, line_of):
        self.decls = decls
        self.report = report
        self.line_of = line_of
        self.env = celpy.Environment()
        self.ast_cache: dict[str, object] = {}
        self.module_of = {}
        self.uses = {}
        self.by: dict[str, dict] = {}
        for d in decls:
            if d.kind == "module":
                self.module_of.setdefault(d.file, d.name)
                self.uses[d.name] = set(d.doc.get("uses", []))
        for d in decls:
            fam = FAMILY.get(d.kind)
            if fam:
                self.by.setdefault(fam, {}).setdefault(d.name, d)
        self.deletable: dict[str, tuple] = {}
        self.assigned: set[tuple[str, str]] = set()
        # Values leaving an operation that its type must check (D51): (id(decl), path).
        self.narrowed: set[tuple] = set()
        # Typed expressions, for the IR: (id(decl), path) -> (ast, {id(node): Ty}).
        self.typed: dict[tuple, tuple] = {}
        self._types: dict | None = None

    def parse(self, value):
        src = to_cel(value)
        if src not in self.ast_cache:
            try:
                self.ast_cache[src] = conv(self.env.compile(src))
            except Exception:
                self.ast_cache[src] = None
        return self.ast_cache[src]

    def get(self, family, name):
        return self.by.get(family, {}).get(name)

    def crud_target(self, name):
        for d in self.decls:
            if d.kind == "crud":
                for action in d.doc.get("actions") or []:
                    if CRUD.get(action, "") + d.name == name:
                        return CrudTarget(self, d, action)
        return None

    def me_entity(self):
        """The entity whose record is the caller's (`me: <field>`, D39), or None."""
        for d in self.decls:
            if d.kind == "entity" and "me" in d.doc:
                return d
        return None

    def entity_decl(self, name):
        d = self.get("type", name)
        return d if d is not None and d.kind == "entity" else None

    def resolve(self, ref: str, checker=None, path=()) -> Ty:
        """Type of a type reference; reports unknown names only with a checker."""
        opt = ref.endswith("?")
        core = ref.rstrip("?")
        m = re.match(r"^(list|many)<(\w+)>$", core)
        if m:
            elem = self.named(m.group(2), checker, path)
            return Ty("list", elem=elem, opt=opt, many=m.group(1) == "many")
        m = PAGE.match(core)
        if m:
            elem = self.named(m.group(1), checker, path)
            if checker is not None and elem.kind not in ("entity", "any"):
                checker.err("E0262", f"page<{m.group(1)}>: a page holds records, and {m.group(1)} is not an entity", path)
            return page_type(elem)
        return replace(self.named(core, checker, path), opt=opt)

    def named(self, name, checker, path) -> Ty:
        if name in SCALARS:
            return Ty("scalar", name)
        if name == "User":
            return USER
        d = checker.lookup("type", name, path, "type") if checker else self.get("type", name)
        if d is None:
            return ANY
        if d.kind == "entity":
            return Ty("entity", name)
        if d.kind == "event":
            return self.record(d.doc["fields"])
        if "base" in d.doc:
            return replace(self.resolve(d.doc["base"]), opt=False, alias=name)
        if "values" in d.doc:
            return Ty("enum", name)
        return Ty("struct", name)

    def record(self, fields: dict) -> Ty:
        return Ty("record", fields=tuple((k, self.field_type(v)) for k, v in fields.items()))

    def field_type(self, spec) -> Ty:
        return self.resolve(spec if isinstance(spec, str) else spec["type"])

    def fields_of(self, ty: Ty) -> dict | None:
        if ty.kind == "record":
            return dict(ty.fields)
        if ty.kind == "entity":
            if ty.name == "User":
                return {"email": Ty("scalar", "Email")}
            d = self.entity_decl(ty.name)
            if d is None:
                return None
            out = {k: self.field_type(v) for k, v in d.doc["fields"].items()}
            if "states" in d.doc:
                out["state"] = Ty("enum", f"{ty.name}.state")
            return out
        if ty.kind == "struct":
            d = self.get("type", ty.name)
            return {k: self.field_type(v) for k, v in d.doc["fields"].items()} if d else None
        return None

    def enum_values(self, ty: Ty) -> list | None:
        if ty.kind != "enum":
            return None
        if ty.name.endswith(".state"):
            d = self.entity_decl(ty.name.split(".")[0])
            return d.doc["states"]["values"] if d else None
        d = self.get("type", ty.name)
        return d.doc.get("values") if d else None

    def required_fields(self, entity: str) -> set:
        d = self.entity_decl(entity)
        if d is None:
            return set()
        out = set()
        for k, spec in d.doc["fields"].items():
            ref = spec if isinstance(spec, str) else spec["type"]
            has_default = isinstance(spec, dict) and "default" in spec
            if not ref.endswith("?") and not has_default:
                out.add(k)
        return out

    def uniques(self, entity: str) -> list[tuple[set, list]]:
        if entity == "User":
            return [({"email"}, [])]
        d = self.entity_decl(entity)
        out = []
        for u in (d.doc.get("unique") or []) if d else []:
            conds = []
            if "where" in u:
                ast = self.parse(u["where"])
                if ast is not None:
                    conds = [fmt(c, {snake(entity): "$row"}) for c in conjuncts(ast)]
            out.append((set(u["fields"]), conds))
        return out


class Checker:
    def __init__(self, project: Project, decl):
        self.p = project
        self.decl = decl
        self.path: list = []
        self.silent = 0
        self.maps: dict = {}  # the maps of the expression being checked: node id -> still unclaimed (D48)
        self.module = project.module_of.get(decl.file)

    # Reporting and lookup.

    def where(self, path) -> str:
        return f"{self.decl.file}:{self.decl.line + self.p.line_of(self.decl.node, list(path))}"

    def err(self, code, msg, path=None):
        if not self.silent:
            self.p.report.error(self.where(self.path if path is None else path), f"{code} {msg}")

    def warn(self, code, msg, path):
        if not self.silent:
            self.p.report.warn(self.where(path), f"{code} {msg}")

    def lookup(self, family, name, path, label):
        d = self.p.get(family, name)
        if d is None:
            self.err("E0101", f"unknown {label} '{name}'", path)
            return None
        owner = self.p.module_of.get(d.file)
        if owner != self.module and owner not in self.p.uses.get(self.module, set()):
            self.err("E0102", f"'{name}' is declared in module {owner}; add it to `uses` of {self.module}", path)
        return d

    def base_env(self, me=True):
        env = {"now": TIME}
        if me:
            env["me"] = USER
        return env

    # Expressions.

    def expr(self, value, env, path, guards=frozenset(), want=None, what="expression") -> tuple[Ty, object]:
        ast = self.p.parse(value)
        if ast is None:
            return ANY, None
        saved, self.path = self.path, list(path)
        outer, self.p._types = self.p._types, {}
        maps, self.maps = self.maps, {}
        t = self.infer(ast, env, guards)
        if want is not None:
            self.assign(want, t, what)
            values = self.p.enum_values(want.solid())
            if values is not None and ast[0] == "lit" and ast[1] == "string" and ast[2] not in values:
                self.err("E0241", f"'{ast[2]}' is not one of {', '.join(values)}")
        if any(self.maps.values()):
            self.err("E0210", "a map is a value of a type with fields: write it where one is expected "
                     "(a field in set, an input, a side of ==)")
        self.p.typed[(id(self.decl), tuple(path))] = (ast, self.p._types)
        self.p._types = outer
        self.maps = maps
        self.path = saved
        return t, ast

    def assign(self, want: Ty, got: Ty, what: str):
        if got.kind == "map" or (got.kind == "list" and any(t.kind == "map" for _, t in got.fields)):
            self.fit(want, got, what)
            return
        if got.opt and not want.opt and got.kind not in ("any", "null"):
            self.err("E0221", f"{what} may be absent ({got.show()}) where {want.show()} is required")
        elif not compatible(want, got):
            self.err("E0210", f"{what} is {got.show()}, expected {want.show()}")

    def fit(self, want: Ty, got: Ty, what: str):
        """A map written in an expression as a value of the type with fields `want` (D48):
        every key a field of it, every field without `?` given, every value of its type."""
        w = want.solid()
        if got.kind == "list":
            if w.kind != "list":
                self.err("E0210", f"{what} is a list, expected {want.show()}")
            for _, item in got.fields:
                self.assign(w.elem or ANY, item, what) if w.kind == "list" else self.claim(item, None)
            return
        if w.kind == "any":
            self.claim(got, None)
            return
        if w.kind != "struct":
            self.err("E0210", f"{what} is a map, expected {want.show()}")
            self.claim(got, None)
            return
        self.claim(got, w)
        fields = self.p.fields_of(w) or {}
        for key, t in got.fields:
            if key not in fields:
                self.err("E0103", f"{w.name} has no field '{key}'")
            else:
                self.assign(fields[key], t, f"'{key}' of {w.name}")
        d = self.p.get("type", w.name)
        specs = d.doc.get("fields") or {} if d else {}
        missing = [k for k, s in specs.items() if not (s if isinstance(s, str) else s["type"]).endswith("?")
                   and k not in dict(got.fields)]
        if missing:
            self.err("E0208", f"{what}: a {w.name} without {', '.join(missing)}")

    def claim(self, got: Ty, as_type: Ty | None):
        """The map `got` has found its place: its node takes the type (or none, after an error)."""
        if got.node in self.maps:
            self.maps[got.node] = False
            if as_type is not None and self.p._types is not None:
                self.p._types[got.node] = as_type

    def infer(self, n, env, guards) -> Ty:
        t = self._infer(n, env, guards)
        if self.p._types is not None:
            self.p._types[id(n)] = t
        return t

    def _infer(self, n, env, guards) -> Ty:
        k = n[0]
        if k == "lit":
            return {"null": NULL, "bool": BOOL, "int": INT, "float": Ty("scalar", "Decimal"),
                    "string": TEXT}.get(n[1], ANY)
        if k == "id":
            if n[1] not in env:
                self.err("E0104", f"unknown name '{n[1]}'")
                return ANY
            t = env[n[1]]
            return t.solid() if n[1] in guards else t
        if k == "sel":
            obj = self.infer(n[1], env, guards)
            if n[1] == ("id", "me") and obj == USER and n[2] != "email":
                return self.me_field(n, guards)
            if obj.opt and obj.kind not in ("any", "null"):
                self.err("E0221", f"reads '{n[2]}' of {path_of(n[1]) or 'a value'}, which may be absent: guard it with has() or != null")
            fields = self.p.fields_of(obj.solid())
            if fields is None:
                return ANY
            if n[2] not in fields:
                owner = path_of(n[1]) if obj.kind == "record" else obj.solid().show()
                self.err("E0103", f"{owner} has no field '{n[2]}'")
                return ANY
            t = fields[n[2]]
            return t.solid() if path_of(n) in guards else t
        if k == "bin":
            return self.binary(n, env, guards)
        if k == "not":
            self.boolean(self.infer(n[1], env, guards), "!")
            return BOOL
        if k == "neg":
            t = self.infer(n[1], env, guards)
            self.need_value(t, n[1])
            if t.kind != "any" and t.solid() != DURATION and not (t.kind == "scalar" and CATEGORY.get(t.name) == "number"):
                self.err("E0210", f"'-' applies to a number or a Duration, not to {t.solid().show()}")
            return t
        if k == "cond":
            pos, neg = facts(n[1])
            self.boolean(self.infer(n[1], env, guards), "the condition of ? :")
            a = self.infer(n[2], env, guards | pos)
            b = self.infer(n[3], env, guards | neg)
            return self.branches(a, b)
        if k == "map":
            entries, bad = [], []
            for key, value in n[1]:
                vt = self.infer(value, env, guards)
                if key[0] == "lit" and key[1] == "string":
                    entries.append((key[2], vt))
                else:
                    bad.append(path_of(key) or "?")
            if bad:  # {aisle: 1} reads the variable aisle: in CEL the key of a map is a value
                self.err("E0210", "the keys of a map are field names in quotes: "
                         + ", ".join(f'"{b}"' for b in bad) + " (in YAML: { aisle: 1 } without quotes)")
                return ANY
            self.maps.setdefault(id(n), True)
            return Ty("map", fields=tuple(entries), node=id(n))
        if k == "list":
            items = [self.infer(a, env, guards) for a in n[1]]
            for item, node in zip(items, n[1]):
                self.need_value(item, node)
            items = [t.solid() for t in items]
            if any(t.kind == "map" for t in items):
                return Ty("list", elem=items[0], fields=tuple(("", t) for t in items))
            known = [t for t in items if t.kind not in ("any", "null")]
            for t in known[1:]:
                if not (compatible(known[0], t) or compatible(t, known[0])):
                    self.err("E0210", f"a list mixes {known[0].show()} and {t.show()}: its elements have one type")
                    break
            elem = next((t for t in known if t.kind == "scalar" and t.name == "Decimal"), known[0] if known else ANY)
            return Ty("list", elem=elem)
        if k == "call":
            return self.call(n, env, guards)
        if k == "mcall":
            return self.method(n, env, guards)
        if k == "index":
            ot = self.infer(n[1], env, guards)
            kt = self.infer(n[2], env, guards)
            self.need_value(ot, n[1])
            if ot.kind == "list":
                if not compatible(INT, kt):
                    self.err("E0210", f"a list is indexed by an Integer, got {kt.show()}")
                return ot.elem or ANY
            return ANY
        return ANY

    def me_field(self, n, guards) -> Ty:
        """me.<field>: a field of the caller's record (D39)."""
        d = self.p.me_entity()
        fields = self.p.fields_of(Ty("entity", d.name)) if d else None
        if not fields or n[2] not in fields or n[2] == d.doc["me"]:
            hint = (f"{d.name} has no field '{n[2]}'" if d else
                    "no entity declares `me: <field>` to give me its fields (docs/syntax.md)")
            self.err("E0103", f"me has no field '{n[2]}': {hint}")
            return ANY
        t = fields[n[2]]
        return t.solid() if path_of(n) in guards else t

    def need_value(self, t: Ty, node):
        if t.opt and t.kind not in ("any", "null"):
            self.err("E0221", f"{path_of(node) or 'a value'} may be absent: guard it with has() or != null")

    def binary(self, n, env, guards) -> Ty:
        op, left, right = n[1], n[2], n[3]
        if op in ("&&", "||"):
            pos, neg = facts(left)
            self.boolean(self.infer(left, env, guards), op)
            self.boolean(self.infer(right, env, guards | (pos if op == "&&" else neg)), op)
            return BOOL
        lt = self.infer(left, env, guards)
        rt = self.infer(right, env, guards)
        if op in ("==", "!=") and "map" in (lt.kind, rt.kind):
            mine, other = (lt, rt) if lt.kind == "map" else (rt, lt)
            if other.kind == "map":
                self.err("E0210", f"two maps compared with {op}: one side must be a value of a type with fields")
                self.claim(lt, None)
                self.claim(rt, None)
            else:
                self.fit(other, mine, f"a side of {op}")
            return BOOL
        if op in ("==", "!="):
            self.comparable(op, lt, rt, left, right)
            for enum_side, other in ((lt, right), (rt, left)):
                values = self.p.enum_values(enum_side.solid())
                if values is not None and other[0] == "lit" and other[1] == "string" and other[2] not in values:
                    self.err("E0241", f"'{other[2]}' is not one of {', '.join(values)}")
            return BOOL
        if op == "in":
            r = rt.solid()
            if r.kind not in ("list", "any"):
                self.err("E0210", f"'in' looks for a value in a list, not in {r.show()}")
            elif r.kind == "list" and r.elem is not None:
                self.comparable("in", lt, r.elem, left, ("list",))
            return BOOL
        self.need_value(lt, left)
        self.need_value(rt, right)
        if op in ("<", "<=", ">", ">="):
            self.comparable(op, lt, rt, left, right)
            return BOOL
        return self.arithmetic(op, lt, rt)

    def arithmetic(self, op, lt: Ty, rt: Ty) -> Ty:
        """`+ - * / %`: numbers with numbers, a text + a text, a list + a list of the
        same elements, instants and durations as in docs/syntax.md. Integer with Decimal is
        Decimal."""
        a, b = lt.solid(), rt.solid()
        if "any" in (a.kind, b.kind):
            return a if b.kind == "any" else b if a.kind == "any" else a
        if a.kind == "list":
            if op != "+" or b.kind != "list" or not (compatible(a, b) or compatible(b, a)):
                self.err("E0210", f"'{op}' between {a.show()} and {b.show()}: a list adds (+) a list of the same elements")
            return lt
        if a == TIME and b == DURATION and op in ("+", "-"):
            return TIME
        if op == "+" and a == DURATION and b == TIME:
            return TIME
        if op == "-" and a == TIME and b == TIME:
            return DURATION
        if a == DURATION and b == DURATION and op in ("+", "-"):
            return a
        ca, cb = (CATEGORY.get(t.name) if t.kind == "scalar" else None for t in (a, b))
        if ca == cb == "number":  # a computed value has no named type: quantity - 1 may be 0
            return Ty("scalar", "Decimal") if "Decimal" in (a.name, b.name) else replace(a, alias=None)
        if ca == cb == "text" and op == "+":
            return Ty("scalar", "Text")
        self.err("E0210", f"'{op}' between {a.show()} and {b.show()}")
        return a

    def boolean(self, t: Ty, where: str):
        if t.kind != "any" and not (t.solid() == BOOL):
            self.err("E0210", f"{where} needs a Boolean, got {t.show()}")

    def branches(self, a: Ty, b: Ty) -> Ty:
        """The type of `c ? a : b`: both branches of one type; a null branch makes it optional."""
        if a.kind == "null" and b.kind not in ("any", "null", "map"):
            return replace(b, opt=True)
        if b.kind == "null" and a.kind not in ("any", "null", "map"):
            return replace(a, opt=True)
        if "any" in (a.kind, b.kind) or "map" in (a.kind, b.kind) or "null" in (a.kind, b.kind):
            return a
        x, y = a.solid(), b.solid()
        if not (compatible(x, y) or compatible(y, x)):
            self.err("E0210", f"the two branches of ? : are {x.show()} and {y.show()}: they have one type")
            return a
        wide = y if y.kind == "scalar" and y.name == "Decimal" else x
        if x.alias != y.alias:  # one of two named types, or a named type and its base: the base
            wide = replace(wide, alias=None)
        return replace(wide, opt=a.opt or b.opt)

    def comparable(self, op, lt: Ty, rt: Ty, left, right):
        """Two values compared with ==, an order or in: of the same type (a Date is not a
        Timestamp, a number is not a text). A text literal written as a date or an instant
        ("2026-12-05", "2026-12-05T09:00:00Z") stands for one."""
        a, b = lt.solid(), rt.solid()
        if "any" in (a.kind, b.kind) or "null" in (a.kind, b.kind) or "map" in (a.kind, b.kind):
            return
        if a.kind != "scalar" or b.kind != "scalar":
            text = lambda t: t.kind == "scalar" and CATEGORY.get(t.name) == "text"  # noqa: E731
            if (a.kind == "enum" and text(b)) or (b.kind == "enum" and text(a)) or \
                    (a.kind == b.kind and a.kind not in ("record",) and compatible(a, b) and compatible(b, a)) or \
                    a.kind == b.kind == "record":
                return
            self.err("E0210", f"'{op}' compares {a.show()} with {b.show()}")
            return
        if compatible(a, b):
            return
        for side, other in ((a, right), (b, left)):
            if other[0] == "lit" and other[1] == "string" and \
                    (side.name == "Date" and DATE.match(other[2]) or
                     side.name == "Timestamp" and TIMESTAMP.match(other[2])):
                return
        self.err("E0210", f"'{op}' compares {a.show()} with {b.show()}")

    def call(self, n, env, guards) -> Ty:
        name, args = n[1], n[2]
        if name == "has":
            if len(args) != 1 or args[0][0] != "sel":
                self.err("E0106", "has() takes one field, as in has(item.location)")
            else:
                self.infer(args[0], env, guards)
            return BOOL
        if name == "date":
            if len(args) != 1:
                self.err("E0106", "date() takes one argument, as in date(now) or date(\"2026-12-05\")")
                return DAY
            a = args[0]
            if a[0] == "lit" and a[1] == "string":
                if not DATE.match(a[2]) or not real_date(a[2]):
                    self.err("E0210", f"date(\"{a[2]}\"): a date is written YYYY-MM-DD")
                return DAY
            t = self.infer(a, env, guards)
            if t.kind != "any" and t.solid() != TIME:
                self.err("E0210", f"date() takes an instant (a Timestamp) or a date written YYYY-MM-DD, "
                         f"not {t.show()}")
            self.need_value(t, a)
            return DAY
        types = [self.infer(a, env, guards) for a in args]
        stdlib = {"same_elements": (2, BOOL), "all_distinct": (1, BOOL), "size": (1, INT),
                  "days": (1, DURATION), "hours": (1, DURATION), "minutes": (1, DURATION),
                  "consecutive": (1, None)}
        if name in stdlib:
            arity, result = stdlib[name]
            if len(args) != arity:
                self.err("E0106", f"{name}() takes {arity} argument(s), got {len(args)}")
            if name == "consecutive":
                elem = types[0].elem if types and types[0].kind == "list" else ANY
                return Ty("list", elem=Ty("record", fields=(("a", elem), ("b", elem))))
            return result
        if name[:1].islower():
            if self.p.get("rule", name) is None:
                self.err("E0105", f"unknown function '{name}'")
                return ANY
            d = self.lookup("rule", name, self.path, "rule")
            params = d.doc.get("params") or {}
            self.arguments(name, params, types)
            return BOOL
        d = self.lookup("logic", name, self.path, "logic")
        if d is None:
            return ANY
        self.arguments(name, d.doc["input"], types)
        return self.p.resolve(d.doc["output"])

    def arguments(self, name, params: dict, types):
        if len(types) != len(params):
            self.err("E0106", f"{name}() takes {len(params)} argument(s), got {len(types)}")
            return
        for (pname, spec), got in zip(params.items(), types):
            self.assign(self.p.field_type(spec), got, f"argument '{pname}' of {name}()")

    def method(self, n, env, guards) -> Ty:
        obj, name, args = n[1], n[2], n[3]
        if obj[0] == "id" and obj[1] not in env and obj[1][:1].isupper():
            d = self.lookup("integration", obj[1], self.path, "integration")
            if d is None:
                return ANY
            action = d.doc["actions"].get(name)
            if action is None:
                self.err("E0101", f"integration {obj[1]} has no action '{name}'")
                return ANY
            self.arguments(f"{obj[1]}.{name}", action.get("input") or {},
                           [self.infer(a, env, guards) for a in args])
            return self.p.resolve(action["output"])
        ot = self.infer(obj, env, guards)
        self.need_value(ot, obj)
        if name in ("all", "exists", "exists_one", "map", "filter"):
            if len(args) != 2 or args[0][0] != "id":
                self.err("E0106", f".{name}() takes a variable and an expression, as in .{name}(x, ...)")
                return ANY
            elem = ot.elem if ot.kind == "list" and ot.elem else ANY
            body = self.infer(args[1], {**env, args[0][1]: elem}, guards)
            if name == "map":
                return Ty("list", elem=body)
            self.boolean(body, f"the expression of .{name}()")
            return ot if name == "filter" else BOOL
        types = [self.infer(a, env, guards) for a in args]
        if name == "size":
            if args:
                self.err("E0106", ".size() takes no arguments")
            return INT
        if name in TEXT_METHODS:
            if ot.kind != "any" and not (ot.kind == "scalar" and CATEGORY.get(ot.name) == "text"):
                self.err("E0210", f".{name}() applies to a text, not to {ot.solid().show()}")
            if len(args) != 1:
                self.err("E0106", f".{name}() takes one text, as in .{name}(\"@example.com\")")
            elif types[0].kind != "any" and not (types[0].kind == "scalar" and CATEGORY.get(types[0].name) == "text"):
                self.err("E0210", f".{name}() takes a text, not {types[0].show()}")
            else:
                self.need_value(types[0], args[0])
            return BOOL
        self.err("E0105", f"unknown method '{name}': the methods are size(), startsWith, endsWith, "
                 "contains, all, exists, exists_one, map and filter")
        return ANY

    # Reads of entities.

    def each(self, sel: dict, env, path, guards) -> tuple[Ty, dict]:
        """`update: { all: ... }`, `apply: ... to: { all: ... }`: every record of a read.
        -> (the record's type, the scope of `set`, where the row's name is the record)."""
        kind = next((k for k in ("one", "all", "count", "exists") if k in sel), None)
        if kind != "all":
            self.err("E0210", "a step on several records reads them with all", path)
            return ANY, env
        t = self.selection(sel, "all", env, path, guards)
        if t.kind != "list" or t.elem is None:
            return ANY, env
        return t.elem, {**env, sel.get("as") or snake(sel["all"]): t.elem}

    def selection(self, sel: dict, kind: str, env, path, guards) -> Ty:
        entity = sel[kind]
        d = self.lookup("type", entity, path + [kind], "entity") if entity != "User" else None
        if entity != "User" and (d is None or d.kind != "entity"):
            if d is not None:
                self.err("E0101", f"'{entity}' is not an entity", path + [kind])
            return ANY
        row = sel.get("as") or snake(entity)
        inner = {**env, row: Ty("entity", entity)}
        ast = None
        if "where" in sel:
            _, ast = self.expr(sel["where"], inner, path + ["where"], guards, want=BOOL)
        for i, key in enumerate(sel.get("order_by") or []):
            source = key["desc"] if isinstance(key, dict) else key
            self.expr(source, inner, path + ["order_by", i], guards)
        if kind == "one":
            self.covered(entity, row, ast, path)
        return {
            "one": Ty("entity", entity, opt=True),
            "all": Ty("list", elem=Ty("entity", entity)),
            "count": INT, "exists": BOOL, "none": BOOL,
        }[kind]

    def covered(self, entity, row, ast, path):
        eq_fields, conds = set(), set()
        for c in conjuncts(ast) if ast is not None else []:
            if c[0] == "bin" and c[1] == "==":
                for side, other in ((c[2], c[3]), (c[3], c[2])):
                    if side[0] == "sel" and side[1] == ("id", row) and not touches(other, row):
                        eq_fields.add(side[2])
            conds.add(fmt(c, {row: "$row"}))
        for fields, where in self.p.uniques(entity):
            if fields <= eq_fields and set(where) <= conds:
                return
        self.err("E0215", f"`one: {entity}` may match several records: no unique constraint covers this where", path + ["one"])

    # Steps.

    def steps(self, steps, env, path, guards, ctx):
        env = dict(env)
        for i, step in enumerate(steps):
            p = path + [i]
            kind = next(iter(step))
            if ctx["read_only"] and kind in WRITES:
                self.err("E0261", f"a query cannot {kind}", p)
            if kind == "let":
                if "value" in step:
                    t, _ = self.expr(step["value"], env, p + ["value"], guards)
                else:
                    read = next(k for k in ("one", "all", "count", "exists") if k in step)
                    t = self.selection(step, read, env, p, guards)
                self.bind(env, step["let"], t, p + ["let"])
            elif kind == "require":
                _, ast = self.expr(step["require"], env, p + ["require"], guards, want=BOOL)
                ctx["errors"].add(step["else"])
                if ast is not None:
                    guards = guards | facts(ast)[0]
            elif kind == "if":
                _, ast = self.expr(step["if"], env, p + ["if"], guards, want=BOOL)
                pos, neg = facts(ast) if ast is not None else (frozenset(), frozenset())
                self.steps(step["then"], env, p + ["then"], guards | pos, ctx)
                if "else" in step:
                    self.steps(step["else"], env, p + ["else"], guards | neg, ctx)
            elif kind == "create":
                entity = step["create"]
                if entity == "User":
                    self.err("E0216", "an operation cannot create a User: the users come from the "
                             "project's login (create them in given, or from the project's code)", p + ["create"])
                d = self.lookup("type", entity, p + ["create"], "entity") if entity != "User" else None
                if d is not None and d.kind == "entity":
                    self.assignments(entity, step["set"], env, p + ["set"], guards, creating=True)
                if "as" in step:
                    self.bind(env, step["as"], Ty("entity", entity), p + ["as"])
            elif kind == "update":
                if isinstance(step["update"], dict):
                    t, row_env = self.each(step["update"], env, p + ["update"], guards)
                else:
                    t, _ = self.expr(step["update"], env, p + ["update"], guards)
                    self.need_value(t, ("id", str(step["update"])))
                    row_env = env
                if t.kind == "entity":
                    self.assignments(t.name, step.get("set") or {}, row_env, p + ["set"], guards)
                    self.clears(t.name, step.get("clear") or [], p + ["clear"])
                elif t.kind != "any":
                    self.err("E0210", f"update needs a record, got {t.show()}", p + ["update"])
            elif kind == "apply":
                if isinstance(step["to"], dict):
                    t, _ = self.each(step["to"], env, p + ["to"], guards)
                else:
                    t, _ = self.expr(step["to"], env, p + ["to"], guards)
                if t.kind == "entity":
                    d = self.p.entity_decl(t.name)
                    transitions = ((d.doc.get("states") or {}).get("transitions") or {}) if d else {}
                    if step["apply"] not in transitions:
                        self.err("E0241", f"{t.name} has no transition '{step['apply']}'", p + ["apply"])
                ctx["errors"].add("invalid_transition")
            elif kind == "delete":
                value = step["delete"]
                if isinstance(value, dict):
                    read = next(k for k in ("one", "all", "count", "exists") if k in value)
                    self.selection(value, read, env, p + ["delete"], guards)
                    self.p.deletable.setdefault(value[read], (self.decl, p))
                else:
                    t, _ = self.expr(value, env, p + ["delete"], guards)
                    if t.kind == "entity":
                        self.p.deletable.setdefault(t.name, (self.decl, p))
            elif kind == "emit":
                d = self.lookup("type", step["emit"], p + ["emit"], "event")
                if d is not None and d.kind != "event":
                    self.err("E0101", f"'{step['emit']}' is not an event", p + ["emit"])
                elif d is not None:
                    got = self.record_values(d.doc["fields"], step.get("with") or {}, env, p + ["with"], guards)
                    for name, t in got.items():
                        spec = d.doc["fields"][name]
                        if narrows(self.p, self.p.field_type(spec), t, isinstance(spec, dict) and any(
                                k in spec for k in ("length", "min", "max", "trim", "case"))):
                            self.p.narrowed.add((id(self.decl), tuple(p + ["with", name])))
            elif kind == "return":
                value = step["return"]
                read = next((k for k in ("one", "all", "count", "exists") if k in value), None) \
                    if isinstance(value, dict) else None
                if read:
                    t = self.selection(value, read, env, p + ["return"], guards)
                elif ctx["output"] is not None:
                    got, _ = self.expr(value, env, p + ["return"], guards, want=ctx["output"], what="the returned value")
                    if narrows(self.p, ctx["output"], got):
                        self.p.narrowed.add((id(self.decl), tuple(p + ["return"])))
                else:
                    self.expr(value, env, p + ["return"], guards)
                if read and ctx["output"] is not None:
                    saved, self.path = self.path, p + ["return"]
                    self.assign(ctx["output"], t, "the returned value")
                    self.path = saved

    def bind(self, env, name, t, path):
        if name in env:
            self.err("E0107", f"'{name}' is already defined", path)
        env[name] = t

    def assignments(self, entity, values: dict, env, path, guards, creating=False):
        fields = self.p.fields_of(Ty("entity", entity)) or {}
        for name, value in values.items():
            if name == "state":
                self.err("E0242", "state changes only through a transition", path + [name])
                continue
            if name not in fields:
                self.err("E0103", f"{entity} has no field '{name}'", path + [name])
                continue
            self.p.assigned.add((entity, name))
            self.expr(self.enum_word(fields[name], value, env, path + [name]), env, path + [name], guards,
                      want=fields[name], what=f"'{name}'")
        if creating:
            missing = self.p.required_fields(entity) - set(values)
            if missing:
                self.err("E0208", f"creating {entity} without {', '.join(sorted(missing))}", path)

    def enum_word(self, want: Ty, value, env, path):
        """A value of an enum written bare where the field is that enum (`change: confirmed`)
        is that value, as if quoted: unless the word is also a name in scope (E0109)."""
        if not (isinstance(value, str) and WORD.match(value) and want.kind == "enum"):
            return value
        if value not in (self.p.enum_values(want.solid()) or []):
            return value
        if value in env:
            self.err("E0109", f"'{value}' is both a name and a value of {want.solid().show()}: "
                     f"write '\"{value}\"' for the value", path)
            return value
        return '"' + value + '"'

    def clears(self, entity, names, path):
        d = self.p.entity_decl(entity)
        for i, name in enumerate(names):
            spec = d.doc["fields"].get(name) if d else None
            if spec is None:
                self.err("E0103", f"{entity} has no field '{name}'", path + [i])
            elif not (spec if isinstance(spec, str) else spec["type"]).endswith("?"):
                self.err("E0209", f"'{name}' is not optional and cannot be cleared", path + [i])

    def record_values(self, fields: dict, values: dict, env, path, guards) -> dict:
        got = {}
        for name, value in values.items():
            if name not in fields:
                self.err("E0103", f"no field '{name}'", path + [name])
                continue
            want = self.p.field_type(fields[name])
            got[name], _ = self.expr(self.enum_word(want, value, env, path + [name]), env, path + [name], guards,
                                     want=want, what=f"'{name}'")
        missing = {k for k, v in fields.items()
                   if not (v if isinstance(v, str) else v["type"]).endswith("?")} - set(values)
        if missing:
            self.err("E0208", f"missing {', '.join(sorted(missing))}", path)
        return got

    # Test data.

    def data(self, want: Ty, value, names: dict, path):
        if want.kind == "any":
            return
        if want.kind == "entity":
            if not isinstance(value, str) or value not in names:
                self.err("E0104", f"'{value}' is not a record created in given", path)
            elif names[value] != want.solid():
                self.err("E0210", f"'{value}' is {names[value].show()}, expected {want.solid().show()}", path)
        elif want.kind == "list":
            if not isinstance(value, list):
                self.err("E0210", f"expected a list, got {value!r}", path)
            else:
                for i, item in enumerate(value):
                    self.data(want.elem or ANY, item, names, path + [i])
        elif want.kind == "struct":
            fields = self.p.fields_of(want.solid()) or {}
            if not isinstance(value, dict):
                self.err("E0210", f"expected {want.name} as a mapping", path)
                return
            for k, v in value.items():
                if k not in fields:
                    self.err("E0103", f"{want.name} has no field '{k}'", path + [k])
                else:
                    self.data(fields[k], v, names, path + [k])
            missing = {k for k, t in fields.items() if not t.opt} - set(value)
            if missing:
                self.err("E0208", f"{want.name} without {', '.join(sorted(missing))}", path)
        elif want.kind == "enum":
            values = self.p.enum_values(want.solid()) or []
            if value not in values:
                self.err("E0241", f"'{value}' is not one of {', '.join(values)}", path)
        elif want.kind == "scalar":
            ok = {
                "text": isinstance(value, str),
                "number": isinstance(value, (int, float)) and not isinstance(value, bool),
                "Boolean": isinstance(value, bool),
                "Timestamp": isinstance(value, str) and bool(TIMESTAMP.match(value)),
                "Duration": isinstance(value, str) and bool(DURATION_TEXT.match(value)),
            }.get(CATEGORY.get(want.name, want.name), True)
            if not ok:
                self.err("E0210", f"{value!r} is not a valid {want.name}", path)

    def given(self, items, names: dict, path):
        for i, item in enumerate(items):
            p = path + [i]
            if "fixture" in item:
                d = self.lookup("fixture", item["fixture"], p + ["fixture"], "fixture")
                if d is not None:
                    self.silent += 1
                    self.given(d.doc["given"], names, [])
                    self.silent -= 1
                continue
            entity = item["create"]
            d = self.lookup("type", entity, p + ["create"], "entity") if entity != "User" else None
            if entity != "User" and (d is None or d.kind != "entity"):
                continue
            fields = self.p.fields_of(Ty("entity", entity)) or {}
            for k, v in item["set"].items():
                if k not in fields:
                    self.err("E0103", f"{entity} has no field '{k}'", p + ["set", k])
                else:
                    self.data(fields[k], v, names, p + ["set", k])
            missing = self.p.required_fields(entity) - set(item["set"])
            if missing:
                self.err("E0208", f"creating {entity} without {', '.join(sorted(missing))}", p + ["set"])
            if item["as"] in names:
                self.err("E0107", f"'{item['as']}' is already defined", p + ["as"])
            names[item["as"]] = Ty("entity", entity)


def compatible(want: Ty, got: Ty) -> bool:
    if "any" in (want.kind, got.kind):
        return True
    if got.kind == "null":
        return want.opt
    if want.kind == "list":
        return got.kind == "list" and compatible(want.elem or ANY, got.elem or ANY)
    if want.kind in ("entity", "struct"):
        return got.kind == want.kind and got.name == want.name
    if want.kind == "enum":
        return got.kind == "enum" and got.name == want.name or got.solid() == TEXT
    if want.kind == "scalar":
        if got.kind == "enum":  # a value of an enumeration is a text (D50)
            return CATEGORY.get(want.name) == "text"
        if got.kind != "scalar":
            return False
        return CATEGORY.get(want.name, want.name) == CATEGORY.get(got.name, got.name)
    return True


def narrows(p: "Project", want: Ty, got: Ty, constrained: bool = False) -> bool:
    """A value of type `got` written where `want` goes may not fit it, so the value is
    checked (D50): a Text into a named type with constraints, an enumeration or an Email,
    a Decimal into an Integer, element by element in a list. `constrained`: the place
    adds constraints of its own (a field written with `min`)."""
    w, g = want.solid(), got.solid()
    if "any" in (w.kind, g.kind) or g.kind in ("null", "map"):
        return False
    if constrained:
        return True
    if w.kind == "list":
        return g.kind == "list" and w.elem is not None and g.elem is not None and narrows(p, w.elem, g.elem)
    if w.kind == "enum":
        return g.kind != "enum"
    if w.kind == "scalar" and g.kind == "scalar":
        if w.alias and w.alias != g.alias:
            d = p.get("type", w.alias)
            if d is not None and any(k in d.doc for k in ("length", "min", "max", "trim", "case")):
                return True
        return (w.name == "Integer" and g.name == "Decimal") or (w.name == "Email" and g.name != "Email")
    return False


# Per declaration.

def check_decl(p: Project, d):
    c = Checker(p, d)
    doc, kind = d.doc, d.kind

    def check_fields(fields: dict, path):
        for name, spec in fields.items():
            ref = spec if isinstance(spec, str) else spec["type"]
            t = p.resolve(ref, c, path + [name])
            if isinstance(spec, dict):
                if "on_delete" in spec and t.kind != "entity":
                    c.err("E0210", "on_delete applies only to a reference to an entity", path + [name, "on_delete"])
                if "case" in spec and CATEGORY.get(t.name) != "text":
                    c.err("E0210", "case applies only to text", path + [name, "case"])

    if kind == "type":
        if "base" in doc:
            p.resolve(doc["base"], c, ["base"])
        if "fields" in doc:
            check_fields(doc["fields"], ["fields"])
    elif kind in ("entity", "event"):
        check_fields(doc["fields"], ["fields"])
    if kind == "entity":
        row = {snake(d.name): Ty("entity", d.name), **c.base_env()}
        states = doc.get("states")
        if states:
            values = states["values"]
            if states["initial"] not in values:
                c.err("E0241", f"unknown state '{states['initial']}'", ["states", "initial"])
            for t, spec in (states.get("transitions") or {}).items():
                tp = ["states", "transitions", t]
                froms = spec["from"] if isinstance(spec["from"], list) else [spec["from"]]
                for s in froms + [spec["to"]]:
                    if s not in values:
                        c.err("E0241", f"unknown state '{s}'", tp)
                c.assignments(d.name, spec.get("set") or {}, row, tp + ["set"], frozenset())
                c.clears(d.name, spec.get("clear") or [], tp + ["clear"])
        fields = p.fields_of(Ty("entity", d.name)) or {}
        for i, u in enumerate(doc.get("unique") or []):
            for name in u["fields"]:
                if name not in fields:
                    c.err("E0103", f"{d.name} has no field '{name}'", ["unique", i, "fields"])
                    continue
                spec = doc["fields"].get(name)
                if CATEGORY.get(fields[name].name) == "text" and fields[name].name != "Email":
                    ref = spec if isinstance(spec, str) else spec["type"]
                    alias = p.get("type", ref.rstrip("?"))
                    has_case = (isinstance(spec, dict) and "case" in spec) or (
                        alias is not None and "case" in alias.doc)
                    if not has_case:
                        c.err("E0231", f"text field '{name}' in a unique constraint needs `case`", ["unique", i, "fields"])
            if "where" in u:
                c.expr(u["where"], row, ["unique", i, "where"], want=BOOL)
        if "me" in doc:
            via = doc["me"]
            first = p.me_entity()
            if first is not d:
                c.err("E0217", f"me: {first.name} is already the caller's record; one entity declares me", ["me"])
            elif fields.get(via) != USER:
                c.err("E0217", f"me: '{via}' must be a field of type User (not optional)", ["me"])
            elif not any(u["fields"] == [via] and "where" not in u for u in doc.get("unique") or []):
                c.err("E0217", f"me: '{via}' needs `unique: [{{ fields: [{via}] }}]`: a user has one {d.name}", ["me"])
        for name, value in (doc.get("invariants") or {}).items():
            c.expr(value, row, ["invariants", name], want=BOOL)
    elif kind == "crud":
        ent = c.lookup("type", d.name, ["crud"], "entity")
        if ent is not None:
            env = {**c.base_env(), "record": Ty("entity", d.name)}
            if doc["allow"] not in ("anyone", "authenticated"):
                c.expr(doc["allow"], env, ["allow"], want=BOOL)
            if "delete" in doc["actions"]:
                p.deletable.setdefault(d.name, (d, ["actions"]))
    elif kind == "rule":
        params = doc.get("params") or {}
        check_fields(params, ["params"])
        env = {**c.base_env(), **{k: p.field_type(v) for k, v in params.items()}}
        c.expr(doc["expr"], env, ["expr"], want=BOOL)
    elif kind in ("operation", "query"):
        inputs = doc.get("input") or {}
        check_fields(inputs, ["input"])
        output = p.resolve(doc["output"], c, ["output"]) if "output" in doc else None
        env = {**c.base_env(), "input": p.record(inputs)}
        if doc["allow"] not in ("anyone", "authenticated"):
            c.expr(doc["allow"], env, ["allow"], want=BOOL)
        entity = page_entity(doc) if kind == "query" else None
        if entity is not None and output is not None:
            output = output.fields[0][1]  # the read returns the list the page is cut from
        ctx = {"read_only": kind == "query", "errors": set(), "output": output}
        c.steps(doc["steps"], env, ["steps"], frozenset(), ctx)
        if entity is not None:
            check_page_steps(c, entity, doc["steps"])
    elif kind == "reaction":
        ev = c.lookup("type", doc["on_event"], ["on_event"], "event")
        if ev is not None and ev.kind == "event":
            env = {**c.base_env(me=False), "event": p.record(ev.doc["fields"])}
            c.steps(doc["steps"], env, ["steps"], frozenset(),
                    {"read_only": False, "errors": set(), "output": None})
    elif kind == "schedule":
        # what cron says exactly: n minutes dividing the hour, n hours dividing the day, a
        # day, a week; a time of day only for days and weeks
        at, every = doc.get("at"), str(doc["every"]).split()
        n, unit = (int(every[0]) if len(every) == 2 else 1), every[-1].rstrip("s")
        if (unit == "minute" and (n == 0 or 60 % n)) or (unit == "hour" and (n == 0 or 24 % n)) \
                or (unit in ("day", "week") and n != 1):
            c.err("E0271", f"every {doc['every']}: a schedule runs every n minutes (n divides 60), every n hours "
                           f"(n divides 24), every day or every week", ["every"])
        elif at is not None and unit not in ("day", "week"):
            c.err("E0271", f"'at' on a schedule every {doc['every']}: a time of day is for days and weeks", ["at"])
        elif at is not None and int(at[:2]) > 23:
            c.err("E0271", f"'at' {at} is not a time of day", ["at"])
        c.steps(doc["steps"], c.base_env(me=False), ["steps"], frozenset(),
                {"read_only": False, "errors": set(), "output": None})
    elif kind == "logic":
        check_fields(doc["input"], ["input"])
        output = p.resolve(doc["output"], c, ["output"])
        env = {"input": p.record(doc["input"])}
        for name, value in (doc.get("requires") or {}).items():
            c.expr(value, env, ["requires", name], want=BOOL)
        for name, value in doc["guarantees"].items():
            c.expr(value, {**env, "output": output}, ["guarantees", name], want=BOOL)
    elif kind == "integration":
        for name, action in doc["actions"].items():
            check_fields(action.get("input") or {}, ["actions", name, "input"])
            p.resolve(action["output"], c, ["actions", name, "output"])
    elif kind == "fixture":
        c.given(doc["given"], {}, ["given"])
    elif kind == "example":
        check_example(p, c, doc)


def points_to_records(p: "Project", ty: Ty, seen: tuple = ()) -> bool:
    """A value of this type holds references to records (that may not exist)."""
    if ty.kind == "entity":
        return True
    if ty.kind == "list":
        return ty.elem is not None and points_to_records(p, ty.elem, seen)
    if ty.kind == "struct" and ty.name not in seen:
        d = p.get("type", ty.name)
        return bool(d) and any(points_to_records(p, p.field_type(v), seen + (ty.name,))
                               for v in d.doc.get("fields", {}).values())
    return False


def restricts(p: "Project", entity: str, seen: tuple = ()) -> bool:
    """Deleting a record of the entity can fail with restricted: a field points to it
    with on_delete restrict (the default), directly or through a cascade."""
    for d in p.decls:
        if d.kind != "entity" or d.name in seen:
            continue
        for spec in d.doc["fields"].values():
            ty = p.field_type(spec)
            if ty.kind == "entity" and ty.name == entity:
                rule = spec.get("on_delete", "restrict") if isinstance(spec, dict) else "restrict"
                if rule == "restrict" or (rule == "cascade" and restricts(p, d.name, seen + (entity,))):
                    return True
    return False


CRUD = {"create": "Create", "read": "Get", "update": "Update", "delete": "Delete"}


class CrudTarget:
    """One of the four operations a crud declares, as examples see it."""

    def __init__(self, p: "Project", crud, action: str):
        entity = crud.name
        e = p.entity_decl(entity)
        fields = dict(e.doc["fields"]) if e else {}
        allow = crud.doc.get("allow", "authenticated")
        self.name = CRUD[action] + entity
        self.kind = "query" if action == "read" else "operation"
        errors = {"invalid_input"} | ({"forbidden"} if allow != "anyone" else set())
        unique = bool(e and e.doc.get("unique"))
        if action == "create":
            inputs = fields
            if any(points_to_records(p, p.field_type(v)) for v in fields.values()):
                errors.add("not_found")
            errors |= {"conflict"} if unique else set()
        else:
            inputs = {"record": entity}
            errors.add("not_found")
            if action == "update":
                for f, v in fields.items():
                    t = v if isinstance(v, str) else v["type"]
                    inputs[f] = t if t.endswith("?") else t + "?"
                errors |= {"conflict"} if unique else set()
            if action == "delete" and restricts(p, entity):
                errors.add("restricted")
        self.doc = {"input": inputs, "allow": allow, **({"output": entity} if action != "delete" else {})}
        self.errors = errors


def possible_errors(target, p: "Project | None" = None) -> set:
    """Error codes an operation, query or logic can end with.

    invalid_input, not_found, conflict and restricted come from the data model: they
    need the project, and the typed expressions of the target (checked before it)."""
    if isinstance(target, CrudTarget):
        return set(target.errors)
    doc = target.doc
    errors = set()
    if target.kind in ("operation", "query") and doc.get("allow") != "anyone":
        errors.add("forbidden")
    if doc.get("input"):
        errors.add("invalid_input")
    written, deleted = set(), set()

    def entity_at(path):
        entry = p.typed.get((id(target), tuple(path))) if p else None
        t = entry[1].get(id(entry[0])) if entry and entry[0] is not None else None
        return t.name if t is not None and t.kind == "entity" else None

    def walk(steps, path):
        for i, s in enumerate(steps or []):
            sp = path + [i]
            if "require" in s:
                errors.add(s["else"])
            if "apply" in s:
                errors.add("invalid_transition")
                written.add(s["to"].get("all") if isinstance(s["to"], dict) else entity_at(sp + ["to"]))
            if "create" in s:
                written.add(s["create"])
            if "update" in s:
                written.add(s["update"].get("all") if isinstance(s["update"], dict) else entity_at(sp + ["update"]))
            if "delete" in s:
                value = s["delete"]
                if isinstance(value, dict):
                    deleted.add(next(value[k] for k in ("one", "all", "count", "exists") if k in value))
                else:
                    deleted.add(entity_at(sp + ["delete"]))
            walk(s.get("then"), sp + ["then"])
            walk(s.get("else") if isinstance(s.get("else"), list) else None, sp + ["else"])

    walk(doc.get("steps"), ["steps"])
    if p is not None:
        if target.kind in ("operation", "query"):
            for spec in (doc.get("input") or {}).values():
                if points_to_records(p, p.field_type(spec)):
                    errors.add("not_found")
        if any(p.uniques(e) for e in written if e):
            errors.add("conflict")
        if any(restricts(p, e) for e in deleted if e):
            errors.add("restricted")
        if any(key[0] == id(target) for key in p.narrowed):
            errors.add("invalid_output")
    return errors


def check_example(p: Project, c: Checker, doc):
    names: dict = {}
    c.given(doc.get("given") or [], names, ["given"])
    if "actor" in doc and names.get(doc["actor"]) != USER:
        c.err("E0104", f"`I am {doc['actor']}`: {doc['actor']} is not a User the Given steps create", ["actor"])
    env = {**names, "now": TIME}
    if "actor" in doc:
        env["me"] = USER
    when = doc["when"]
    target = None
    if "schedule" in when:
        target = c.lookup("schedule", when["schedule"], ["when", "schedule"], "schedule")
    else:
        name = when["call"]
        family = "callable" if p.get("callable", name) else "logic"
        target = p.crud_target(name) if not p.get(family, name) else None
        target = target or c.lookup(family, name, ["when", "call"], "operation, query or logic")
        if target is not None:
            inputs = target.doc.get("input") or {}
            given = when.get("with") or {}
            for k, v in given.items():
                if k not in inputs:
                    c.err("E0103", f"{name} has no input '{k}'", ["when", "with", k])
                else:
                    c.data(p.field_type(inputs[k]), v, names, ["when", "with", k])
            missing = {k for k, spec in inputs.items()
                       if not (spec if isinstance(spec, str) else spec["type"]).endswith("?")
                       and not (isinstance(spec, dict) and "default" in spec)} - set(given)
            if missing:
                c.err("E0208", f"calling {name} without {', '.join(sorted(missing))}", ["when"])
            if "output" in target.doc:
                env["output"] = p.resolve(target.doc["output"])
            if target.kind in ("operation", "query") and target.doc.get("allow") != "anyone" and "actor" not in doc:
                c.err("E0104", f"{name} needs a caller: `Given I am <user>`", ["when"])
    then = doc["then"]
    if isinstance(then, dict):
        if target is not None and then["error"] not in possible_errors(target, p):
            c.err("E0251", f"{target.name} never fails with '{then['error']}'", ["then", "error"])
        return
    for i, check in enumerate(then):
        if "expect" in check:
            c.expr(check["expect"], env, ["then", i, "expect"], want=BOOL)
        else:
            kind = next(k for k in ("count", "exists", "none") if k in check)
            sel = {**check, kind: check[kind]}
            c.selection(sel, kind, env, ["then", i], frozenset())


def page_type(elem: Ty) -> Ty:
    """page<E>: the records of one page, and the last of them when more follow."""
    return Ty("record", name="page", fields=(("items", Ty("list", elem=elem)), ("next", replace(elem, opt=True))))


def page_entity(doc) -> str | None:
    m = PAGE.match(str(doc.get("output") or ""))
    return m.group(1) if m else None


def desugar_pages(p: Project, decls) -> None:
    """A page<E> query takes two more inputs (docs/syntax.md): `after`, the last record of
    the page before, and `limit`, how many records at most (default and maximum: `page`)."""
    for d in decls:
        if d.kind != "query":
            continue
        entity = page_entity(d.doc)
        if entity is None:
            if "page" in d.doc:
                Checker(p, d).err("E0262", "`page` is the size of a page<E> query: the output is not a page", ["page"])
            continue
        size = d.doc.get("page", DEFAULT_PAGE)
        inputs = dict(d.doc.get("input") or {})
        for name in ("after", "limit"):
            if name in inputs:
                Checker(p, d).err("E0107", f"'{name}' is an input of every page<{entity}> query: choose another name",
                                  ["input", name])
        inputs["after"] = f"{entity}?"
        inputs["limit"] = {"type": "Integer", "min": 1, "max": size, "default": size}
        d.doc["input"] = inputs


def check_page_steps(c: "Checker", entity: str, steps) -> None:
    """E0263: a page query ends by returning an `all` read of its entity, ordered, and
    returns nothing else: the page is cut from that read."""
    def returns(ss, path):
        for i, s in enumerate(ss or []):
            if "return" in s:
                yield path + [i]
            yield from returns(s.get("then"), path + [i, "then"])
            yield from returns(s.get("else") if isinstance(s.get("else"), list) else None, path + [i, "else"])

    last = steps[-1] if steps else {}
    value = last.get("return") if isinstance(last, dict) else None
    good = isinstance(value, dict) and value.get("all") == entity and value.get("order_by")
    if not good:
        c.err("E0263", f"a page<{entity}> query ends with return: {{all: {entity}, where: ..., order_by: [...]}}: "
                       "the page is cut from that read, in its order", ["steps", len(steps) - 1] if steps else ["steps"])
    for path in returns(steps, ["steps"]):
        if path != ["steps", len(steps) - 1]:
            c.err("E0263", f"a page<{entity}> query returns only at its end", path)


def check(decls, report, line_of):
    p = Project(decls, report, line_of)
    desugar_pages(p, decls)
    # Examples last: they look at the typed steps of what they call.
    for d in sorted(decls, key=lambda d: d.kind == "example"):
        if d.kind != "module":
            check_decl(p, d)

    # Project-wide rules.
    for d in decls:
        if d.kind != "entity":
            continue
        c = Checker(p, d)
        for name, spec in d.doc["fields"].items():
            ref = spec if isinstance(spec, str) else spec["type"]
            t = p.resolve(ref)
            target = t.name if t.kind == "entity" else None
            if target in p.deletable and not (isinstance(spec, dict) and "on_delete" in spec):
                c.err("E0207", f"'{name}' points to {target}, which can be deleted: add on_delete (cascade, restrict or clear)", ["fields", name])
            if ref.endswith("?") and (d.name, name) not in p.assigned:
                c.warn("W0108", f"optional field '{name}' is never assigned", ["fields", name])
    untested(p, decls)
    return p


def declared_errors(steps, path):
    """The errors an operation declares with `require ... else`, with where they are."""
    for i, step in enumerate(steps or []):
        if "require" in step:
            yield step["else"], path + [i, "else"]
        if "if" in step:
            yield from declared_errors(step.get("then"), path + [i, "then"])
            yield from declared_errors(step.get("else"), path + [i, "else"])


def untested(p: Project, decls):
    """W0110, W0111: operations, queries and declared errors that no example tries."""
    called, failed = set(), set()
    for d in decls:
        if d.kind != "example" or "call" not in (d.doc.get("when") or {}):
            continue
        name = d.doc["when"]["call"]
        called.add(name)
        if isinstance(d.doc.get("then"), dict):
            failed.add((name, d.doc["then"].get("error")))
    for d in decls:
        if d.kind not in ("operation", "query"):
            continue
        c = Checker(p, d)
        if d.name not in called:
            c.warn("W0110", f"no example calls {d.kind} {d.name}", [])
            continue
        for error, path in declared_errors(d.doc.get("steps"), ["steps"]):
            if (d.name, error) not in failed:
                c.warn("W0111", f"no example of {d.name} ends with '{error}'", path)
