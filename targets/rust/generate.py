"""rust target pack: IR -> a Rust crate with its tests.

Deterministic: the same IR, lockfile and pack version give the same files, byte for byte. Each
generated function starts with the spec line it comes from. The code is synchronous.
The data goes through the Store trait: MemoryStore, with no dependencies, and PgStore
(feature "postgres", with database: postgres@0.1 in the manifest), which runs the
reads' SQL from targets/postgres/sql.py.

Output (paths relative to the build directory):
  Cargo.toml
  src/lib.rs, src/runtime.rs (copied from targets/rust/runtime)
  src/model.rs        types, entities, store, validators, constraints, integrations
  src/app.rs          rules, logic wrappers, transitions, operations, reactions, schedules
  src/logic/*.rs      free logic, copied from the lockfile
  src/pg.rs           the Postgres store (feature "postgres")
  schema.sql          from targets/postgres/sql.py
  tests/examples.rs   the spec's examples, for cargo test; on Postgres with
                      --features postgres and SIC_DATABASE_URL set
The application as a service without a transport (targets/driver/contract.py):
  src/observe.rs      copied from targets/rust/runtime: the units the project may watch
  src/service.rs      copied from targets/rust/runtime: calls with JSON values, the worker
                      thread, the driver's loop
  src/calls.rs        the operations, the JSON of their inputs, the records of this
                      application, and start
  src/bin/driver.rs   the driver sic checks it through: cargo run --bin driver
How it is reached from outside (HTTP, WebSocket, a queue) is the project's code, in
native/rust (docs/native.md); the pack writes no server.

The pack's versions are in VERSIONS, as in the typescript pack (docs/upgrade.md); there
is one so far. use() picks the version before generate().
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

NAME = "rust"
HERE = Path(__file__).resolve().parent
# One version so far: its crates are the constants below.
VERSIONS = {"0.1": {}}
LATEST = "0.1"
# The project's transport hook (native/rust): the driver starts it for the screens' gate
# when the project has one.
SERVE = "src/serve.rs"
SESSION = "src/session.rs"  # the project's session hook, for the screens' gate (docs/native.md)
# The runtime sources name the version they were first written for: the copy in a
# build names the version it is built with.
WRITTEN_FOR = "rust@0.1"


def use(version: str) -> None:
    """Build with this version of the pack from now on."""
    global PACK
    if version not in VERSIONS:
        raise SystemExit(f"{NAME}: no version {version} (known: {', '.join(VERSIONS)})")
    PACK = f"{NAME}@{version}"


use(LATEST)


def runtime(name: str) -> str:
    """A file of the runtime, as copied into a build."""
    return (HERE / "runtime" / name).read_text(encoding="utf-8").replace(WRITTEN_FOR, PACK)


def logic_contract() -> str:
    """The contract a free-logic fragment is written against (the AI reads it, in its brief)."""
    return (HERE / "logic.md").read_text(encoding="utf-8").replace(WRITTEN_FOR, PACK)
sys.path.insert(0, str(HERE.parent / "postgres"))
sys.path.insert(0, str(HERE.parent / "driver"))
import contract  # noqa: E402
import sql as postgres  # noqa: E402

# JSON, for the service's calls (targets/driver/contract.py).
JSON_CRATE = 'serde_json = { version = "1.0.154", features = ["preserve_order"] }'
KEYWORDS = {
    "as", "break", "const", "continue", "crate", "else", "enum", "extern", "false", "fn", "for",
    "if", "impl", "in", "let", "loop", "match", "mod", "move", "mut", "pub", "ref", "return",
    "self", "Self", "static", "struct", "super", "trait", "true", "type", "unsafe", "use",
    "where", "while", "async", "await", "dyn", "abstract", "become", "box", "do", "final",
    "macro", "override", "priv", "typeof", "unsized", "virtual", "yield", "try", "gen",
}
OWN = {"app", "ctx", "input", "events", "raw", "store"}


def snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def pascal(name: str) -> str:
    return "".join(p[:1].upper() + p[1:] for p in re.split(r"[_\s]+", name) if p)


def var(name: str) -> str:
    return f"{name}_" if name in KEYWORDS or name in OWN else name


def field(name: str) -> str:
    return f"r#{name}" if name in KEYWORDS else name


def rs_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def deleting_writes(ir: dict) -> dict[str, list[str]]:
    """For each entity, the entities a deletion of one of its records may write: itself and
    those that point to it (cascade, clear, a list that loses it), again and again."""
    pointing: dict[str, set[str]] = {n: set() for n in ir["entities"]}
    for other, oe in ir["entities"].items():
        for spec in oe["fields"].values():
            t = spec["type"]
            target = t.get("name") if t["kind"] == "entity" else (t.get("of") or {}).get("name") if t["kind"] == "list" else None
            if target in pointing:
                pointing[target].add(other)
    out = {}
    for n in ir["entities"]:
        seen, todo = {n}, [n]
        while todo:
            for o in pointing[todo.pop()]:
                if o not in seen:
                    seen.add(o)
                    todo.append(o)
        out[n] = sorted(seen)
    return out


class Gen:
    def __init__(self, ir: dict, fragments: dict[str, str]):
        self.ir = ir
        self.fragments = fragments
        self.S = "app.store"  # how expressions reach the store
        self.sql = postgres.Sql(ir)
        self.pg = (ir["project"].get("targets") or {}).get("database") == postgres.PACK
        self.inputs: dict = {}  # the input declaration of the operation being written
        self.in_params = False  # writing a read's SQL parameters, computed outside its where

    # Types.

    def is_ci_alias(self, name: str | None) -> bool:
        t = self.ir["types"].get(name or "", {})
        return t.get("kind") == "alias" and (t.get("constraints") or {}).get("case") == "insensitive"

    def enum_rust(self, name: str) -> str:
        return f"{name.split('.')[0]}State" if name.endswith(".state") else name

    def rust_type(self, t: dict, raw: bool = False) -> str:
        """raw: the type a caller passes in, before validation (aliases as their base)."""
        k = t["kind"]
        if k == "scalar":
            if t.get("alias") and not raw:
                base = t["alias"]
            else:
                base = {"Text": "String", "Email": "String", "Integer": "i64", "Decimal": "f64",
                        "Boolean": "bool", "Timestamp": "Timestamp", "Duration": "Duration",
                        "Date": "String"}[t["name"]]
        elif k == "alias":
            base = self.rust_type(self.ir["types"][t["name"]]["base"], raw) if raw else t["name"]
        elif k in ("struct",):
            base = t["name"]
        elif k == "enum":
            base = self.enum_rust(t["name"])
        elif k == "entity":
            base = f"{t['name']}Id"
        elif k == "list":
            base = f"Vec<{self.rust_type(t['of'], raw)}>"
        elif k == "page":
            base = f"Page<{t['of']['name']}Id>"
        elif k == "record":
            base = "()"
        else:
            base = "()"
        return f"Option<{base}>" if t.get("optional") else base

    def has_decimal(self, fields: dict) -> bool:
        return any(s["type"].get("name") == "Decimal" for s in fields.values())

    # Validation.

    def constraints(self, c: dict | None) -> str:
        if not c:
            return "&Constraints::NONE"
        parts = []
        if "min" in c:
            parts.append(f"min: Some({float(c['min'])!r})")
        if "max" in c:
            parts.append(f"max: Some({float(c['max'])!r})")
        length = c.get("length") or {}
        if "min" in length:
            parts.append(f"len_min: Some({length['min']})")
        if "max" in length:
            parts.append(f"len_max: Some({length['max']})")
        if c.get("trim"):
            parts.append("trim: true")
        return "&Constraints { " + ", ".join(parts + ["..Constraints::NONE"]) + " }"

    def check_inner(self, t: dict, c: dict | None, v: str, at: str, raw: bool) -> str:
        """Validate a non-optional value v; `at` is a Rust &str expression."""
        k = t["kind"]
        if k == "alias":
            return f"check_{snake(t['name'])}({v}, {at})?"
        if k == "struct":
            return f"check_{snake(t['name'])}({v}, {at})?"
        if k == "scalar":
            name = t["name"]
            ci = (c or {}).get("case") == "insensitive"
            if t.get("alias") and not raw:
                return f"check_{snake(t['alias'])}({v}, {at})?"
            if name == "Date":
                return f"day({v}, {at}, {self.constraints(c)})?"
            if name == "Text":
                if ci:
                    return f"ci_text({v}, {at}, {self.constraints(c)})?"
                return f"text({v}, {at}, {self.constraints(c)})?" if c else v
            if name == "Email":
                return f"email({v}, {at}, {self.constraints(c)})?"
            if name == "Integer" and c:
                return f"integer({v}, {at}, {self.constraints(c)})?"
            if name == "Decimal" and c:
                return f"number({v}, {at}, {self.constraints(c)})?"
            return v
        if k == "entity" and raw:
            return f"{{ let id_ = {v}; {self.S}.{snake(t['name'])}(id_)?; id_ }}"
        if k == "list":
            of = t["of"]
            inner = self.check_inner(of, None, "x_", at, raw)
            ids = of["kind"] == "entity" and not of.get("optional")
            out = v
            if inner != "x_":
                out = (f"{v}.into_iter().map(|x_| -> Res<_> {{ Ok({inner}) }})"
                       f".collect::<Res<Vec<_>>>()?")
                if ids:
                    # the records named, in one query, before each is checked
                    out = (f"{{ let v_ = {v}; {self.S}.prefetch({rs_str(of['name'])}, "
                           f"&v_.iter().map(|x_| x_.0).collect::<Vec<i64>>())?; "
                           f"v_.into_iter().map(|x_| -> Res<_> {{ Ok({inner}) }}).collect::<Res<Vec<_>>>()? }}")
            if t.get("many"):
                return f"distinct_ids({out})" if ids else f"distinct({out})"
            return out
        return v

    @staticmethod
    def unit(kind: str, name: str, decl: dict) -> str:
        """The unit of a declaration that runs, for the project's observer (observe.rs)."""
        return (f"crate::observe::Unit {{ kind: {rs_str(kind)}, name: {rs_str(name)}, "
                f"at: {rs_str(decl['at'])}, module: {rs_str(decl.get('module') or '')}, "
                f"unlinkable: {'true' if decl.get('unlinkable') else 'false'} }}")

    @staticmethod
    def error(code: str, detail: str, at: str | None) -> str:
        """A SpecError, of the rule declared at `at` when there is one."""
        if at is None:
            return f"SpecError::new({rs_str(code)}, {detail})"
        return f"SpecError::rule({rs_str(code)}, {detail}, {rs_str(at)})"

    def located(self, decl: dict, expr: str) -> str:
        """expr, with the declaration's spec line as the rule of its errors."""
        if not decl.get("at") or "?" not in expr:
            return expr
        return f"(|| -> Res<_> {{ Ok({expr}) }})().map_err(|e_| e_.located({rs_str(decl['at'])}))?"

    def check(self, t: dict, c: dict | None, v: str, v_opt: bool, at: str, raw: bool = False) -> str:
        """Validate v for a slot of type t. v_opt: v is an Option."""
        if t.get("optional"):
            inner = self.check_inner({**t, "optional": False}, c, "x_", at, raw)
            if not v_opt:
                return f"Some({v})" if inner == "x_" else f"{{ let x_ = {v}; Some({inner}) }}"
            if inner == "x_":
                return v
            return f"match {v} {{ Some(x_) => Some({inner}), None => None }}"
        if v_opt:
            v = f"{v}.expect(\"checked by the compiler\")"
        return self.check_inner(t, c, v, at, raw)

    def literal(self, t: dict, value) -> str:
        """A default or test value of type t, before validation."""
        if value is None:
            return "None"
        if t.get("optional"):
            return f"Some({self.literal({**t, 'optional': False}, value)})"
        k = t["kind"]
        if k == "alias":
            alias = self.ir["types"][t["name"]]
            if self.is_ci_alias(t["name"]):
                return f"CiText::from({rs_str(value)})"
            return self.literal(alias["base"], value)
        if k == "scalar":
            name = t["name"]
            if name in ("Text", "Email", "Date"):
                return f"String::from({rs_str(value)})"
            if name == "Integer":
                return f"{int(value)}i64"
            if name == "Decimal":
                return f"{float(value)!r}f64"
            if name == "Boolean":
                return "true" if value else "false"
            if name == "Timestamp":
                return f"Timestamp::parse({rs_str(value)})?"
            if name == "Duration":
                return f"Duration({int(value)})"  # milliseconds, in the IR
        if k == "enum":
            return f"{self.enum_rust(t['name'])}::{pascal(value)}"
        return json.dumps(value)

    def raw_literal(self, t: dict, value, names: dict) -> str:
        """Test data for an input, as the caller passes it (raw types)."""
        if value is None:
            return "None"
        if t.get("optional"):
            return f"Some({self.raw_literal({**t, 'optional': False}, value, names)})"
        k = t["kind"]
        if k == "entity":
            return names[value]
        if k == "list":
            if not value:  # an empty list: Rust needs its element type
                return f"Vec::<{self.rust_type(t['of'], raw=True)}>::new()"
            return "vec![" + ", ".join(self.raw_literal(t["of"], x, names) for x in value) + "]"
        if k == "struct":
            fields = self.ir["types"][t["name"]]["fields"]
            return f"{t['name']} {{ " + ", ".join(
                f"{field(f)}: {self.raw_literal(fields[f]['type'], value.get(f), names)}" for f in fields) + " }"
        if k == "alias":
            return self.raw_literal(self.ir["types"][t["name"]]["base"], value, names)
        return self.literal(t, value)

    def value_literal(self, t: dict, value, names: dict) -> str:
        """Test data for a field (given), with the field's type."""
        if value is None:
            return "None"
        k = t["kind"]
        if t.get("optional"):
            return self.value_literal({**t, "optional": False}, value, names)
        if k == "entity":
            return names[value]
        if k == "list":
            if not value:  # an empty list: Rust needs its element type
                return f"Vec::<{self.rust_type(t['of'], raw=True)}>::new()"
            return "vec![" + ", ".join(self.value_literal(t["of"], x, names) for x in value) + "]"
        if k == "struct":
            fields = self.ir["types"][t["name"]]["fields"]
            parts = []
            for f, spec in fields.items():
                v = value.get(f)
                lit = self.value_literal(spec["type"], v, names)
                if spec["type"].get("optional") and v is not None:
                    lit = f"Some({lit})"
                parts.append(f"{field(f)}: {lit}")
            return f"{t['name']} {{ " + ", ".join(parts) + " }"
        return self.literal(t, value)

    # Expressions.

    def unwrap(self, code: str) -> str:
        """An Option the compiler proved present. A read's parameters are computed outside
        the condition that proves it (input.x == null || ... input.x.y): there an absent
        value is an error, and the read falls back to the app."""
        if self.in_params:
            return f'{code}.ok_or_else(|| SpecError::new("not_found", "an absent value"))?'
        return f'{code}.expect("checked by the compiler")'

    def declared_optional(self, n: dict) -> bool:
        owner = n["of"].get("type") or {}
        fields = {}
        if owner.get("kind") == "record" and n["of"].get("k") == "var" and n["of"].get("name") == "input":
            fields = self.inputs
        elif owner.get("kind") == "entity":
            fields = self.ir["entities"].get(owner.get("name"), {}).get("fields", {})
        elif owner.get("kind") == "struct":
            fields = self.ir["types"].get(owner.get("name"), {}).get("fields", {})
        return bool(((fields.get(n["name"]) or {}).get("type") or {}).get("optional"))

    def is_opt(self, n: dict) -> bool:
        return bool((n.get("type") or {}).get("optional"))

    def ex(self, n: dict, env: dict) -> str:
        k = n["k"]
        if k == "lit":
            v = n["value"]
            if v is None:
                return "None"
            if isinstance(v, bool):
                return "true" if v else "false"
            if isinstance(v, int):
                return f"{v}i64" if (n.get("type") or {}).get("name") != "Decimal" else f"{float(v)!r}"
            if isinstance(v, float):
                return repr(v)
            return f"String::from({rs_str(v)})"
        if k == "var":
            code, opt = env[n["name"]]
            if opt and not self.is_opt(n):
                return self.unwrap(f"{code}.clone()")
            return f"{code}.clone()"
        if k == "field":
            return self.field(n, env, sure=True)
        if k == "me":  # me.<field>: the caller's record (D39)
            entity = n["entity"]
            mine = self.read(n["read"], {"me": env["me"]})
            code = f"{self.S}.{snake(entity)}(mine({mine}, {rs_str(entity)}, {rs_str(n.get("at") or "")})?)?.{field(n['name'])}.clone()"
            decl = self.ir["entities"][entity]["fields"].get(n["name"], {})
            if (decl.get("type") or {}).get("optional") and not self.is_opt(n):
                code = self.unwrap(code)
            return code
        if k == "binary":
            return self.binary(n, env)
        if k == "not":
            return f"!({self.ex(n['of'], env)})"
        if k == "neg":
            return f"-({self.ex(n['of'], env)})"
        if k == "cond":  # both branches of the node's type (an ItemName and a Text: a Text)
            t = n.get("type") or {}
            branches = []
            for b in (n["then"], n["else"]):
                if b.get("k") == "lit" and b.get("value") is None:
                    branches.append("None")
                    continue
                code = self.convert(self.ex(b, env), b.get("type"), t, self.is_opt(b))
                branches.append(f"Some({code})" if t.get("optional") and not self.is_opt(b) else code)
            return f"(if {self.ex(n['if'], env)} {{ {branches[0]} }} else {{ {branches[1]} }})"
        if k == "list":
            of = (n.get("type") or {}).get("of")
            return "vec![" + ", ".join(self.convert(self.ex(a, env), a.get("type"), of, self.is_opt(a))
                                      for a in n["items"]) + "]"
        if k == "struct":  # a value of a type with fields written in the expression (D48), each field checked
            name = n["type"]["name"]
            parts = []
            for f, spec in self.ir["types"][name]["fields"].items():
                node = n["fields"].get(f)
                if node is None or (node.get("k") == "lit" and node.get("value") is None):
                    parts.append(f"{field(f)}: None")
                    continue
                v, v_opt = self.slot(spec["type"], node, env)
                checked = self.check(spec["type"], spec.get("constraints"), v, v_opt, rs_str(f"{name}.{f}"))
                parts.append(f"{field(f)}: {checked}")
            return self.located(n, f"{name} {{ " + ", ".join(parts) + " }")
        if k == "index":
            return f"{self.ex(n['of'], env)}[({self.ex(n['key'], env)}) as usize].clone()"
        if k == "call":
            return self.call(n, env)
        if k == "rule":  # rule_<name>: a query LongLabel and a rule long_label do not meet
            params = list(self.ir["rules"][n["name"]]["params"].values())
            args = "".join(", " + self.convert(self.ex(a, env), a.get("type"), s["type"], self.is_opt(a))
                           for a, s in zip(n["args"], params))
            return f"rule_{n['name']}(app, ctx{args})?"
        if k == "logic":
            params = list(self.ir["logic"][n["name"]]["input"].values())
            args = "".join(", " + self.convert(self.ex(a, env), a.get("type"), s["type"], self.is_opt(a))
                           for a, s in zip(n["args"], params))
            return f"{snake(n['name'])}(app, ctx{args})?"
        if k == "integration":
            decl = self.ir["integrations"][n["integration"]]
            args = ", ".join(self.ex(a, env) for a in n["args"])
            call = f"app.integrations.{snake(n['integration'])}.{n['action']}({args})"
            failure = decl.get("on_failure", "absent")
            if failure == "absent":
                return f"(match {call} {{ Ok(v_) => v_, Err(_) => None }})"
            if "error" in failure:
                return f"{call}.map_err(|e_| SpecError::rule({rs_str(failure['error'])}, e_, {rs_str(decl['at'])}))?"
            raise ValueError("on_failure: return is not supported yet")
        if k == "macro":
            v = var(n["var"])
            inner = {**env, n["var"]: (v, False)}
            body = self.ex(n["body"], inner)
            xs = self.ex(n["of"], env)
            name = n["name"]
            if name == "all":
                return f"{{ let mut ok_ = true; for {v} in {xs} {{ if !({body}) {{ ok_ = false; break; }} }} ok_ }}"
            if name == "exists":
                return f"{{ let mut ok_ = false; for {v} in {xs} {{ if {body} {{ ok_ = true; break; }} }} ok_ }}"
            if name == "exists_one":
                return f"{{ let mut n_ = 0; for {v} in {xs} {{ if {body} {{ n_ += 1; }} }} n_ == 1 }}"
            if name == "map":
                return f"{{ let mut out_ = Vec::new(); for {v} in {xs} {{ out_.push({body}); }} out_ }}"
            if name == "filter":
                return f"{{ let mut out_ = Vec::new(); for {v} in {xs} {{ if {body} {{ out_.push({v}); }} }} out_ }}"
        if k == "method" and n["name"] == "size":
            return f"({self.ex(n['of'], env)}.len() as i64)"
        if k == "method" and n["name"] in ("startsWith", "endsWith", "contains"):
            return f"text_has({rs_str(n['name'])}, &{self.ex(n['of'], env)}, &{self.ex(n['args'][0], env)})"
        raise ValueError(f"cannot compile {k}")

    def field(self, n: dict, env: dict, sure: bool) -> str:
        of = n["of"]
        okind = (of.get("type") or {}).get("kind")
        name = field(n["name"])
        if okind == "entity":
            base = self.ex(of, env)
            if self.is_opt(of):
                # Through an absent record, as load(null) in TypeScript: not_found.
                base = f'{base}.ok_or_else(|| SpecError::new("not_found", "an absent {of["type"]["name"]}"))?'
            code = f"{self.S}.{snake(of['type']['name'])}({base})?.{name}.clone()"
        elif of["k"] == "var" and okind != "struct":
            code = f"{env[of['name']][0]}.{name}.clone()"
        else:
            code = f"{self.ex(of, env)}.{name}.clone()"
        if sure and self.declared_optional(n) and not self.is_opt(n):
            code = self.unwrap(code)
        return code

    def enum_of(self, n: dict) -> str | None:
        t = n.get("type") or {}
        return self.enum_rust(t["name"]) if t.get("kind") == "enum" else None

    def binary(self, n: dict, env: dict) -> str:
        op, l, r = n["op"], n["left"], n["right"]
        if op in ("&&", "||"):
            return f"({self.ex(l, env)} {op} {self.ex(r, env)})"
        is_null = lambda x: x.get("k") == "lit" and x.get("value") is None  # noqa: E731
        is_str = lambda x: x.get("k") == "lit" and isinstance(x.get("value"), str)  # noqa: E731
        if op in ("==", "!="):
            if is_null(l) or is_null(r):
                other = r if is_null(l) else l
                return f"{self.ex(other, env)}.{'is_some' if op == '!=' else 'is_none'}()"
            if is_str(l) and not is_str(r):
                l, r = r, l
            enum = self.enum_of(l) or self.enum_of(r)
            if enum and is_str(r):
                value = f"{enum}::{pascal(r['value'])}"
                return f"({self.ex(l, env)} {op} {'Some(' + value + ')' if self.is_opt(l) else value})"
            a = self.ex(l, env)
            b = rs_str(r["value"]) if is_str(r) else self.ex(r, env)
            if is_str(r) and self.is_opt(l):
                # Option<String> (a Text or a Date) against a literal: compare as &str
                return f"({a}.as_deref() {op} Some({b}))"
            lo, ro = self.is_opt(l), self.is_opt(r) and not is_str(r)
            a, b = self.numbers(l, r, a, b, lo, ro)
            a, b = self.texts(l, r, a, b, lo, ro)
            if lo and not ro:
                b = f"Some({b})"
            elif ro and not lo:
                a = f"Some({a})"
            return f"({a} {op} {b})"
        if op == "in":
            of = (r.get("type") or {}).get("of")
            return f"{self.ex(r, env)}.contains(&{self.convert(self.ex(l, env), l.get('type'), of, self.is_opt(l))})"
        a, b = self.numbers(l, r, self.ex(l, env), self.ex(r, env))
        lt = l.get("type") or {}
        if op in ("<", "<=", ">", ">="):
            for side, other in ((l, r), (r, l)):
                if is_str(side):
                    alias = (other.get("type") or {}).get("alias")
                    lit = f"CiText::from({rs_str(side['value'])})" if self.is_ci_alias(alias) else None
                    if lit:
                        a, b = (lit, b) if side is l else (a, lit)
            return f"({a} {op} {b})"
        if op == "+" and lt.get("kind") == "list":
            return f"[{a}, {b}].concat()"
        if op == "+" and lt.get("name") in ("Text", "Email"):
            return f"format!(\"{{}}{{}}\", {a}, {b})"
        rt = (n.get("type") or {}).get("name")
        if op in ("+", "-") and rt in ("Timestamp", "Duration"):
            check = "in_time" if rt == "Timestamp" else "in_span"
            return f"{check}({a} {op} {b}, {rs_str(n.get('at') or '')})?"
        return f"({a} {op} {b})"

    def texts(self, l: dict, r: dict, a: str, b: str, lo: bool = False, ro: bool = False) -> tuple[str, str]:
        """An enumeration with a text: the enumeration as its text (D50), in a list too; an
        ItemName with a Text: the Text as an ItemName, so the case is ignored, as in the
        other targets."""
        sa, sb = self.shape(l.get("type")), self.shape(r.get("type"))

        def has_enum(x):
            return isinstance(x, tuple) and (x[0] == "enum" or has_enum(x[1]))

        def has_text(x):
            return x in ("text", "ci") or (isinstance(x, tuple) and x[0] == "list" and has_text(x[1]))

        if has_enum(sa) and has_text(sb):
            return self.convert(a, l.get("type"), r.get("type"), lo), b
        if has_enum(sb) and has_text(sa):
            return a, self.convert(b, r.get("type"), l.get("type"), ro)
        if sa == "ci" and sb == "text" and not ro:
            return a, f"CiText::from({b})"
        if sb == "ci" and sa == "text" and not lo:
            return f"CiText::from({a})", b
        return a, b

    def numbers(self, l: dict, r: dict, a: str, b: str, lo: bool = False, ro: bool = False) -> tuple[str, str]:
        """An Integer with a Decimal: the Integer as f64, as both are numbers."""
        names = [(x.get("type") or {}).get("name") for x in (l, r)]
        if names == ["Integer", "Decimal"]:
            return (f"{a}.map(|x_| x_ as f64)" if lo else f"({a} as f64)"), b
        if names == ["Decimal", "Integer"]:
            return a, (f"{b}.map(|x_| x_ as f64)" if ro else f"({b} as f64)")
        return a, b

    def call(self, n: dict, env: dict) -> str:
        fn, args = n["fn"], n["args"]
        if fn == "has":
            if args[0]["k"] == "me":
                return f"{self.ex({**args[0], 'type': {**(args[0].get('type') or {}), 'optional': True}}, env)}.is_some()"
            return f"{self.field(args[0], env, sure=False)}.is_some()"
        xs = [self.ex(a, env) for a in args]
        if fn in ("days", "hours", "minutes"):
            unit = {"days": 86_400_000, "hours": 3_600_000, "minutes": 60_000}[fn]
            return f"span({xs[0]}, {unit}, {rs_str(fn)}, {rs_str(n.get('at') or '')})?"
        if fn == "size":
            return f"({xs[0]}.len() as i64)"
        if fn == "date":
            return f"date_of({xs[0]})"
        if fn == "consecutive":
            return f"consecutive(&{xs[0]})"
        if fn == "all_distinct":
            return f"all_distinct(&{xs[0]})"
        if fn == "same_elements":
            return f"same_elements(&{xs[0]}, &{xs[1]})"
        raise ValueError(f"cannot compile function {fn}")

    # Reads.

    def query_params(self, params: list[dict], env: dict) -> str:
        """The values of a query's parameters, as text, or None when one cannot be computed
        (the store then gives every id, and the app reads)."""
        if not params:
            return "Some(Vec::new())"
        self.in_params = True
        values = ", ".join(f"SqlText::to_sql(&({self.ex(p['ast'], env)}))" for p in params)
        self.in_params = False
        return f"(|| -> Res<Vec<Option<String>>> {{ Ok(vec![{values}]) }})().ok()"

    def read(self, sel: dict, env: dict) -> str:
        """A block expression: the store gives candidates (all ids, or what the SQL kept),
        the app checks the conditions left to it and sorts if the store did not."""
        entity, mode = sel["entity"], sel["mode"]
        plan = self.sql.select(sel)
        row = var(sel["row"])
        inner = {**env, sel["row"]: (row, False)}
        full = self.ex(sel["where"]["ast"], inner) if "where" in sel else "true"
        rest = self.ex(plan["rest"], inner) if plan["rest"] else "true"
        params = self.query_params(plan["params"], env)
        test = full if full == rest else f"(if applied_ {{ {rest} }} else {{ {full} }})"
        body = [
            f"let found_ = {self.S}.select({rs_str(entity)}, Query {{ sql: {rs_str(plan['sql'])}, params: {params} }})?;",
            "let applied_ = found_.applied;",
            # the rows of the candidates, in one query, when the app looks at them
            *([f"if {'true' if rest != 'true' or (sel.get('order_by') and not plan['ordered']) else '!applied_'} "
               f"{{ {self.S}.prefetch({rs_str(entity)}, &found_.ids)?; }}"] if test != "true" or sel.get("order_by") else []),
            "let mut ids_ = Vec::new();",
            # a candidate left out was read only to be left out: its incident does not need it
            f"for id_ in found_.ids {{ let {row} = {entity}Id(id_); let mark_ = {self.S}.reads().mark(); "
            f"if {test} {{ {self.S}.reads().note({rs_str(entity)}, id_); ids_.push({row}); }} else {{ {self.S}.reads().forget(mark_); }} }}",
        ]
        if sel.get("order_by"):
            keys = []
            for o in sel["order_by"]:
                k = self.ex(o["expr"]["ast"], inner)
                keys.append(k if self.is_opt(o["expr"]["ast"]) else f"Some({k})")
            cmp = ""
            for i, o in enumerate(sel["order_by"]):
                c = f"order(&x_.1.{i}, &y_.1.{i})" + (".reverse()" if o["desc"] else "")
                cmp = c if not cmp else f"{cmp}.then_with(|| {c})"
            cmp += ".then_with(|| x_.0.cmp(&y_.0))"
            when = "!applied_" if plan["ordered"] else "true"
            body.append(f"if {when} {{ let mut keyed_ = Vec::new(); for {row} in ids_ {{ "
                        f"keyed_.push(({row}, ({', '.join(keys)},))); }} keyed_.sort_by(|x_, y_| {cmp}); "
                        f"ids_ = keyed_.into_iter().map(|x_| x_.0).collect(); }}")
        if sel.get("page"):
            # the last step of a page<E> query (docs/syntax.md): the records after `after` in
            # this order (after need not match the where any more), at most `limit` of them
            ent_t = {"kind": "entity", "name": entity}
            def inp(name, t):
                return self.ex({"k": "field", "of": {"k": "var", "name": "input", "type": {"kind": "record"}},
                                "name": name, "type": t}, env)
            keys = []
            for o in sel["order_by"]:
                k = self.ex(o["expr"]["ast"], inner)
                keys.append(k if self.is_opt(o["expr"]["ast"]) else f"Some({k})")
            cmp = ""
            for i, o in enumerate(sel["order_by"]):
                c = f"order(&k_.{i}, &at_.{i})" + (".reverse()" if o["desc"] else "")
                cmp = c if not cmp else f"{cmp}.then_with(|| {c})"
            body.append(f"if let Some(a_) = {inp('after', {**ent_t, 'optional': True})} {{ "
                        f"let at_ = {{ let {row} = a_; ({', '.join(keys)},) }}; let mut rest_ = Vec::new(); "
                        f"for {row} in ids_ {{ let k_ = ({', '.join(keys)},); "
                        f"if {cmp}.then_with(|| {row}.cmp(&a_)) == std::cmp::Ordering::Greater {{ rest_.push({row}); }} }} "
                        f"ids_ = rest_; }}")
            body.append(f"let limit_ = ({inp('limit', {'kind': 'scalar', 'name': 'Integer'})}) as usize;")
            body.append("let items_: Vec<_> = ids_.iter().take(limit_).copied().collect();")
            body.append("let next_ = if ids_.len() > limit_ { items_.last().copied() } else { None };")
            cut = "{ " + " ".join(body) + " Page { items: items_, next: next_ } }"
            first, after = self.sql.page_sql(sel, False), self.sql.page_sql(sel, True)
            if not (first and after):
                return cut
            # the page as one query of the database: the keys of `after` are read as the app
            # would (a record that is not there is not_found), then only the page comes back
            after_v = inp("after", {**ent_t, "optional": True})
            touch = f"{self.S}.{snake(entity)}(a_)?;" if sel.get("order_by") else ""
            return ("{ " + f"if let Some(a_) = {after_v} {{ {touch} }} "
                    f"let found_ = {self.S}.select({rs_str(entity)}, if {after_v}.is_some() "
                    f"{{ Query {{ sql: {rs_str(after['sql'])}, params: {self.query_params(after['params'], env)} }} }} "
                    f"else {{ Query {{ sql: {rs_str(first['sql'])}, params: {self.query_params(first['params'], env)} }} }})?; "
                    "if found_.applied { "
                    f"let ids_: Vec<{entity}Id> = found_.ids.into_iter().map({entity}Id).collect(); "
                    f"for id_ in &ids_ {{ {self.S}.reads().note({rs_str(entity)}, id_.0); }} "
                    f"let limit_ = ({inp('limit', {'kind': 'scalar', 'name': 'Integer'})}) as usize; "
                    "let items_: Vec<_> = ids_.iter().take(limit_).copied().collect(); "
                    "let next_ = if ids_.len() > limit_ { items_.last().copied() } else { None }; "
                    f"Page {{ items: items_, next: next_ }} }} else {cut} }}")
        all_ = "{ " + " ".join(body) + " ids_ }"
        if mode == "all":
            return all_
        if mode == "one":
            return (f"{{ let found_ = {all_}; if found_.len() > 1 {{ return Err(SpecError::new(\"internal\", "
                    f"\"one: {entity} matched several records\")); }} found_.first().copied() }}")
        if mode == "count":
            return f"({all_}.len() as i64)"
        if mode == "exists":
            return f"!{all_}.is_empty()"
        if mode == "none":
            return f"{all_}.is_empty()"
        raise ValueError(mode)

    # Steps.

    def slot(self, t: dict, node: dict, env: dict) -> tuple[str, bool]:
        """(code, is Option) of an expression written into a slot of type t: a text
        literal in an enum slot is the enum's value."""
        if t["kind"] == "enum" and node.get("k") == "lit" and isinstance(node.get("value"), str):
            return self.literal({**t, "optional": False}, node["value"]), False
        if t["kind"] == "enum" and node.get("k") == "cond":
            # an enum computed with ? : (value: cond ? "a" : "b"): each branch is the enum's value
            (a, ao), (b, bo) = self.slot(t, node["then"], env), self.slot(t, node["else"], env)
            if ao != bo:
                a, b = (a, f"Some({b})") if ao else (f"Some({a})", b)
            return f"(if {self.ex(node['if'], env)} {{ {a} }} else {{ {b} }})", ao or bo
        code, opt = self.ex(node, env), self.is_opt(node)
        return self.convert(code, node.get("type"), t, opt), opt

    def shape(self, t: dict | None):
        """What a value of type t is in Rust, for convert: ci (CiText), text (String),
        int, dec, ("enum", rust name), ("list", shape of the elements), or None."""
        if not t:
            return None
        k = t.get("kind")
        if k == "alias":
            return "ci" if self.is_ci_alias(t["name"]) else self.shape(self.ir["types"][t["name"]]["base"])
        if k == "scalar":
            if self.is_ci_alias(t.get("alias")):
                return "ci"
            return {"Text": "text", "Email": "text", "Integer": "int", "Decimal": "dec"}.get(t["name"])
        if k == "enum":
            return ("enum", self.enum_rust(t["name"]))
        if k == "list":
            inner = self.shape(t.get("of"))
            return ("list", inner) if inner else None
        return None

    def convert(self, code: str, got: dict | None, want: dict | None, opt: bool) -> str:
        """code, a value of type got (an Option if opt), as a value of type want: an ItemName
        as a Text and back, an Integer as a Decimal, and the conversions that check the value
        (D50): a Decimal as an Integer, a Text as an enumeration, element by element in a list."""
        conv = self.converter(self.shape(got), self.shape(want))
        if conv is None:
            return code
        if opt:
            return f"(match {code} {{ Some(x_) => Some({conv('x_')}), None => None }})"
        return conv(code)

    def converter(self, a, b):
        """A function from Rust code of shape a to code of shape b, or None when they are one."""
        if a is None or b is None or a == b:
            return None
        if b == "text" and a == "ci":
            return lambda v: f"String::from({v})"
        if b == "ci" and a == "text":
            return lambda v: f"CiText::from({v})"
        if b in ("text", "ci") and isinstance(a, tuple) and a[0] == "enum":
            wrap = "CiText::from" if b == "ci" else "String::from"
            return lambda v: f"{wrap}({v}.as_str())"
        if isinstance(b, tuple) and b[0] == "enum" and a in ("text", "ci"):
            return lambda v: f"{b[1]}::parse(&String::from({v}))?"
        if b == "dec" and a == "int":
            return lambda v: f"(({v}) as f64)"
        if b == "int" and a == "dec":
            return lambda v: f"whole({v})?"
        if isinstance(a, tuple) and isinstance(b, tuple) and a[0] == b[0] == "list":
            inner = self.converter(a[1], b[1])
            if inner is None:
                return None
            return lambda v: (f"{v}.into_iter().map(|e_| -> Res<_> {{ Ok({inner('e_')}) }})"
                              f".collect::<Res<Vec<_>>>()?")
        return None

    def entity_value(self, entity: str, values: dict, env: dict, at: str, state: str | None = None,
                     data: bool = False, names: dict | None = None) -> str:
        """A struct literal for a new record: set values checked, defaults, initial state."""
        e = self.ir["entities"][entity]
        parts = []
        for f, spec in e["fields"].items():
            t = spec["type"]
            where = rs_str(f"{at} {f}")
            if f in values:
                if data:
                    v, v_opt = self.value_literal(t, values[f], names or {}), False
                    if values[f] is None:
                        parts.append(f"{field(f)}: None")
                        continue
                else:
                    node = values[f]["ast"]
                    if node.get("k") == "lit" and node.get("value") is None:
                        parts.append(f"{field(f)}: None")
                        continue
                    v, v_opt = self.slot(t, node, env)
                parts.append(f"{field(f)}: {self.located(spec, self.check(t, spec.get('constraints'), v, v_opt, where))}")
            elif "default" in spec:
                parts.append(f"{field(f)}: {self.located(spec, self.check(t, spec.get('constraints'), self.literal({**t, 'optional': False}, spec['default']), False, where))}")
            else:
                parts.append(f"{field(f)}: None")
        if "states" in e:
            st = state or e["states"]["initial"]
            parts.append(f"state: {entity}State::{pascal(st)}")
        return f"{entity} {{ " + ", ".join(parts) + " }"

    def steps(self, steps: list, env: dict, depth: int) -> list[str]:
        pad = "    " * depth
        out = []
        env = dict(env)
        for s in steps:
            op = s["op"]
            out.append(f"{pad}// {s['at']}")
            out.append(f"{pad}crate::observe::step({rs_str(s['at'])});")
            if op == "let":
                if "read" in s:
                    value, opt = self.read(s["read"], env), s["read"]["mode"] == "one"
                else:
                    value, opt = self.ex(s["value"]["ast"], env), self.is_opt(s["value"]["ast"])
                name = var(s["name"])
                out.append(f"{pad}let {name} = {value};")
                env[s["name"]] = (name, opt)
            elif op == "require":
                out.append(f"{pad}if !({self.ex(s['cond']['ast'], env)}) {{")
                out.append(f"{pad}    return Err(SpecError::rule({rs_str(s['error'])}, {rs_str(s['at'])}, {rs_str(s['at'])}));")
                out.append(f"{pad}}}")
            elif op == "if":
                out.append(f"{pad}if {self.ex(s['cond']['ast'], env)} {{")
                out += self.steps(s["then"], env, depth + 1)
                if s["else"]:
                    out.append(f"{pad}}} else {{")
                    out += self.steps(s["else"], env, depth + 1)
                out.append(f"{pad}}}")
            elif op == "create":
                entity = s["entity"]
                row = self.entity_value(entity, s["set"], env, s["at"])
                call = f"{{ let row_ = {row}; {self.S}.insert_{snake(entity)}(row_)? }}"
                if "bind" in s:
                    name = var(s["bind"])
                    out.append(f"{pad}let {name} = {call};")
                    env[s["bind"]] = (name, False)
                else:
                    out.append(f"{pad}{call};")
            elif op == "update":
                outer = env
                if "read" in s:
                    # every record of the read (read once, before the first change); set sees it as the row
                    sel = {**s["read"], "mode": "all"}
                    entity = sel["entity"]
                    out.append(f"{pad}for id_ in {self.read(sel, env)} {{")
                    env = {**env, sel["row"]: ("id_", False)}
                else:
                    entity = s["target"]["type"]["name"]
                    out.append(f"{pad}{{")
                    out.append(f"{pad}    let id_ = {self.ex(s['target']['ast'], env)};")
                fields = self.ir["entities"][entity]["fields"]
                if s.get("only_present"):
                    for f, e in s["set"].items():
                        spec = fields[f]
                        t = {**spec["type"], "optional": False}
                        checked = self.located(spec, self.check(t, spec.get("constraints"), "x_", False, rs_str(f"{s['at']} {f}"), raw=True))
                        out.append(f"{pad}    if let Some(x_) = {self.ex(e['ast'], env)} {{")
                        out.append(f"{pad}        let v_ = {checked};")
                        out.append(f"{pad}        let mut row_ = {self.S}.{snake(entity)}(id_)?;")
                        out.append(f"{pad}        row_.{field(f)} = v_;")
                        out.append(f"{pad}        {self.S}.put_{snake(entity)}(id_, row_)?;")
                        out.append(f"{pad}    }}")
                else:
                    for f, e in s["set"].items():
                        spec = fields[f]
                        node = e["ast"]
                        if node.get("k") == "lit" and node.get("value") is None:
                            v = "None"
                        else:
                            v = self.located(spec, self.check(spec["type"], spec.get("constraints"), *self.slot(spec["type"], node, env),
                                                              rs_str(f"{s['at']} {f}")))
                        out.append(f"{pad}    let v_{f} = {v};")
                    out.append(f"{pad}    let mut row_ = {self.S}.{snake(entity)}(id_)?;")
                    for f in s["set"]:
                        out.append(f"{pad}    row_.{field(f)} = v_{f};")
                    for f in s.get("clear") or []:
                        out.append(f"{pad}    row_.{field(f)} = None;")
                    out.append(f"{pad}    {self.S}.put_{snake(entity)}(id_, row_)?;")
                out.append(f"{pad}}}")
                env = outer
            elif op == "apply":
                fn = f"{snake(s['entity'])}_{s['transition']}"
                if "read" in s:
                    out.append(f"{pad}for id_ in {self.read({**s['read'], 'mode': 'all'}, env)} {{")
                    out.append(f"{pad}    {fn}(app, ctx, id_)?;")
                    out.append(f"{pad}}}")
                else:
                    out.append(f"{pad}{fn}(app, ctx, {self.ex(s['target']['ast'], env)})?;")
            elif op == "delete":
                if "read" in s:
                    sel = {**s["read"], "mode": "all"}
                    out.append(f"{pad}for id_ in {self.read(sel, env)} {{")
                    out.append(f"{pad}    {self.S}.delete_{snake(sel['entity'])}(id_)?;")
                    out.append(f"{pad}}}")
                else:
                    entity = s["target"]["type"]["name"]
                    out.append(f"{pad}{self.S}.delete_{snake(entity)}({self.ex(s['target']['ast'], env)})?;")
            elif op == "emit":
                ev = self.ir["events"][s["event"]]
                parts = []
                for f, e in s["with"].items():
                    spec = ev["fields"][f]
                    v, v_opt = self.slot(spec["type"], e["ast"], env)
                    if spec["type"].get("optional") and not v_opt:
                        v, v_opt = f"Some({v})", True
                    if f in (s.get("check") or []):  # the event's type checks the value: invalid_output (D51)
                        checked = self.check(spec["type"], spec.get("constraints"), "v_", v_opt, rs_str(f))
                        v = f"outgoing(&{rs_str(spec.get('at') or s['at'])}, (|| -> Res<_> {{ let v_ = {v}; Ok({checked}) }})())?"
                    parts.append(f"{field(f)}: {v}")
                for f, spec in ev["fields"].items():
                    if f not in s["with"]:
                        parts.append(f"{field(f)}: None")
                out.append(f"{pad}events.push(Event::{s['event']}({s['event']}Event {{ {', '.join(parts)} }}));")
            elif op == "return":
                value = self.read(s["read"], env) if "read" in s else self.ex(s["value"]["ast"], env)
                out_t = getattr(self, "returns", None)
                if "read" not in s and out_t:
                    node = s["value"]["ast"]
                    if node.get("k") == "lit" and node.get("value") is None:
                        value = "None"
                    else:
                        opt = self.is_opt(node)
                        value = self.convert(value, node.get("type"), out_t, opt)
                        if out_t.get("optional") and not opt:
                            value, opt = f"Some({value})", True
                        if s.get("check"):  # the output's type checks the value: invalid_output (D51)
                            checked = self.check(out_t, None, "v_", opt, rs_str("output"))
                            value = (f"outgoing(&{rs_str(s['at'])}, (|| -> Res<_> {{ let v_ = {value}; Ok({checked}) }})())?")
                out.append(f"{pad}return Ok({value});")
        return out

    # Files.

    def model(self) -> str:
        ir = self.ir
        self.S = "store"
        L = [
            f"// @generated by sic ({PACK}) from the IR. Do not edit: change the spec.",
            "#![allow(unused_variables, unused_mut, unused_imports, unused_parens, clippy::all)]",
            "use std::cell::{Cell, RefCell};",
            "use std::collections::{BTreeMap, BTreeSet};",
            "use std::sync::{Arc, Condvar, Mutex, MutexGuard};",
            "use crate::runtime::*;",
            "",
        ]
        for name, t in sorted(ir["types"].items()):
            L.append(f"// {t['at']}")
            if t["kind"] == "alias":
                base = t["base"]
                ci = self.is_ci_alias(name)
                rust = "CiText" if ci else self.rust_type(base)
                L.append(f"pub type {name} = {rust};")
                c = t.get("constraints")
                if ci:
                    body = f"ci_text(v, at, {self.constraints(c)})"
                    param = "impl Into<String>"
                elif base["kind"] == "scalar" and base["name"] == "Text":
                    body, param = f"text(v, at, {self.constraints(c)})", "impl Into<String>"
                elif base["kind"] == "scalar" and base["name"] == "Date":
                    body, param = f"day(v, at, {self.constraints(c)})", "impl Into<String>"
                elif base["kind"] == "scalar" and base["name"] == "Email":
                    body, param = f"email(v, at, {self.constraints(c)})", "impl Into<String>"
                elif base["kind"] == "scalar" and base["name"] == "Integer":
                    body, param = f"integer(v, at, {self.constraints(c)})", "i64"
                elif base["kind"] == "scalar" and base["name"] == "Decimal":
                    body, param = f"number(v, at, {self.constraints(c)})", "f64"
                else:
                    body, param = "Ok(v)", rust
                L.append(f"pub fn check_{snake(name)}(v: {param}, at: &str) -> Res<{name}> {{")
                L.append(f"    {body}")
                L.append("}")
            elif t["kind"] == "enum":
                L += self.enum(name, t["values"])
            else:
                derive = "Clone, Debug, PartialEq" + ("" if self.has_decimal(t["fields"]) else ", Eq, Hash")
                L.append(f"#[derive({derive})]")
                L.append(f"pub struct {name} {{")
                for f, spec in t["fields"].items():
                    L.append(f"    pub {field(f)}: {self.rust_type(spec['type'])},")
                L.append("}")
                L.append(f"pub fn check_{snake(name)}(v: {name}, at: &str) -> Res<{name}> {{")
                L.append(f"    Ok({name} {{")
                for f, spec in t["fields"].items():
                    checked = self.check(spec["type"], spec.get("constraints"), f"v.{field(f)}",
                                         bool(spec["type"].get("optional")), f'&format!("{{at}}.{f}")')
                    L.append(f"        {field(f)}: {checked},")
                L.append("    })")
                L.append("}")
                L.append(f"impl JsonValue for {name} {{")
                L.append("    fn to_json(&self) -> Json {")
                L.append("        Json::Obj(vec![" + ", ".join(f"({rs_str(f)}.to_string(), self.{field(f)}.to_json())" for f in t["fields"]) + "])")
                L.append("    }")
                L.append("    fn from_json(j: &Json) -> Res<Self> {")
                L.append(f"        Ok({name} {{ " + ", ".join(f"{field(f)}: JsonValue::from_json(j.get({rs_str(f)}))?" for f in t["fields"]) + " })")
                L.append("    }")
                L.append("}")
                L += self.json_sql(name)
            L.append("")
        for name, e in ir["entities"].items():
            L.append(f"// {e.get('at', 'built-in')}")
            L.append("#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]")
            L.append(f"pub struct {name}Id(pub i64);")
            L += [
                f"impl JsonValue for {name}Id {{",
                "    fn to_json(&self) -> Json {",
                "        self.0.to_json()",
                "    }",
                "    fn from_json(j: &Json) -> Res<Self> {",
                f"        i64::from_json(j).map({name}Id)",
                "    }",
                "}",
                f"impl SqlText for {name}Id {{",
                "    fn to_sql(&self) -> Option<String> {",
                "        Some(self.0.to_string())",
                "    }",
                "    fn from_sql(s: Option<String>) -> Res<Self> {",
                f"        i64::from_sql(s).map({name}Id)",
                "    }",
                "}",
                f"impl SqlList for {name}Id {{",
                "    fn list_to_sql(xs: &[Self]) -> String {",
                "        array_to_sql(&xs.iter().map(|x| x.0).collect::<Vec<_>>())",
                "    }",
                "    fn list_from_sql(s: &str) -> Res<Vec<Self>> {",
                f"        Ok(array_from_sql(s)?.into_iter().map({name}Id).collect())",
                "    }",
                "}",
            ]
            if "states" in e:
                L += self.enum(f"{name}State", e["states"]["values"])
            L.append("#[derive(Clone, Debug)]")
            L.append(f"pub struct {name} {{")
            for f, spec in e["fields"].items():
                L.append(f"    pub {field(f)}: {self.rust_type(spec['type'])},")
            if "states" in e:
                L.append(f"    pub state: {name}State,")
            L.append("}")
            L.append("")
        # Store.
        L += self.store_trait()
        L += self.memory_store()
        # Constraints.
        L.append("/// Unique constraints and invariants, at the end of every transaction: in SQL on a")
        L.append("/// store with SQL, record by record otherwise.")
        L.append("/// Only those that read an entity the transaction wrote: the others still hold.")
        L.append("pub fn check_constraints(store: &dyn Store) -> Res<()> {")
        L.append("    let written = store.written();")
        L.append("    let wrote = |reads: &[&str]| reads.iter().any(|e| written.contains(e));")
        L.append("    let _ = &wrote;")

        def guard(c: dict) -> str:
            reads = c.get("reads")
            return "true" if reads is None else f"wrote(&[{', '.join(rs_str(x) for x in reads)}])"
        for name, e in ir["entities"].items():
            row = var(e.get("row", "user"))
            env = {e.get("row", "user"): (row, False)}
            for u in e.get("unique") or []:
                error = f'return Err({self.error("conflict", rs_str("two " + name + " with the same " + ", ".join(u["fields"])), u.get("at"))});'
                L.append(f"    // {name}: unique ({', '.join(u['fields'])}){' where ' + u['where']['src'] if 'where' in u else ''}")
                sql = self.sql.unique(name, u, e.get("row", "user"))
                L.append(f"    if {guard(u)} {{")
                if sql:
                    L.append(f"    if store.sql() {{")
                    L.append(f"        if store.exists({rs_str(sql)})? {{")
                    L.append(f"            {error}")
                    L.append("        }")
                    L.append("    } else {")
                else:
                    L.append("    {")
                L.append("        let mut seen = Vec::new();")
                L.append(f"        for {row} in store.{snake(name)}_ids()? {{")
                if "where" in u:
                    L.append(f"            if !({self.ex(u['where']['ast'], env)}) {{ continue; }}")
                L.append(f"            let r = store.{snake(name)}({row})?;")
                L.append(f"            let key = ({''.join('r.' + field(f) + '.clone(), ' for f in u['fields'])});")
                L.append("            if seen.contains(&key) {")
                L.append(f"                {error}")
                L.append("            }")
                L.append("            seen.push(key);")
                L.append("        }")
                L.append("    }")
                L.append("    }")
            for iname, inv in (e.get("invariants") or {}).items():
                error = f'return Err({self.error("invalid_input", rs_str(name + " breaks " + iname), inv.get("at"))});'
                sql = self.sql.invariant(name, inv["ast"], e["row"])
                L.append(f"    // {name}: invariant {iname}")
                L.append(f"    if {guard(inv)} {{")
                if sql:
                    L.append(f"    if store.sql() && store.exists({rs_str(sql)})? {{")
                    L.append(f"        {error}")
                    L.append("    }")
                L.append(f"    {'if !store.sql() ' if sql else ''}{{")
                L.append(f"        for {row} in store.{snake(name)}_ids()? {{")
                L.append(f"            if !({self.ex(inv['ast'], env)}) {{ {error} }}")
                L.append("        }")
                L.append("    }")
                L.append("    }")
        L.append("    Ok(())")
        L.append("}")
        L.append("")
        # Events.
        for name, ev in ir["events"].items():
            L.append(f"// {ev['at']}")
            L.append("#[derive(Clone, Debug)]")
            L.append(f"pub struct {name}Event {{")
            for f, spec in ev["fields"].items():
                L.append(f"    pub {field(f)}: {self.rust_type(spec['type'])},")
            L.append("}")
        L.append("#[derive(Clone, Debug)]")
        L.append("pub enum Event {")
        for name in ir["events"]:
            L.append(f"    {name}({name}Event),")
        L.append("}")
        L.append("")
        # Logic inputs.
        for name, lg in ir["logic"].items():
            L.append(f"// {lg['at']}")
            L.append("#[derive(Clone, Debug)]")
            L.append(f"pub struct {name}Input {{")
            for p, spec in lg["input"].items():
                L.append(f"    pub {field(p)}: {self.rust_type(spec['type'])},")
            L.append("}")
        L.append("")
        # Integrations.
        for name, integ in ir["integrations"].items():
            L.append(f"// {integ['at']}")
            L.append("/// Shared by the calls that run at the same time: Send + Sync.")
            L.append(f"pub trait {name}: Send + Sync {{")
            for a, spec in integ["actions"].items():
                params = "".join(f", {var(p)}: {self.rust_type(ps['type'])}" for p, ps in spec["input"].items())
                L.append(f"    fn {a}(&self{params}) -> Result<{self.rust_type(spec['output'])}, String>;")
            L.append("}")
        L.append("")
        L.append("pub struct Integrations {")
        for name in ir["integrations"]:
            L.append(f"    pub {snake(name)}: Box<dyn {name}>,")
        L.append("}")
        L.append("")
        L.append("/// No integration is bound: every call fails, and on_failure decides.")
        L.append("pub struct Unbound;")
        for name, integ in ir["integrations"].items():
            L.append(f"impl {name} for Unbound {{")
            for a, spec in integ["actions"].items():
                params = "".join(f", _{p}: {self.rust_type(ps['type'])}" for p, ps in spec["input"].items())
                L.append(f"    fn {a}(&self{params}) -> Result<{self.rust_type(spec['output'])}, String> {{")
                L.append(f'        Err("{name}.{a} is not bound".to_string())')
                L.append("    }")
            L.append("}")
        L.append("impl Integrations {")
        L.append("    pub fn unbound() -> Self {")
        L.append("        Integrations {")
        for name in ir["integrations"]:
            L.append(f"            {snake(name)}: Box::new(Unbound),")
        L.append("        }")
        L.append("    }")
        L.append("}")
        return "\n".join(L) + "\n"

    def enum(self, name: str, values: list) -> list[str]:
        L = ["#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]", f"pub enum {name} {{"]
        for v in values:
            L.append(f"    {pascal(v)},")
        L.append("}")
        L.append(f"impl {name} {{")
        L.append("    pub fn as_str(&self) -> &'static str {")
        L.append("        match self {")
        for v in values:
            L.append(f"            {name}::{pascal(v)} => {rs_str(v)},")
        L.append("        }")
        L.append("    }")
        L.append("    pub fn parse(s: &str) -> Res<Self> {")
        L.append("        match s {")
        for v in values:
            L.append(f"            {rs_str(v)} => Ok({name}::{pascal(v)}),")
        L.append(f'            _ => Err(SpecError::new("invalid_input", format!("{{s}} is not one of {", ".join(values)}"))),')
        L.append("        }")
        L.append("    }")
        L.append("}")
        L.append("/// Ordered by name, as in the other targets and in SQL.")
        L.append(f"impl PartialOrd for {name} {{")
        L.append("    fn partial_cmp(&self, other: &Self) -> Option<std::cmp::Ordering> {")
        L.append("        Some(self.cmp(other))")
        L.append("    }")
        L.append("}")
        L.append(f"impl Ord for {name} {{")
        L.append("    fn cmp(&self, other: &Self) -> std::cmp::Ordering {")
        L.append("        self.as_str().cmp(other.as_str())")
        L.append("    }")
        L.append("}")
        L.append(f"impl JsonValue for {name} {{")
        L.append("    fn to_json(&self) -> Json {")
        L.append("        Json::Str(self.as_str().to_string())")
        L.append("    }")
        L.append("    fn from_json(j: &Json) -> Res<Self> {")
        L.append(f"        {name}::parse(&String::from_json(j)?)")
        L.append("    }")
        L.append("}")
        L += self.json_sql(name, text=True)
        return L

    def json_sql(self, name: str, text: bool = False) -> list[str]:
        """SqlText and SqlList for a type stored as JSON (or as text, for enums)."""
        to = "Some(self.as_str().to_string())" if text else "Some(self.to_json().to_string())"
        from_ = f"{name}::parse(&need(s)?)" if text else f"{name}::from_json(&Json::parse(&need(s)?)?)"
        return [
            f"impl SqlText for {name} {{",
            "    fn to_sql(&self) -> Option<String> {",
            f"        {to}",
            "    }",
            "    fn from_sql(s: Option<String>) -> Res<Self> {",
            f"        {from_}",
            "    }",
            "}",
            f"impl SqlList for {name} {{",
            "    fn list_to_sql(xs: &[Self]) -> String {",
            "        json_list_to_sql(xs)",
            "    }",
            "    fn list_from_sql(s: &str) -> Res<Vec<Self>> {",
            "        json_list_from_sql(s)",
            "    }",
            "}",
        ]

    def store_trait(self) -> list[str]:
        L = [
            "/// Where the data lives: MemoryStore, or PgStore (feature \"postgres\"). Every method",
            "/// takes &self: the stores keep their state behind a RefCell. One store serves one",
            "/// call at a time; the calls that run at the same time each have their own, from the",
            "/// Database.",
            "pub trait Store {",
            "    /// True when the store runs the SQL of reads and constraints itself.",
            "    fn sql(&self) -> bool;",
            "    /// A serializable transaction; read_only for a query, which writes nothing. A",
            "    /// store whose database gives up a transaction that ran at the same time as",
            "    /// another answers the error retry (the caller may run the call again).",
            "    fn begin(&self, read_only: bool) -> Res<()>;",
            "    fn commit(&self) -> Res<()>;",
            "    fn rollback(&self) -> Res<()>;",
            "    /// The candidates of a read (see Query).",
            "    fn select(&self, entity: &str, q: Query) -> Res<Selected>;",
            "    /// An EXISTS query: only on stores with sql.",
            "    fn exists(&self, sql: &str) -> Res<bool>;",
            "    /// A read is about to look at these records: a store on a database may load them",
            "    /// in one query, for the rest of the transaction.",
            "    fn prefetch(&self, _entity: &str, _ids: &[i64]) -> Res<()> {",
            "        Ok(())",
            "    }",
            "    /// What the current request read (a record, put, delete): for its incident.",
            "    fn reads(&self) -> &Reads;",
            "    /// The entities written since the transaction began (a deletion writes those",
            "    /// that point to the record too): the constraints to check at its end.",
            "    fn written(&self) -> BTreeSet<&'static str>;",
        ]
        for name in self.ir["entities"]:
            s_ = snake(name)
            L += [
                f"    fn {s_}(&self, id: {name}Id) -> Res<{name}>;",
                f"    fn {s_}_ids(&self) -> Res<Vec<{name}Id>>;",
                f"    fn insert_{s_}(&self, row: {name}) -> Res<{name}Id>;",
                f"    fn put_{s_}(&self, id: {name}Id, row: {name}) -> Res<()>;",
                f"    fn delete_{s_}(&self, id: {name}Id) -> Res<()>;",
            ]
        L += [
            "}",
            "",
            "/// Where each call gets its store: shared by the calls that run at the same time.",
            "/// Memory, PgStore's databases (pg.rs), or the project's own: a closure that gives a",
            "/// store, for instance on a connection from the pool the project chose.",
            "pub trait Database: Send + Sync {",
            "    fn store(&self) -> Res<Box<dyn Store>>;",
            "}",
            "",
            "impl<F: Fn() -> Res<Box<dyn Store>> + Send + Sync> Database for F {",
            "    fn store(&self) -> Res<Box<dyn Store>> {",
            "        self()",
            "    }",
            "}",
            "",
        ]
        return L

    def memory_store(self) -> list[str]:
        ir = self.ir
        L = [
            "/// The in-memory data: one counter for every id.",
            "#[derive(Clone, Debug, Default)]",
            "pub struct Tables {",
            "    next_id: i64,",
        ]
        for name in ir["entities"]:
            L.append(f"    {snake(name)}: BTreeMap<i64, {name}>,")
        L += ["}", "", "impl Tables {"]
        for name in ir["entities"]:
            s_ = snake(name)
            L += [
                f"    fn delete_{s_}(&mut self, id: {name}Id) -> Res<()> {{",
                f"        if !self.{s_}.contains_key(&id.0) {{",
                "            return Ok(());",
                "        }",
            ]
            for other, oe in ir["entities"].items():
                for f, spec in oe["fields"].items():
                    t = spec["type"]
                    os_ = snake(other)
                    if t["kind"] == "list" and t["of"].get("name") == name:
                        L.append(f"        for row in self.{os_}.values_mut() {{")
                        L.append(f"            row.{field(f)}.retain(|x| *x != id);")
                        L.append("        }")
                    elif t["kind"] == "entity" and t["name"] == name:
                        target = "Some(id)" if t.get("optional") else "id"
                        rule = spec.get("on_delete", "restrict")
                        L.append(f"        let hits: Vec<i64> = self.{os_}.iter().filter(|(_, r)| r.{field(f)} == {target}).map(|(k, _)| *k).collect();")
                        if rule == "cascade":
                            L.append("        for k in hits {")
                            L.append(f"            self.delete_{os_}({other}Id(k))?;")
                            L.append("        }")
                        elif rule == "clear":
                            L.append("        for k in hits {")
                            L.append(f"            if let Some(r) = self.{os_}.get_mut(&k) {{ r.{field(f)} = None; }}")
                            L.append("        }")
                        else:
                            L.append("        if !hits.is_empty() {")
                            L.append(f'            return Err(SpecError::rule("restricted", format!("{other} still points to {name}#{{}}", id.0), {rs_str(spec["at"])}));')
                            L.append("        }")
            L += [
                f"        self.{s_}.remove(&id.0);",
                "        Ok(())",
                "    }",
            ]
        L += [
            "}",
            "",
            "/// Data in memory, shared by the stores it gives (Database): what the examples run on",
            "/// by default. A transaction that writes works on a copy and waits for the one",
            "/// before it to end (one at a time, so serializable); a read-only one reads a copy",
            "/// of what was committed when it began.",
            "#[derive(Clone, Debug, Default)]",
            "pub struct Memory(Arc<Shared>);",
            "",
            "#[derive(Debug, Default)]",
            "struct Shared {",
            "    data: Mutex<Tables>,",
            "    writing: Mutex<bool>,",
            "    done: Condvar,",
            "}",
            "",
            "fn locked<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {",
            "    m.lock().unwrap_or_else(|e| e.into_inner())",
            "}",
            "",
            "impl Memory {",
            "    fn take_turn(&self) {",
            "        let mut busy = locked(&self.0.writing);",
            "        while *busy {",
            "            busy = self.0.done.wait(busy).unwrap_or_else(|e| e.into_inner());",
            "        }",
            "        *busy = true;",
            "    }",
            "    fn end_turn(&self) {",
            "        *locked(&self.0.writing) = false;",
            "        self.0.done.notify_one();",
            "    }",
            "}",
            "",
            "impl Database for Memory {",
            "    fn store(&self) -> Res<Box<dyn Store>> {",
            "        Ok(Box::new(MemoryStore::on(self)))",
            "    }",
            "}",
            "",
            "/// A store on Memory: on its own Memory by default.",
            "#[derive(Debug, Default)]",
            "pub struct MemoryStore {",
            "    memory: Memory,",
            "    /// the copy the transaction works on",
            "    local: RefCell<Option<Tables>>,",
            "    /// the transaction writes: it holds the turn",
            "    writes: Cell<bool>,",
            "    written: RefCell<BTreeSet<&'static str>>,",
            "    reads: Reads,",
            "}",
            "",
            "impl MemoryStore {",
            "    pub fn on(memory: &Memory) -> MemoryStore {",
            "        MemoryStore { memory: memory.clone(), local: RefCell::new(None), writes: Cell::new(false), written: RefCell::default(), reads: Reads::default() }",
            "    }",
            "    /// The data: the transaction's copy, or (outside one, as a test's given) the shared data.",
            "    fn read<R>(&self, f: impl FnOnce(&Tables) -> R) -> R {",
            "        match self.local.borrow().as_ref() {",
            "            Some(t) => f(t),",
            "            None => f(&locked(&self.memory.0.data)),",
            "        }",
            "    }",
            "    fn write<R>(&self, f: impl FnOnce(&mut Tables) -> R) -> R {",
            "        match self.local.borrow_mut().as_mut() {",
            "            Some(t) => f(t),",
            "            None => f(&mut locked(&self.memory.0.data)),",
            "        }",
            "    }",
            "    fn end(&self) {",
            "        *self.local.borrow_mut() = None;",
            "        if self.writes.replace(false) {",
            "            self.memory.end_turn();",
            "        }",
            "    }",
            "}",
            "",
            "impl Drop for MemoryStore {",
            "    fn drop(&mut self) {",
            "        self.end();",
            "    }",
            "}",
            "",
            "fn not_found(entity: &str, id: i64) -> SpecError {",
            '    SpecError::new("not_found", format!("{entity}#{id} does not exist"))',
            "}",
            "",
            "impl Store for MemoryStore {",
            "    fn sql(&self) -> bool {",
            "        false",
            "    }",
            "    fn begin(&self, read_only: bool) -> Res<()> {",
            "        self.end();",
            "        self.written.borrow_mut().clear();",
            "        if !read_only {",
            "            self.memory.take_turn();",
            "            self.writes.set(true);",
            "        }",
            "        *self.local.borrow_mut() = Some(locked(&self.memory.0.data).clone());",
            "        Ok(())",
            "    }",
            "    fn commit(&self) -> Res<()> {",
            "        if self.writes.get() {",
            "            if let Some(t) = self.local.borrow_mut().take() {",
            "                *locked(&self.memory.0.data) = t;",
            "            }",
            "        }",
            "        self.end();",
            "        Ok(())",
            "    }",
            "    fn rollback(&self) -> Res<()> {",
            "        self.end();",
            "        Ok(())",
            "    }",
            "    fn select(&self, entity: &str, _q: Query) -> Res<Selected> {",
            "        let ids = self.read(|t| match entity {",
        ]
        for name in ir["entities"]:
            L.append(f"            {rs_str(name)} => Ok(t.{snake(name)}.keys().copied().collect()),")
        L += [
            '            _ => Err(SpecError::new("internal", format!("unknown entity {entity}"))),',
            "        })?;",
            "        Ok(Selected { ids, applied: false })",
            "    }",
            "    fn exists(&self, _sql: &str) -> Res<bool> {",
            '        Err(SpecError::new("internal", "the memory store runs no SQL"))',
            "    }",
            "    fn reads(&self) -> &Reads {",
            "        &self.reads",
            "    }",
            "    fn written(&self) -> BTreeSet<&'static str> {",
            "        self.written.borrow().clone()",
            "    }",
        ]
        deletes = deleting_writes(ir)
        for name in ir["entities"]:
            s_ = snake(name)
            L += [
                f"    fn {s_}(&self, id: {name}Id) -> Res<{name}> {{",
                f"        let row = self.read(|t| t.{s_}.get(&id.0).cloned()).ok_or_else(|| not_found({rs_str(name)}, id.0))?;",
                f"        self.reads.note({rs_str(name)}, id.0);",
                "        Ok(row)",
                "    }",
                f"    fn {s_}_ids(&self) -> Res<Vec<{name}Id>> {{",
                f"        Ok(self.read(|t| t.{s_}.keys().map(|k| {name}Id(*k)).collect()))",
                "    }",
                f"    fn insert_{s_}(&self, row: {name}) -> Res<{name}Id> {{",
                f"        self.written.borrow_mut().insert({rs_str(name)});",
                "        self.write(|t| {",
                *([f"            let id = random_id(|id| t.{s_}.contains_key(&id));  // D40"]
                  if ir["entities"][name].get("unlinkable") else
                  ["            t.next_id += 1;", "            let id = t.next_id;"]),
                f"            t.{s_}.insert(id, row);",
                f"            Ok({name}Id(id))",
                "        })",
                "    }",
                f"    fn put_{s_}(&self, id: {name}Id, row: {name}) -> Res<()> {{",
                f"        self.written.borrow_mut().insert({rs_str(name)});",
                f"        self.write(|t| match t.{s_}.get_mut(&id.0) {{",
                "            Some(r) => {",
                "                *r = row;",
                "                Ok(())",
                "            }",
                f"            None => Err(not_found({rs_str(name)}, id.0)),",
                "        })?;",
                f"        self.reads.note({rs_str(name)}, id.0);",
                "        Ok(())",
                "    }",
                f"    fn delete_{s_}(&self, id: {name}Id) -> Res<()> {{",
                f"        if self.read(|t| t.{s_}.contains_key(&id.0)) {{",
                f"            self.reads.note({rs_str(name)}, id.0);",
                f"            self.written.borrow_mut().extend([{', '.join(rs_str(x) for x in deletes[name])}]);",
                "        }",
                f"        self.write(|t| t.delete_{s_}(id))",
                "    }",
            ]
        L += ["}", ""]
        return L

    def pg_store(self) -> str:
        ir = self.ir
        L = [
            f"// @generated by sic ({PACK}, postgres@0.1) from the IR. Do not edit: change the spec.",
            "//! The Postgres store. Values travel as text: see SqlText in runtime.rs.",
            "#![allow(clippy::all)]",
            "use std::cell::{Cell, RefCell};",
            "use std::collections::{BTreeSet, HashMap};",
            "use std::ops::{Deref, DerefMut};",
            "use std::sync::atomic::{AtomicUsize, Ordering};",
            "use std::sync::{Arc, Mutex};",
            "",
            "use postgres::error::SqlState;",
            "use postgres::types::ToSql;",
            "use postgres::{Client, NoTls};",
            "",
            "use crate::model::*;",
            "use crate::runtime::*;",
            "",
            "/// schema.sql, applied by PgStore::scratch and Scratch.",
            'pub const SCHEMA: &str = include_str!("../schema.sql");',
            "",
            "static SCRATCH: AtomicUsize = AtomicUsize::new(0);",
            "",
            "/// A connection the store works on: a postgres::Client, or one lent by the project's",
            "/// pool (r2d2_postgres's PooledConnection, for instance), which goes back to it when",
            "/// the store is dropped.",
            "pub trait Connection: DerefMut<Target = Client> {}",
            "impl<T: DerefMut<Target = Client>> Connection for T {}",
            "",
            "struct Own(Client);",
            "impl Deref for Own {",
            "    type Target = Client;",
            "    fn deref(&self) -> &Client {",
            "        &self.0",
            "    }",
            "}",
            "impl DerefMut for Own {",
            "    fn deref_mut(&mut self) -> &mut Client {",
            "        &mut self.0",
            "    }",
            "}",
            "",
            "/// One connection: one transaction at a time, for one call. The calls that run at the",
            "/// same time each have their own (Database).",
            "pub struct PgStore {",
            "    client: RefCell<Box<dyn Connection>>,",
            "    scratch: Option<String>,",
            "    /// a transaction is open: dropped like that, the store rolls it back",
            "    open: Cell<bool>,",
            "    written: RefCell<BTreeSet<&'static str>>,",
            "    /// the rows the transaction has read: a record read again is not asked again",
            "    cache: RefCell<Rows>,",
            "    reads: Reads,",
            "}",
            "",
            "#[derive(Default)]",
            "struct Rows {",
            *[f"    {snake(n)}: HashMap<i64, {n}>," for n in self.ir["entities"]],
            "}",
            "",
            "/// The field a foreign key of schema.sql comes from, and its entity: a refused deletion",
            "/// names the key.",
            "fn foreign_key(name: &str) -> Option<(&'static str, &'static str)> {",
            "    match name {",
            *[f"        {rs_str(postgres.fkey(t['name'], c['name']))} => Some(({rs_str(ir['entities'][t['entity']]['fields'][c['name']]['at'])}, {rs_str(t['entity'])})),"
              for t in self.sql.tables() for c in t["columns"]
              if c["storage"] == "id" and ir["entities"][t["entity"]]["fields"].get(c["name"], {}).get("at")],
            "        _ => None,",
            "    }",
            "}",
            "",
            "fn db(e: postgres::Error) -> SpecError {",
            "    // the database's own message: postgres::Error shows only \"db error\"",
            '    let message = e.as_db_error().map(|d| d.to_string()).unwrap_or_else(|| e.to_string());',
            "    // a time past the range of years 1 to 9999, refused by the query itself",
            '    if let Some(i) = message.find("sic-out-of-range ") {',
            '        let at = message[i + "sic-out-of-range ".len()..].split_whitespace().next().unwrap_or("");',
            '        return SpecError::rule("invalid_input", "a time out of the range of years 1 to 9999", at);',
            "    }",
            "    // the database gave up the transaction for one that ran at the same time",
            "    if matches!(e.code(), Some(c) if *c == SqlState::T_R_SERIALIZATION_FAILURE || *c == SqlState::T_R_DEADLOCK_DETECTED) {",
            '        return SpecError::new("retry", "given up for a transaction that ran at the same time").caused(message);',
            "    }",
            '    SpecError::new("internal", "the database failed").caused(message)',
            "}",
            "",
            "fn new_schema(client: &mut Client) -> Res<String> {",
            "    let nanos = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_nanos()).unwrap_or(0);",
            '    let schema = format!("sic_{}_{}_{}", std::process::id(), nanos, SCRATCH.fetch_add(1, Ordering::SeqCst));',
            '    client.batch_execute(&format!("CREATE SCHEMA \\"{schema}\\"; SET search_path TO \\"{schema}\\";")).map_err(db)?;',
            "    client.batch_execute(SCHEMA).map_err(db)?;",
            "    Ok(schema)",
            "}",
            "",
            "impl PgStore {",
            "    /// A new connection, without TLS, to a database where schema.sql has already been",
            "    /// applied.",
            "    pub fn connect(url: &str) -> Res<PgStore> {",
            "        Ok(PgStore::from_client(Client::connect(url, NoTls).map_err(db)?))",
            "    }",
            "",
            "    /// On a client the project connected (with the TLS connector, the settings it chose).",
            "    pub fn from_client(client: Client) -> PgStore {",
            "        PgStore::lent(Own(client))",
            "    }",
            "",
            "    /// On a connection from the project's pool: it goes back when the store is dropped.",
            "    pub fn lent(connection: impl Connection + 'static) -> PgStore {",
            "        PgStore { client: RefCell::new(Box::new(connection)), scratch: None, open: Cell::new(false), written: RefCell::default(), cache: RefCell::default(), reads: Reads::default() }",
            "    }",
            "",
            "    /// A new schema with schema.sql applied, dropped with the store: one per test.",
            "    pub fn scratch(url: &str) -> Res<PgStore> {",
            "        let mut client = Client::connect(url, NoTls).map_err(db)?;",
            "        let schema = new_schema(&mut client)?;",
            "        let mut store = PgStore::from_client(client);",
            "        store.scratch = Some(schema);",
            "        Ok(store)",
            "    }",
            "",
            "    fn rows(&self, sql: &str, params: &[Option<String>]) -> Res<Vec<postgres::Row>> {",
            "        let refs: Vec<&(dyn ToSql + Sync)> = params.iter().map(|p| p as &(dyn ToSql + Sync)).collect();",
            "        self.client.borrow_mut().query(sql, &refs).map_err(db)",
            "    }",
            "",
            "    fn execute(&self, sql: &str, params: &[Option<String>]) -> Res<u64> {",
            "        let refs: Vec<&(dyn ToSql + Sync)> = params.iter().map(|p| p as &(dyn ToSql + Sync)).collect();",
            "        self.client.borrow_mut().execute(sql, &refs).map_err(|e| {",
            "            if e.code() == Some(&postgres::error::SqlState::FOREIGN_KEY_VIOLATION) {",
            "                // the detail is the entity that still points to the record (see delete_*)",
            '                let key = e.as_db_error().and_then(|d| d.constraint()).and_then(foreign_key);',
            '                let mut r = SpecError::new("restricted", key.map_or("a record", |(_, entity)| entity)).caused(e.to_string());',
            "                r.at = key.map(|(at, _)| at.to_string());",
            "                r",
            "            } else {",
            "                db(e)",
            "            }",
            "        })",
            "    }",
            "",
            "    fn ids(&self, sql: &str) -> Res<Vec<i64>> {",
            "        Ok(self.rows(sql, &[])?.iter().map(|r| r.get::<_, i64>(0)).collect())",
            "    }",
            "}",
            "",
            "impl Drop for PgStore {",
            "    fn drop(&mut self) {",
            "        let client = self.client.get_mut();",
            "        if self.open.get() {",
            '            let _ = client.batch_execute("ROLLBACK");',
            "        }",
            "        if let Some(schema) = &self.scratch {",
            '            let _ = client.batch_execute(&format!("DROP SCHEMA \\"{schema}\\" CASCADE"));',
            "        }",
            "    }",
            "}",
            "",
            "/// A new schema with schema.sql applied, for the driver: its stores connect to it,",
            "/// and their connections are kept for the next ones. Dropped with the last of them.",
            "#[derive(Clone)]",
            "pub struct Scratch(Arc<Schema>);",
            "",
            "struct Schema {",
            "    url: String,",
            "    name: String,",
            "    free: Mutex<Vec<Client>>,",
            "}",
            "",
            "impl Drop for Schema {",
            "    fn drop(&mut self) {",
            "        let free = self.free.get_mut().map(std::mem::take).unwrap_or_default();",
            "        let client = free.into_iter().next().map(Ok).unwrap_or_else(|| Client::connect(&self.url, NoTls));",
            "        if let Ok(mut c) = client {",
            '            let _ = c.batch_execute(&format!("DROP SCHEMA \\"{}\\" CASCADE", self.name));',
            "        }",
            "    }",
            "}",
            "",
            "/// A connection of a Scratch, back to it when the store is dropped.",
            "struct Kept(Option<Client>, Arc<Schema>);",
            "impl Deref for Kept {",
            "    type Target = Client;",
            "    fn deref(&self) -> &Client {",
            '        self.0.as_ref().expect("a connection")',
            "    }",
            "}",
            "impl DerefMut for Kept {",
            "    fn deref_mut(&mut self) -> &mut Client {",
            '        self.0.as_mut().expect("a connection")',
            "    }",
            "}",
            "impl Drop for Kept {",
            "    fn drop(&mut self) {",
            "        if let Some(c) = self.0.take().filter(|c| !c.is_closed()) {",
            "            if let Ok(mut free) = self.1.free.lock() {",
            "                free.push(c);",
            "            }",
            "        }",
            "    }",
            "}",
            "",
            "impl Scratch {",
            "    pub fn new(url: &str) -> Res<Scratch> {",
            "        let mut client = Client::connect(url, NoTls).map_err(db)?;",
            "        let name = new_schema(&mut client)?;",
            "        Ok(Scratch(Arc::new(Schema { url: url.to_string(), name, free: Mutex::new(vec![client]) })))",
            "    }",
            "}",
            "",
            "impl Database for Scratch {",
            "    fn store(&self) -> Res<Box<dyn Store>> {",
            "        let kept = self.0.free.lock().ok().and_then(|mut f| f.pop());",
            "        let client = match kept {",
            "            Some(c) => c,",
            "            None => {",
            "                let mut c = Client::connect(&self.0.url, NoTls).map_err(db)?;",
            '                c.batch_execute(&format!("SET search_path TO \\"{}\\"", self.0.name)).map_err(db)?;',
            "                c",
            "            }",
            "        };",
            "        Ok(Box::new(PgStore::lent(Kept(Some(client), self.0.clone()))))",
            "    }",
            "}",
            "",
            "impl Store for PgStore {",
            "    fn sql(&self) -> bool {",
            "        true",
            "    }",
            "    fn begin(&self, read_only: bool) -> Res<()> {",
            '        let sql = if read_only { "BEGIN ISOLATION LEVEL SERIALIZABLE READ ONLY" } else { "BEGIN ISOLATION LEVEL SERIALIZABLE" };',
            "        self.client.borrow_mut().batch_execute(sql).map_err(db)?;",
            "        self.open.set(true);",
            "        self.written.borrow_mut().clear();",
            "        *self.cache.borrow_mut() = Rows::default();",
            "        Ok(())",
            "    }",
            "    fn commit(&self) -> Res<()> {",
            "        self.open.set(false);",
            "        *self.cache.borrow_mut() = Rows::default();",
            '        self.client.borrow_mut().batch_execute("COMMIT").map_err(db)',
            "    }",
            "    fn rollback(&self) -> Res<()> {",
            "        self.open.set(false);",
            "        *self.cache.borrow_mut() = Rows::default();",
            '        self.client.borrow_mut().batch_execute("ROLLBACK").map_err(db)',
            "    }",
            "    fn select(&self, entity: &str, q: Query) -> Res<Selected> {",
            "        match q.params {",
            "            Some(params) => {",
            "                let ids = self.rows(q.sql, &params)?.iter().map(|r| r.get::<_, i64>(0)).collect();",
            "                Ok(Selected { ids, applied: true })",
            "            }",
            "            None => {",
            "                let all = match entity {",
        ]
        for name in ir["entities"]:
            L.append(f"                    {rs_str(name)} => {rs_str(self.sql.all_ids(name))},")
        L += [
            '                    _ => return Err(SpecError::new("internal", format!("unknown entity {entity}"))),',
            "                };",
            "                Ok(Selected { ids: self.ids(all)?, applied: false })",
            "            }",
            "        }",
            "    }",
            "    fn exists(&self, sql: &str) -> Res<bool> {",
            "        Ok(self.rows(sql, &[])?.first().map(|r| r.get::<_, bool>(0)).unwrap_or(false))",
            "    }",
            "    fn prefetch(&self, entity: &str, ids: &[i64]) -> Res<()> {",
            "        if !self.open.get() {",
            "            return Ok(());",
            "        }",
            "        match entity {",
            *[f"            {rs_str(n)} => self.prefetch_{snake(n)}(ids)," for n in self.ir["entities"]],
            "            _ => Ok(()),",
            "        }",
            "    }",
            "    fn reads(&self) -> &Reads {",
            "        &self.reads",
            "    }",
            "    fn written(&self) -> BTreeSet<&'static str> {",
            "        self.written.borrow().clone()",
            "    }",
        ]
        cast_in = postgres.CAST_IN
        deletes = deleting_writes(ir)
        for name in ir["entities"]:
            s_ = snake(name)
            table = postgres.q(postgres.snake(name))
            cols = self.sql.columns(name)
            select = ", ".join(postgres.as_text(c, kind) for c, kind, _ in cols)
            names = ", ".join(postgres.q(c) for c, _, _ in cols)
            values = ", ".join(cast_in[kind].format(f"${i + 1}") for i, (_, kind, _) in enumerate(cols))
            sets = ", ".join(f"{postgres.q(c)} = {cast_in[kind].format(f'${i + 2}')}" for i, (c, kind, _) in enumerate(cols))
            args = ", ".join(f"SqlText::to_sql(&row.{field(c)})" for c, _, _ in cols)
            build = ", ".join(f"{field(c)}: SqlText::from_sql(r.get({i}))?" for i, (c, _, _) in enumerate(cols))
            L += [
                f"    fn {s_}(&self, id: {name}Id) -> Res<{name}> {{",
                f"        if let Some(row) = self.cache.borrow().{s_}.get(&id.0) {{",
                f"            self.reads.note({rs_str(name)}, id.0);",
                "            return Ok(row.clone());",
                "        }",
                f"        let rows = self.rows({rs_str(f'SELECT {select} FROM {table} WHERE {chr(34)}id{chr(34)} = $1::text::bigint')}, &[SqlText::to_sql(&id)])?;",
                f'        let r = rows.first().ok_or_else(|| SpecError::new("not_found", format!("{name}#{{}} does not exist", id.0)))?;',
                f"        self.reads.note({rs_str(name)}, id.0);",
                f"        let row = {name} {{ {build} }};",
                "        if self.open.get() {",
                f"            self.cache.borrow_mut().{s_}.insert(id.0, row.clone());",
                "        }",
                "        Ok(row)",
                "    }",
                f"    fn {s_}_ids(&self) -> Res<Vec<{name}Id>> {{",
                f"        Ok(self.ids({rs_str(self.sql.all_ids(name))})?.into_iter().map({name}Id).collect())",
                "    }",
                f"    fn insert_{s_}(&self, row: {name}) -> Res<{name}Id> {{",
                f"        self.written.borrow_mut().insert({rs_str(name)});",
                f"        let rows = self.rows({rs_str(f'INSERT INTO {table} ({names}) VALUES ({values}) RETURNING {chr(34)}id{chr(34)}')}, &[{args}])?;",
                f"        Ok({name}Id(rows[0].get::<_, i64>(0)))",
                "    }",
                f"    fn put_{s_}(&self, id: {name}Id, row: {name}) -> Res<()> {{",
                f"        self.written.borrow_mut().insert({rs_str(name)});",
                f"        self.cache.borrow_mut().{s_}.remove(&id.0);",
                f"        let n = self.execute({rs_str(f'UPDATE {table} SET {sets} WHERE {chr(34)}id{chr(34)} = $1::text::bigint')}, &[SqlText::to_sql(&id), {args}])?;",
                "        if n == 0 {",
                f'            return Err(SpecError::new("not_found", format!("{name}#{{}} does not exist", id.0)));',
                "        }",
                f"        self.reads.note({rs_str(name)}, id.0);",
                "        Ok(())",
                "    }",
                f"    fn delete_{s_}(&self, id: {name}Id) -> Res<()> {{",
                "        // the deletion changes other rows too (cascade, clear, the lists): read them again",
                "        *self.cache.borrow_mut() = Rows::default();",
                f"        let done = self.execute({rs_str(f'DELETE FROM {table} WHERE {chr(34)}id{chr(34)} = $1::text::bigint')}, &[SqlText::to_sql(&id)]);",
                '        let done = done.map_err(|e| if e.code == "restricted" { SpecError { detail: format!("{} still points to ' + name + '#{}", e.detail, id.0), ..e } } else { e });',
                "        if done? > 0 {",
                f"            self.reads.note({rs_str(name)}, id.0);",
                f"            self.written.borrow_mut().extend([{', '.join(rs_str(x) for x in deletes[name])}]);",
                "        }",
                "        Ok(())",
                "    }",
            ]
        L += ["}", ""]
        # the rows of several records in one query (Store::prefetch)
        L += ["impl PgStore {"]
        for name in ir["entities"]:
            s_ = snake(name)
            table = postgres.q(postgres.snake(name))
            cols = self.sql.columns(name)
            select = ", ".join(postgres.as_text(c, kind) for c, kind, _ in cols)
            build = ", ".join(f"{field(c)}: SqlText::from_sql(r.get({i + 1}))?" for i, (c, _, _) in enumerate(cols))
            sql = f'SELECT {chr(34)}id{chr(34)}, {select} FROM {table} WHERE {chr(34)}id{chr(34)} = ANY($1::text::bigint[])'
            L += [
                f"    fn prefetch_{s_}(&self, ids: &[i64]) -> Res<()> {{",
                f"        let missing: Vec<String> = {{ let c = self.cache.borrow(); ids.iter().filter(|id| !c.{s_}.contains_key(id)).map(|id| id.to_string()).collect() }};",
                "        for chunk in missing.chunks(1000) {",
                '            let list = Some(format!("{{{}}}", chunk.join(",")));',
                f"            for r in self.rows({rs_str(sql)}, &[list])? {{",
                f"                let row = {name} {{ {build} }};",
                f"                self.cache.borrow_mut().{s_}.insert(r.get::<_, i64>(0), row);",
                "            }",
                "        }",
                "        Ok(())",
                "    }",
            ]
        L += ["}", ""]
        return "\n".join(L)

    def date_fn(self) -> list[str]:
        if not uses_date(self.ir):
            return []
        zone = self.ir["project"].get("timezone") or "UTC"
        return [
            "/// The project's time zone, from the host's database (or jiff's bundled one where",
            "/// the host has none): calls::start fails without it, before any call.",
            "pub fn time_zone() -> Result<jiff::tz::TimeZone, String> {",
            "    static ZONE: std::sync::OnceLock<Result<jiff::tz::TimeZone, String>> = std::sync::OnceLock::new();",
            f"    ZONE.get_or_init(|| jiff::tz::TimeZone::get({rs_str(zone)}).map_err(|e| format!(\"the time zone {zone}: {{e}}\"))).clone()",
            "}",
            "",
            "/// date(t) of the spec: the day of an instant in the project's time zone.",
            "pub fn date_of(t: Timestamp) -> String {",
            '    let at = jiff::Timestamp::from_millisecond(t.0).expect("an instant in range");',
            '    let zone = time_zone().expect("the project\'s time zone (calls::start checks it)");',
            "    at.to_zoned(zone).date().to_string()",
            "}",
            "",
        ]

    def app(self) -> str:
        ir = self.ir
        self.S = "app.store"
        L = [
            f"// @generated by sic ({PACK}) from the IR. Do not edit: change the spec.",
            "#![allow(unused_variables, unused_mut, unused_imports, unused_parens, unreachable_code, clippy::all)]",
            "use std::sync::Arc;",
            "use crate::model::*;",
            "use crate::runtime::*;",
            "",
            "pub struct Ctx {",
            "    pub me: Option<UserId>,",
            "    pub now: Timestamp,",
            "}",
            "",
            *self.date_fn(),
            "/// A reaction that failed after its operation's commit: the operation stands, the",
            "/// service makes an incident of it.",
            "#[derive(Debug)]",
            "pub struct Failed {",
            "    pub reaction: &'static str,",
            "    pub error: SpecError,",
            "    /// what the reaction panicked with, if it did",
            "    pub panic: Option<String>,",
            "}",
            "",
            "/// The application for one call (or one test): its store, the integrations.",
            "pub struct App {",
            "    pub store: Box<dyn Store>,",
            "    pub integrations: Arc<Integrations>,",
            "    /// the reactions that failed unexpectedly during the call",
            "    pub failed: Vec<Failed>,",
            "    /// the reactions wait in deferred instead of running after each commit: the",
            "    /// service hands them to the project's dispatch",
            "    pub defer: bool,",
            "    /// the events of each transaction that committed, with its time, when defer",
            "    pub deferred: Vec<(Vec<Event>, Timestamp)>,",
            "}",
            "",
            "impl App {",
            "    /// The memory store, no integration bound.",
            "    pub fn new() -> Self {",
            "        App::with(Box::new(MemoryStore::default()), Integrations::unbound())",
            "    }",
            "    pub fn with(store: Box<dyn Store>, integrations: impl Into<Arc<Integrations>>) -> Self {",
            "        App { store, integrations: integrations.into(), failed: Vec::new(), defer: false, deferred: Vec::new() }",
            "    }",
            "    /// Runs f in a transaction; constraints at the end; reactions after commit.",
            "    pub fn transaction<T>(&mut self, now: Timestamp, f: impl FnOnce(&mut App, &mut Vec<Event>) -> Res<T>) -> Res<T> {",
            "        self.run(now, false, f)",
            "    }",
            "    /// Runs f in a read-only transaction: a query, a permission, the records of a dump.",
            "    pub fn reading<T>(&mut self, now: Timestamp, f: impl FnOnce(&mut App, &mut Vec<Event>) -> Res<T>) -> Res<T> {",
            "        self.run(now, true, f)",
            "    }",
            "    fn run<T>(&mut self, now: Timestamp, read_only: bool, f: impl FnOnce(&mut App, &mut Vec<Event>) -> Res<T>) -> Res<T> {",
            "        self.store.begin(read_only)?;",
            "        let mut events = Vec::new();",
            "        let result = f(self, &mut events).and_then(|v| if read_only { Ok(v) } else { check_constraints(&*self.store).map(|_| v) });",
            "        match result {",
            "            Err(e) => {",
            "                let _ = self.store.rollback();",
            "                Err(e)",
            "            }",
            "            Ok(v) => {",
            "                self.store.commit()?;",
            "                if self.defer {",
            "                    if !events.is_empty() {",
            "                        self.deferred.push((events, now));",
            "                    }",
            "                } else {",
            "                    self.react_all(events, now);",
            "                }",
            "                Ok(v)",
            "            }",
            "        }",
            "    }",
            "    /// Runs f in a transaction as a unit of the spec: its span, its duration, its log",
            "    /// record if it fails (observe.rs). A query's is read-only.",
            "    pub fn unit<T>(&mut self, ctx: &Ctx, unit: &crate::observe::Unit, f: impl FnOnce(&mut App, &mut Vec<Event>) -> Res<T>) -> Res<T> {",
            '        let read_only = unit.kind == "query";',
            "        crate::observe::run(unit, ctx.me.map(|u| u.0), || self.run(ctx.now, read_only, f))",
            "    }",
            "    /// One reaction: its errors leave the operation alone; an unexpected one, or a panic,",
            "    /// is kept in failed for the incident.",
            "    fn reaction(&mut self, name: &'static str, f: impl FnOnce(&mut App) -> Res<()>) {",
            "        let done = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| f(&mut *self)));",
            "        let (error, panic) = match done {",
            '            Ok(Err(e)) if e.code == "internal" => (e, None),',
            "            Ok(_) => return,",
            "            Err(p) => {",
            "                // the reaction's transaction did not end: undo what it wrote",
            "                let _ = self.store.rollback();",
            "                let step = crate::observe::current_step();",
            '                let mut e = SpecError::new("internal", "panicked");',
            "                e.at = (!step.is_empty()).then(|| step.to_string());",
            "                (e, Some(crate::runtime::panic_text(&*p)))",
            "            }",
            "        };",
            "        self.failed.push(Failed { reaction: name, error, panic });",
            "    }",
            "    /// The reactions to these events, in their order, each in its own transaction.",
            "    pub fn react_all(&mut self, events: Vec<Event>, now: Timestamp) {",
            "        for e in events {",
            "            self.react(e, now);",
            "        }",
            "    }",
            "    fn react(&mut self, event: Event, now: Timestamp) {",
            "        let ctx = Ctx { me: None, now };",
            "        match event {",
        ]
        for ev in ir["events"]:
            L.append(f"            Event::{ev}(e) => {{")
            for name, r in ir["reactions"].items():
                if r["on_event"] == ev:
                    L.append(f"                self.reaction({rs_str(name)}, |app| {snake(name)}(app, &ctx, &e));")
            L.append("            }")
        L += ["        }", "    }", "}", ""]
        base_env = {"me": ("ctx.me", True), "now": ("ctx.now", False)}
        # Rules.
        for name, r in ir["rules"].items():
            params = "".join(f", {var(p)}: {self.rust_type(s['type'])}" for p, s in r["params"].items())
            env = {**base_env, **{p: (var(p), bool(s["type"].get("optional"))) for p, s in r["params"].items()}}
            L.append(f"// {r['at']}: rule {name}")
            L.append(f"pub fn rule_{name}(app: &App, ctx: &Ctx{params}) -> Res<bool> {{")
            L.append(f"    Ok({self.ex(r['expr']['ast'], env)})")
            L.append("}")
            L.append("")
        # Logic.
        for name, lg in ir["logic"].items():
            params = "".join(f", {var(p)}: {self.rust_type(s['type'])}" for p, s in lg["input"].items())
            L.append(f"// {lg['at']}: logic {name}; the body comes from the lockfile")
            L.append(f"pub fn {snake(name)}(app: &App, ctx: &Ctx{params}) -> Res<{self.rust_type(lg['output'])}> {{")
            L.append(f"    let input = {name}Input {{")
            for p, s in lg["input"].items():
                L.append(f"        {field(p)}: {self.located(s, self.check(s['type'], s.get('constraints'), var(p), bool(s['type'].get('optional')), rs_str('input.' + p), raw=True))},")
            L.append("    };")
            env = {"input": ("input", False)}
            for rname, e in lg["requires"].items():
                L.append(f"    if !({self.ex(e['ast'], env)}) {{")
                L.append(f"        return Err(SpecError::rule(\"invalid_input\", {rs_str(name + ': requires ' + rname)}, {rs_str(e['at'])}));")
                L.append("    }")
            # a fragment that panics is a bug of the generated code too: the error names the
            # logic's line (the panic hook has printed where it happened)
            L.append(f"    let output = match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| crate::logic::{snake(name)}::implementation(&*app.store, input.clone()))) {{")
            L.append("        Ok(result) => result?,")
            L.append(f"        Err(p) => return Err(SpecError::rule(\"internal\", \"{name} failed\", {rs_str(lg['at'])}).caused(crate::runtime::panic_text(&*p))),")
            L.append("    };")
            # the guarantees, checked on every result: a fragment that breaks one is a bug of
            # the generated code, with the guarantee's line (docs/autofix.md)
            genv = {"input": ("input", False), "output": ("output", False)}
            for gname, g in lg["guarantees"].items():
                L.append(f"    if !({self.ex(g['ast'], genv)}) {{")
                L.append(f"        return Err(SpecError::rule(\"internal\", {rs_str(name + ' broke its guarantee ' + gname)}, {rs_str(g['at'])}));")
                L.append("    }")
            L.append("    Ok(output)")
            L.append("}")
            L.append("")
        # Transitions.
        for ename, e in ir["entities"].items():
            for tname, t in ((e.get("states") or {}).get("transitions") or {}).items():
                row = var(e["row"])
                env = {**base_env, e["row"]: (row, False)}
                fields = e["fields"]
                L.append(f"// {e['at']}: transition {ename}.{tname}")
                L.append(f"pub fn {snake(ename)}_{tname}(app: &mut App, ctx: &Ctx, {row}: {ename}Id) -> Res<()> {{")
                L.append(f"    let current = app.store.{snake(ename)}({row})?.state;")
                froms = " | ".join(f"{ename}State::{pascal(x)}" for x in t["from"])
                L.append(f"    if !matches!(current, {froms}) {{")
                L.append(f'        return Err(SpecError::rule("invalid_transition", format!("{tname} from {{:?}}", current), {rs_str(t["at"])}));')
                L.append("    }")
                for f, x in t["set"].items():
                    spec = fields[f]
                    v = self.located(spec, self.check(spec["type"], spec.get("constraints"), self.ex(x["ast"], env),
                                                      self.is_opt(x["ast"]), rs_str(f"{e['at']} {f}")))
                    L.append(f"    let v_{f} = {v};")
                L.append(f"    let mut row_ = app.store.{snake(ename)}({row})?;")
                L.append(f"    row_.state = {ename}State::{pascal(t['to'])};")
                for f in t["set"]:
                    L.append(f"    row_.{field(f)} = v_{f};")
                for f in t["clear"]:
                    L.append(f"    row_.{field(f)} = None;")
                L.append(f"    app.store.put_{snake(ename)}({row}, row_)")
                L.append("}")
                L.append("")
        for name, op in ir["operations"].items():
            L += self.operation(name, op, base_env)
        for name, r in ir["reactions"].items():
            ev = r["on_event"]
            L.append(f"// {r['at']}: reaction {name}")
            L.append(f"pub fn {snake(name)}(app: &mut App, ctx: &Ctx, event: &{ev}Event) -> Res<()> {{")
            L.append(f"    app.unit(ctx, &{self.unit('reaction', name, r)}, |app, events| {{")
            L += self.steps(r["steps"], {"now": ("ctx.now", False), "event": ("event", False)}, 2)
            L.append("        Ok(())")
            L.append("    })")
            L.append("}")
            L.append("")
        for name, s in ir["schedules"].items():
            when = f" at {s['time']}" if s.get("time") else ""
            L.append(f"// {s['at']}: schedule {name}, every {s['every']['n']} {s['every']['unit']}{when}")
            L.append(f"pub fn {snake(name)}(app: &mut App, ctx: &Ctx) -> Res<()> {{")
            L.append(f"    app.unit(ctx, &{self.unit('schedule', name, s)}, |app, events| {{")
            L += self.steps(s["steps"], {"now": ("ctx.now", False)}, 2)
            L.append("        Ok(())")
            L.append("    })")
            L.append("}")
            L.append("")
        return "\n".join(L) + "\n"

    def operation(self, name: str, op: dict, base_env: dict) -> list[str]:
        fn = snake(name)
        self.inputs = op["input"]
        out_t = self.rust_type(op["output"]) if op.get("output") else "()"
        L = [f"// {op['at']}: {op['kind']} {name}{' (from crud ' + op['origin']['crud'] + ')' if op.get('origin') else ''}",
             f"// errors: {', '.join(op['errors'])}",
             "#[derive(Clone, Debug)]",
             f"pub struct {name}Input {{"]
        for p, s in op["input"].items():
            t = s["type"]
            raw = self.rust_type({**t, "optional": False}, raw=True)
            opt = t.get("optional") or "default" in s
            L.append(f"    pub {field(p)}: {'Option<' + raw + '>' if opt else raw},")
        L.append("}")
        L.append("#[derive(Clone, Debug)]")
        L.append(f"pub struct {name}Args {{")
        for p, s in op["input"].items():
            L.append(f"    pub {field(p)}: {self.rust_type(s['type'])},")
        L.append("}")
        L.append(f"pub fn {fn}(app: &mut App, ctx: &Ctx, raw: {name}Input) -> Res<{out_t}> {{")
        L.append(f"    {fn}_then(app, ctx, raw, |_, out| Ok(out))")
        L.append("}")
        L.append("/// The same, with view(output) run inside the transaction (the HTTP server reads records there).")
        L.append(f"pub fn {fn}_then<V>(app: &mut App, ctx: &Ctx, raw: {name}Input, view: impl FnOnce(&App, {out_t}) -> Res<V>) -> Res<V> {{")
        L.append(f"    app.unit(ctx, &{self.unit(op['kind'], name, op)}, |app, events| {{")
        L.append(f"        let input = {name}Args {{")
        for p, s in op["input"].items():
            t = s["type"]
            src = f"raw.{field(p)}"
            v_opt = bool(t.get("optional"))
            if "default" in s:
                src = f"{src}.unwrap_or({self.raw_literal({**t, 'optional': False}, s['default'], {})})"
            checked = self.located(s, self.check(t, s.get("constraints"), src, v_opt, rs_str("input." + p), raw=True))
            L.append(f"            {field(p)}: {checked},")
        L.append("        };")
        env = {**base_env, "input": ("input", False)}
        allow = op["allow"]
        if allow["kind"] == "authenticated":
            L.append(f'        if ctx.me.is_none() {{ return Err(SpecError::rule("forbidden", "no user", {rs_str(allow["at"])})); }}')
        elif allow["kind"] == "expr":
            L.append(f"        if ctx.me.is_none() || !({self.ex(allow['expr']['ast'], env)}) {{")
            L.append(f"            return Err(SpecError::rule(\"forbidden\", {rs_str(op['at'])}, {rs_str(allow['at'])}));")
            L.append("        }")
        L.append(f"        let out = {fn}_steps(app, ctx, &input, events)?;")
        L.append("        view(&*app, out)")
        L.append("    })")
        L.append("}")
        L.append(f"fn {fn}_steps(app: &mut App, ctx: &Ctx, input: &{name}Args, events: &mut Vec<Event>) -> Res<{out_t}> {{")
        self.returns = op.get("output")
        L += self.steps(op["steps"], env, 1)
        self.returns = None
        if out_t == "()":
            L.append("    Ok(())")
        else:
            L.append(f'    Err(SpecError::new("internal", "{name} ended without return"))')
        L.append("}")
        L += self.allowed(name, op, base_env)
        L.append("")
        return L

    def allowed(self, name: str, op: dict, base_env: dict) -> list[str]:
        """POST /allowed/<Name>: the permission alone, on the inputs it reads."""
        fn = snake(name)
        perm = op.get("permission") or op["allow"]
        needs = contract.permission_inputs(op)
        L = ["#[derive(Clone, Debug)]", f"pub struct {name}AllowInput {{"]
        for p in needs:
            s = op["input"][p]
            t = s["type"]
            raw = self.rust_type({**t, "optional": False}, raw=True)
            L.append(f"    pub {field(p)}: {'Option<' + raw + '>' if t.get('optional') or 'default' in s else raw},")
        L += ["}", "#[derive(Clone, Debug)]", f"pub struct {name}AllowArgs {{"]
        for p in needs:
            L.append(f"    pub {field(p)}: {self.rust_type(op['input'][p]['type'])},")
        L += ["}", f"/// Whether the user may {name}: its permission alone, on the inputs it reads.",
              f"pub fn {fn}_allowed(app: &mut App, ctx: &Ctx, raw: {name}AllowInput) -> Res<bool> {{",
              "    app.reading(ctx.now, |app, _events| {",
              f"        let input = {name}AllowArgs {{"]
        for p in needs:
            s = op["input"][p]
            t = s["type"]
            src = f"raw.{field(p)}"
            if "default" in s:
                src = f"{src}.unwrap_or({self.raw_literal({**t, 'optional': False}, s['default'], {})})"
            L.append(f"            {field(p)}: {self.located(s, self.check(t, s.get('constraints'), src, bool(t.get('optional')), rs_str('input.' + p), raw=True))},")
        L.append("        };")
        L.append("        let _ = (&input, &*app);")
        if perm["kind"] == "anyone":
            L.append("        Ok(true)")
        elif perm["kind"] == "authenticated":
            L.append("        Ok(ctx.me.is_some())")
        else:
            env = {**base_env, "input": ("input", False)}
            # me.<field> of a caller without the record is a no, not an error (D39)
            L.append(f"        Ok(ctx.me.is_some() && match (|| -> Res<bool> {{ Ok({self.ex(perm['expr']['ast'], env)}) }})() "
                     "{ Ok(b_) => b_, Err(e_) if e_.code == \"forbidden\" => false, Err(e_) => return Err(e_) })")
        L += ["    })", "}"]
        return L

    def tests(self) -> str:
        ir = self.ir
        self.S = "app.store"
        crate = re.sub(r"[^a-z0-9_]", "_", ir["project"].get("name", "app").lower())
        L = [
            f"// @generated by sic ({PACK}): the spec's examples. Run with cargo test.",
            "#![allow(unused_variables, unused_mut, unused_imports, unused_parens, clippy::all)]",
            f"use {crate}::*;",
            "",
            "/// The memory store, or a new Postgres schema with --features postgres and",
            "/// SIC_DATABASE_URL set.",
            "fn open() -> App {",
            '    #[cfg(feature = "postgres")]',
            '    if let Ok(url) = std::env::var("SIC_DATABASE_URL") {',
            '        let store = PgStore::scratch(&url).expect("a Postgres schema for the test");',
            "        return App::with(Box::new(store), Integrations::unbound());",
            "    }",
            "    App::new()",
            "}",
            "",
        ]
        used = set()
        for ex in ir["examples"]:
            tname = re.sub(r"[^a-z0-9]+", "_", ex["name"].lower()).strip("_") or "example"
            while tname in used:
                tname += "_"
            used.add(tname)
            L.append(f"// {ex['at']}")
            L.append("#[test]")
            L.append(f"fn {tname}() -> Res<()> {{")
            L.append("    let mut app_ = open();")
            L.append("    let app = &mut app_;")
            names: dict = {}
            for g in ex["given"]:
                entity = g["create"]
                values = {k: v for k, v in g["set"].items() if k != "state"}
                row = self.entity_value(entity, values, {}, g["at"], state=g["set"].get("state"),
                                        data=True, names=names)
                v = var(g["as"])
                L.append(f"    let {v} = {{ let row_ = {row}; app.store.insert_{snake(entity)}(row_)? }}; // {g['at']}")
                names[g["as"]] = v
            L.append("    check_constraints(&*app.store)?;")
            now = ex.get("now", "2026-01-01T00:00:00Z")
            me = f"Some({names[ex['actor']]})" if "actor" in ex else "None"
            L.append(f"    let ctx_ = Ctx {{ me: {me}, now: Timestamp::parse({rs_str(now)})? }};")
            L.append("    let ctx = &ctx_;")
            when = ex["when"]
            out_opt = False
            if "schedule" in when:
                call, has_output = f"{snake(when['schedule'])}(app, ctx)", False
            elif when["kind"] == "logic":
                decl = ir["logic"][when["call"]]
                args = "".join(", " + self.raw_literal(s["type"], when["with"].get(p), names)
                               for p, s in decl["input"].items())
                call, has_output = f"{snake(when['call'])}(app, ctx{args})", True
                out_opt = bool(decl["output"].get("optional"))
            else:
                op = ir["operations"][when["call"]]
                parts = []
                for p, s in op["input"].items():
                    t = s["type"]
                    opt = t.get("optional") or "default" in s
                    if p in when["with"]:
                        lit = self.raw_literal({**t, "optional": False}, when["with"][p], names)
                        parts.append(f"{field(p)}: {'Some(' + lit + ')' if opt else lit}")
                    else:
                        parts.append(f"{field(p)}: None")
                call = f"{snake(when['call'])}(app, ctx, {when['call']}Input {{ {', '.join(parts)} }})"
                has_output = op.get("output") is not None
                out_opt = bool(has_output and op["output"].get("optional"))
            then = ex["then"]
            if "error" in then:
                code = then["error"]
                L.append(f"    match {call} {{")
                L.append(f"        Err(e) if e.code == {rs_str(code)} => {{}}")
                L.append(f'        Err(e) => panic!("{ex["at"]}: expected error {code}, got {{e}}"),')
                L.append(f'        Ok(_) => panic!("{ex["at"]}: expected error {code}, but it succeeded"),')
                L.append("    }")
            else:
                L.append(f"    {'let output = ' if has_output else ''}{call}?;")
                env = {**{k: (v, False) for k, v in names.items()}, "now": ("ctx.now", False), "me": ("ctx.me", True)}
                if has_output:
                    env["output"] = ("output", out_opt)
                for c in then["checks"]:
                    if "expect" in c:
                        L.append(f"    assert!({self.ex(c['expect']['ast'], env)}, {rs_str(c['at'] + ': expect ' + c['expect']['src'])});")
                    else:
                        sel = {**c["read"], "mode": "count" if c["check"] == "count" else c["check"]}
                        if c["check"] == "count":
                            L.append(f"    assert_eq!({self.read(sel, env)}, {c['equals']}i64, {rs_str(c['at'])});")
                        else:
                            L.append(f"    assert!({self.read(sel, env)}, {rs_str(c['at'] + ': ' + c['check'])});")
            L.append("    Ok(())")
            L.append("}")
            L.append("")
        return "\n".join(L) + "\n"


class Calls:
    """src/calls.rs: the calls of the application, for src/service.rs."""

    def __init__(self, g: "Gen"):
        self.g = g
        self.ir = g.ir

    def at(self, base: str, f: str) -> str:
        return rs_str(f"{base}.{f}") if not base.startswith("&") and not base.startswith("at") else f'&format!("{{{base.lstrip("&")}}}.{f}")'

    def decode(self, t: dict, v: str, at: str, raw: bool) -> str:
        """Rust for a JSON value v (&Value, not null) of type t, optional ignored."""
        g, k = self.g, t["kind"]
        if k == "alias":
            base = {**self.ir["types"][t["name"]]["base"], "optional": False}
            inner = self.decode(base, v, at, raw)
            return f"CiText({inner})" if not raw and g.is_ci_alias(t["name"]) else inner
        if k == "scalar":
            fn = {"Text": "text", "Email": "text", "Date": "text", "Integer": "int", "Decimal": "dec",
                  "Boolean": "boolean", "Timestamp": "time", "Duration": "duration"}[t["name"]]
            return f"H::{fn}({v}, {at})?"
        if k == "enum":
            values = ", ".join(rs_str(x) for x in contract.enum_values(self.ir, t["name"]))
            return f"{g.enum_rust(t['name'])}::parse(&H::one_of({v}, {at}, &[{values}])?)?"
        if k == "entity":
            return f"{t['name']}Id(H::int({v}, {at})?)"
        if k == "list":
            item = self.slot(t["of"], "Some(x_)", "at_", raw, False)
            return f"H::list({v}, {at}, |x_, at_| -> Res<_> {{ Ok({item}) }})?"
        if k == "struct":
            return f"wire_{snake(t['name'])}({v}, {at})?"
        raise SystemExit(f"{PACK}: no JSON decoding for {t}")

    def slot(self, t: dict, v: str, at: str, raw: bool, may_miss: bool) -> str:
        """A value from v (Option<&Value>): Option when t is optional or may_miss."""
        inner = self.decode({**t, "optional": False}, "x", at, raw)
        if t.get("optional") or may_miss:
            return f"match H::present({v}) {{ Some(x) => Some({inner}), None => None }}"
        return f"{{ let x = H::required({v}, {at})?; {inner} }}"

    def encode(self, t: dict, e: str) -> str:
        """Rust for the JSON of e (a reference to a value of type t); may use ?."""
        g, k = self.g, t["kind"]
        if t.get("optional"):
            return f"match {e} {{ Some(x) => {self.encode({**t, 'optional': False}, 'x')}, None => Value::Null }}"
        if k == "alias":
            if g.is_ci_alias(t["name"]):
                return f"Value::from({e}.as_str())"
            return self.encode({**self.ir["types"][t["name"]]["base"], "optional": False}, e)
        if k == "scalar":
            name = t["name"]
            if name in ("Text", "Email", "Date"):
                return f"Value::from({e}.as_str())"
            if name in ("Integer", "Boolean"):
                return f"Value::from(*{e})"
            if name == "Decimal":
                return f"H::number_json(*{e})"
            if name == "Timestamp":
                return f"Value::from(H::show_time(*{e}))"
            if name == "Duration":
                return f"Value::from({e}.0)"
        if k == "enum":
            return f"Value::from({e}.as_str())"
        if k == "entity":
            return f"Value::from({e}.0)"
        if k == "list":
            return (f"Value::Array({e}.iter().map(|x| -> Res<Value> {{ Ok({self.encode(t['of'], 'x')}) }})"
                    f".collect::<Res<Vec<_>>>()?)")
        if k == "struct":
            return f"json_{snake(t['name'])}({e})?"
        raise SystemExit(f"{PACK}: no JSON encoding for {t}")

    def output(self, t: dict, e: str) -> str:
        """The JSON of an output e (a reference): records instead of references."""
        if t.get("optional"):
            return f"match {e} {{ Some(x) => {self.output({**t, 'optional': False}, 'x')}, None => Value::Null }}"
        if t["kind"] == "entity":
            return f"record_{snake(t['name'])}(app, *{e})?"
        if t["kind"] == "list":
            return (f"Value::Array({e}.iter().map(|x| -> Res<Value> {{ Ok({self.output(t['of'], 'x')}) }})"
                    f".collect::<Res<Vec<_>>>()?)")
        if t["kind"] == "page":
            items = self.output({"kind": "list", "of": t["of"]}, f"(&{e}.items)")
            nxt = self.encode({**t["of"], "optional": True}, f"{e}.next")
            return (f"{{ let mut m_ = Map::new(); m_.insert(\"items\".into(), {items}); "
                    f"m_.insert(\"next\".into(), {nxt}); Value::Object(m_) }}")
        return self.encode(t, e)

    def source(self) -> str:
        ir, g = self.ir, self.g
        L = [
            f"// @generated by sic ({PACK}, {contract.PACK}) from the IR. Do not edit: change the spec.",
            "#![allow(unused_variables, unused_imports, unused_parens, clippy::all)]",
            "use crate::app::*;",
            "use crate::service as H;",
            "use crate::model::*;",
            "use crate::runtime::*;",
            "use serde_json::{Map, Value};",
            "",
        ]
        for name, t in ir["types"].items():
            if t["kind"] != "struct":
                continue
            fields = t["fields"]
            keys = ", ".join(rs_str(f) for f in fields)
            L.append(f"fn wire_{snake(name)}(v: &Value, at: &str) -> Res<{name}> {{")
            L.append(f"    let o = H::object(v, at, &[{keys}])?;")
            L.append(f"    Ok({name} {{")
            for f, spec in fields.items():
                L.append(f"        {field(f)}: {self.slot(spec['type'], f'o.get({rs_str(f)})', chr(38) + 'format!(' + rs_str('{at}.' + f) + ')', False, False)},")
            L.append("    })")
            L.append("}")
            L.append(f"fn json_{snake(name)}(v: &{name}) -> Res<Value> {{")
            L.append("    let mut o = Map::new();")
            for f, spec in fields.items():
                L.append(f"    o.insert({rs_str(f)}.into(), {self.encode(spec['type'], '(&v.' + field(f) + ')')});")
            L.append("    Ok(Value::Object(o))")
            L.append("}")
            L.append("")
        for name, e in ir["entities"].items():
            sn = snake(name)
            L.append(f"pub fn record_{sn}(app: &App, id: {name}Id) -> Res<Value> {{")
            L.append(f"    let r = app.store.{sn}(id)?;")
            L.append("    let mut o = Map::new();")
            L.append('    o.insert("id".into(), Value::from(id.0));')
            for f, spec in e["fields"].items():
                L.append(f"    o.insert({rs_str(f)}.into(), {self.encode(spec['type'], '(&r.' + field(f) + ')')});")
            if "states" in e:
                L.append('    o.insert("state".into(), Value::from(r.state.as_str()));')
            L.append("    Ok(Value::Object(o))")
            L.append("}")
            L.append("")
        # Calls.
        calls = contract.calls(ir)
        for r in calls:
            name, op = r["name"], ir["operations"][r["name"]]
            fn = snake(name)
            keys = ", ".join(rs_str(p) for p in op["input"])
            L.append(f"// {op['at']}: {op['kind']} {name}")
            L.append(f"fn call_{fn}(app: &mut App, input: &Value, ctx: &Ctx) -> Res<Value> {{")
            L.append(f'    let o = H::object(input, "input", &[{keys}])?;')
            L.append(f"    let raw = {name}Input {{")
            for p, spec in op["input"].items():
                L.append(f"        {field(p)}: {self.slot(spec['type'], f'o.get({rs_str(p)})', rs_str('input.' + p), True, 'default' in spec)},")
            L.append("    };")
            if op.get("output"):
                L.append(f"    {fn}_then(app, ctx, raw, |app, out| Ok({self.output(op['output'], '(&out)')}))")
            else:
                L.append(f"    {fn}_then(app, ctx, raw, |_, _| Ok(Value::Null))")
            L.append("}")
            L.append("")
        allowed = contract.allowed(ir)
        for r in allowed:
            name, op = r["name"], ir["operations"][r["name"]]
            fn = snake(name)
            keys = ", ".join(rs_str(p) for p in op["input"])
            L.append(f"// whether the user may {name}")
            L.append(f"fn allowed_{fn}(app: &mut App, input: &Value, ctx: &Ctx) -> Res<bool> {{")
            L.append(f'    let o = H::object(input, "input", &[{keys}])?;')
            for p, spec in op["input"].items():
                if p in r["needs"]:
                    L.append(f"    let f_{p} = {self.slot(spec['type'], f'o.get({rs_str(p)})', rs_str('input.' + p), True, 'default' in spec)};")
                else:  # not read by the permission: only its wire type
                    L.append(f"    let _ = {self.slot(spec['type'], f'o.get({rs_str(p)})', rs_str('input.' + p), True, True)};")
            L.append(f"    let raw = {name}AllowInput {{ {', '.join(f'{field(p)}: f_{p}' for p in r['needs'])} }};")
            L.append(f"    {fn}_allowed(app, ctx, raw)")
            L.append("}")
            L.append("")
        L.append("pub fn call(app: &mut App, name: &str, input: &Value, me: Option<UserId>, now: Timestamp) -> Option<Res<Value>> {")
        L.append("    let ctx = Ctx { me, now };")
        L.append("    Some(match name {")
        for r in calls:
            L.append(f"        {rs_str(r['name'])} => call_{snake(r['name'])}(app, input, &ctx),")
        L.append("        _ => return None,")
        L.append("    })")
        L.append("}")
        L.append("")
        L.append("pub fn allowed(app: &mut App, name: &str, input: &Value, me: Option<UserId>, now: Timestamp) -> Option<Res<bool>> {")
        L.append("    let ctx = Ctx { me, now };")
        L.append("    Some(match name {")
        for r in allowed:
            L.append(f"        {rs_str(r['name'])} => allowed_{snake(r['name'])}(app, input, &ctx),")
        L.append("        _ => return None,")
        L.append("    })")
        L.append("}")
        L.append("")
        # Seed: wire first, then the state, then the record's own checks, in a transaction.
        L.append("pub fn seed(app: &mut App, entity: &str, values: &Value, state: &Value, now: Timestamp) -> Res<i64> {")
        L.append('    let bad = |what: String| Err(SpecError::new("invalid_input", what));')
        L.append("    match entity {")
        for name, e in ir["entities"].items():
            sn = snake(name)
            keys = ", ".join(rs_str(f) for f in e["fields"])
            L.append(f"        {rs_str(name)} => {{")
            L.append(f'            let o = H::object(values, "values", &[{keys}])?;')
            for f, spec in e["fields"].items():
                t = spec["type"]
                L.append(f"            let f_{f} = {self.slot(t, f'o.get({rs_str(f)})', rs_str('values.' + f), True, 'default' in spec)};")
            if "states" in e:
                values = ", ".join(rs_str(x) for x in e["states"]["values"])
                L.append("            let state = match state {")
                L.append("                Value::Null => None,")
                L.append(f"                Value::String(s) if [{values}].contains(&s.as_str()) => Some({name}State::parse(s)?),")
                L.append(f'                Value::String(s) => return bad(format!("state: {{s}} is not a state of {name}")),')
                L.append('                _ => return bad("state is not text".into()),')
                L.append("            };")
            else:
                L.append("            match state {")
                L.append("                Value::Null => {}")
                L.append(f'                Value::String(_) => return bad("state: {name} has no states".into()),')
                L.append('                _ => return bad("state is not text".into()),')
                L.append("            }")
            L.append("            app.transaction(now, |app, _events| {")
            parts = []
            for f, spec in e["fields"].items():
                t = spec["type"]
                where = rs_str(f"given {f}")
                if "default" in spec and not t.get("optional"):
                    lit = g.raw_literal({**t, "optional": False}, spec["default"], {})
                    parts.append(f"{field(f)}: {{ let v_ = f_{f}.clone().unwrap_or({lit}); {g.located(spec, g.check(t, spec.get('constraints'), 'v_', False, where, raw=True))} }}")
                else:
                    parts.append(f"{field(f)}: {g.located(spec, g.check(t, spec.get('constraints'), f'f_{f}.clone()', bool(t.get('optional')), where, raw=True))}")
            if "states" in e:
                init = e["states"]["initial"]
                parts.append(f"state: state.unwrap_or({name}State::{pascal(init)})")
            L.append(f"                let row = {name} {{ {', '.join(parts)} }};")
            L.append(f"                app.store.insert_{sn}(row).map(|id| id.0)")
            L.append("            })")
            L.append("        }")
        L.append('        _ => Err(SpecError::new("no_such_call", format!("no entity {entity}"))),')
        L.append("    }")
        L.append("}")
        L.append("")
        L.append("pub fn dump(app: &App) -> Res<Value> {")
        L.append("    let mut o = Map::new();")
        for name in ir["entities"]:
            sn = snake(name)
            L.append(f"    o.insert({rs_str(name)}.into(), Value::Array(app.store.{sn}_ids()?.into_iter().map(|id| record_{sn}(app, id)).collect::<Res<Vec<_>>>()?));")
        L.append("    Ok(Value::Object(o))")
        L.append("}")
        L.append("")
        L.append("/// One record, as dump gives it; None if there is none.")
        L.append("pub fn record(app: &App, entity: &str, id: i64) -> Res<Option<Value>> {")
        L.append("    let found = match entity {")
        for name in ir["entities"]:
            L.append(f"        {rs_str(name)} => record_{snake(name)}(app, {name}Id(id)),")
        L.append("        _ => return Ok(None),")
        L.append("    };")
        L.append("    match found {")
        L.append("        Ok(v) => Ok(Some(v)),")
        L.append('        Err(e) if e.code == "not_found" => Ok(None),')
        L.append("        Err(e) => Err(e),")
        L.append("    }")
        L.append("}")
        L.append("")
        L.append("pub fn schedule(app: &mut App, name: &str, now: Timestamp) -> Option<Res<()>> {")
        L.append("    let ctx = Ctx { me: None, now };")
        L.append("    match name {")
        for n in ir["schedules"]:
            L.append(f"        {rs_str(n)} => Some({snake(n)}(app, &ctx)),")
        L.append("        _ => None,")
        L.append("    }")
        L.append("}")
        L.append("")
        L.append("/// The spec's schedules, for the project's scheduler: Service::schedule runs one.")
        L.append("pub const SCHEDULES: &[H::Schedule] = &[")
        for s in contract.schedules(ir):
            L.append(f"    H::Schedule {{ name: {rs_str(s['name'])}, cron: {rs_str(s['cron'])}, time_zone: {rs_str(s['timeZone'])} }},")
        L.append("];")
        L.append("")
        L.append("pub const CALLS: H::Calls = H::Calls {")
        L.append("    call,")
        L.append("    allowed,")
        ops = ", ".join(f"({rs_str(r['name'])}, {rs_str(r['kind'])}, &[{', '.join(rs_str(e) for e in r['errors'])}])"
                        for r in calls)
        L.append(f"    operations: &[{ops}],")
        unl = ", ".join(rs_str(r["name"]) for r in calls if ir["operations"][r["name"]].get("unlinkable"))
        L.append(f"    unlinkable: &[{unl}],")
        L.append(f"    entities: &[{', '.join(rs_str(n) for n in ir['entities'])}],")
        refs = [(name, f, t["name"] if t["kind"] == "entity" else t["of"]["name"])
                for name, e in ir["entities"].items() for f, spec in e["fields"].items()
                for t in [spec["type"]]
                if t["kind"] == "entity" or (t["kind"] == "list" and t["of"]["kind"] == "entity")]
        L.append(f"    references: &[{', '.join(f'({rs_str(a)}, {rs_str(b)}, {rs_str(c)})' for a, b, c in refs)}],")
        L.append("    seed,")
        L.append("    dump,")
        L.append("    record,")
        L.append("    schedule,")
        L.append("    schedules: SCHEDULES,")
        L.append("};")
        L.append("")
        L.append("/// The application as a service, for the project's transport and the driver: each")
        L.append("/// call runs on the thread that makes it, on a store of its own from the database.")
        L.append("pub fn start(options: H::Options, database: impl Database + 'static, integrations: Integrations) -> Result<H::Service, String> {")
        if uses_date(self.g.ir):
            L.append("    crate::app::time_zone()?;")
        L.append("    H::Service::start(CALLS, options, database, integrations)")
        L.append("}")
        L.append("")
        return "\n".join(L)


def driver_rs(ir: dict, crate: str, pg: bool, native: frozenset[str] = frozenset()) -> str:
    L = [
        f"// @generated by sic ({PACK}, {contract.PACK}). Do not edit: change the spec.",
        "// cargo run --bin driver: the driver sic checks the application through",
        "// (targets/driver/contract.py), on a fresh store: in memory, or, with --features postgres",
        "// and SIC_DATABASE_URL set, a Postgres schema of its own, dropped at exit. No integration",
        "// is bound. With the project's src/serve.rs (native/rust), the screens' gate reaches the",
        "// service through its transport.",
        f"use {crate}::*;",
        "",
        "fn start() -> Result<service::Service, String> {",
    ]
    if pg:
        L += [
            '    #[cfg(feature = "postgres")]',
            '    if let Ok(url) = std::env::var("SIC_DATABASE_URL") {',
            "        let scratch = Scratch::new(&url).map_err(|e| e.to_string())?;",
            "        return calls::start(service::Options::default(), scratch, Integrations::unbound());",
            "    }",
        ]
    L += [
        "    calls::start(service::Options::default(), Memory::default(), Integrations::unbound())",
        "}",
        "",
        "fn main() {",
        "    match start() {",
        (f"        Ok(s) => service::drive_with(s, {rs_str(PACK)}, {'Some(serve::serve)' if SERVE in native else 'None'}, "
         "Some(session::session)),") if SESSION in native else
        f"        Ok(s) => service::drive(s, {rs_str(PACK)}, {'Some(serve::serve)' if SERVE in native else 'None'}),",
        "        Err(e) => {",
        '            eprintln!("driver: {e}");',
        "            std::process::exit(1);",
        "        }",
        "    }",
        "}",
        "",
    ]
    return "\n".join(L)




def uses_date(ir: dict) -> bool:
    """date(t) somewhere in the spec: the crate needs the time zones (jiff)."""
    def walk(n) -> bool:
        if isinstance(n, dict):
            return n.get("k") == "call" and n.get("fn") == "date" or any(walk(v) for v in n.values())
        if isinstance(n, list):
            return any(walk(v) for v in n)
        return False
    return walk(ir)


def generate(ir: dict, fragments: dict[str, str], native: frozenset[str] = frozenset(),
             migrations: tuple[tuple[str, str], ...] = ()) -> dict[str, str]:
    """native: the paths of the project's own files (native/rust, docs/native.md), which sic
    copies next to these: every src/<name>.rs becomes a module of the crate, and the
    driver binds src/serve.rs, the project's transport, for the screens' gate.
    migrations: the project's (stem, SQL), in order (docs/migrations.md): they go to
    migrations/ as V<n>__<name>.sql, the names refinery and Flyway read; applying them is
    the project's deploy."""
    g = Gen(ir, fragments)
    migrate = bool(g.pg and migrations)
    name = ir["project"].get("name", "app")
    features = ['postgres = ["dep:postgres"]'] if g.pg else []
    pg = [
        *(['postgres = { version = "0.19.14", optional = true }'] if g.pg else []),
        *(['jiff = { version = "0.2", features = ["tzdb-bundle-platform"] }'] if uses_date(ir) else []),
        JSON_CRATE,
        *(["", "[features]", *features] if features else []),
        "", "[[bin]]", 'name = "driver"', 'path = "src/bin/driver.rs"',
    ]
    files = {
        "Cargo.toml": "\n".join([
            f"# @generated by sic ({PACK})",
            "[package]",
            f'name = "{name}"',
            'version = "0.1.0"',
            'edition = "2021"',
            "",
            "[dependencies]",
            *pg,
            "",
        ]),
        "src/runtime.rs": runtime("runtime.rs"),
        "src/observe.rs": runtime("observe.rs"),
        "src/service.rs": runtime("service.rs"),
        "src/model.rs": g.model(),
        "src/app.rs": g.app(),
        "src/calls.rs": Calls(g).source(),
        "src/bin/driver.rs": driver_rs(ir, name.replace("-", "_"), g.pg, native),
        "tests/examples.rs": g.tests(),
    }
    logic_mods = [snake(n) for n in sorted(fragments)]
    native_mods = sorted({p[4:].split("/")[0].removesuffix(".rs") for p in native
                          if p.startswith("src/") and (p.endswith(".rs") and p.count("/") == 1 or p.endswith("/mod.rs"))})
    files["src/lib.rs"] = "\n".join([
        f"// @generated by sic ({PACK})",
        "pub mod app;",
        "pub mod calls;",
        "pub mod model;",
        "pub mod observe;",
        "pub mod runtime;",
        "pub mod service;",
        "pub mod logic {",
        *[f"    pub mod {m};" for m in logic_mods],
        "}",
        "",
        *(['#[cfg(feature = "postgres")]', "pub mod pg;"] if g.pg else []),
        *[f"pub mod {m};" for m in native_mods],
        "",
        "pub use app::*;",
        "pub use model::*;",
        "pub use runtime::*;",
        *(['#[cfg(feature = "postgres")]', "pub use pg::{PgStore, Scratch};"] if g.pg else []),
        "",
    ])
    if g.pg:
        files["schema.sql"] = g.sql.schema()
        files["src/pg.rs"] = g.pg_store()
        for stem, text in migrations if migrate else ():
            number, _, title = stem.partition("_")
            files[f"migrations/V{int(number)}__{title}.sql"] = text
    for n, source in sorted(fragments.items()):
        files[f"src/logic/{snake(n)}.rs"] = source
    return files


# For sic lock: what the AI is told about a fragment (its brief).

def declaration(source: str, start: str) -> str | None:
    """The block of source that starts with the line `start` (to its closing brace)."""
    lines = source.splitlines()
    for i, line in enumerate(lines):
        if line.startswith(start):
            if line.rstrip().endswith(";"):
                return line
            for j in range(i + 1, len(lines)):
                if lines[j] == "}":
                    return "\n".join(lines[i:j + 1])
    return None


def logic_context(ir: dict, name: str, types: list[str]) -> dict:
    """signature: the function the fragment defines; declarations: the types it touches,
    as model.rs declares them, and the store's readers; stub: a fragment that builds but
    fails when called (for a logic still to generate, while another one is checked)."""
    g = Gen(ir, {})
    decl = ir["logic"][name]
    out = g.rust_type(decl["output"])
    signature = f"pub fn implementation(store: &dyn Store, input: {name}Input) -> Res<{out}>"
    model = g.model()
    found = [declaration(model, f"pub struct {name}Input {{")]
    readers = []
    for t in types:
        starts = [f"pub struct {t} {{", f"pub struct {t}Id(", f"pub type {t} =", f"pub enum {t} {{",
                  f"pub enum {t}State {{"]
        found += [declaration(model, s) for s in starts]
        if t in ir["entities"]:
            readers.append(f"    fn {snake(t)}(&self, id: {t}Id) -> Res<{t}>;")
    if readers:
        found.append("pub trait Store {\n    // ... and, to read a record:\n" + "\n".join(readers) + "\n}")
    stub = ("// Not written yet: the AI writes it, sic lock checks it.\n"
            "use crate::model::*;\nuse crate::runtime::*;\n\n"
            f"pub fn implementation(_store: &dyn Store, _input: {name}Input) -> Res<{out}> {{\n"
            f'    Err(SpecError::new("not_generated", "{name}"))\n'
            "}\n")
    return {"signature": signature, "declarations": "\n".join(d for d in found if d), "stub": stub,
            "path": f"src/logic/{snake(name)}.rs", "fence": "rust"}


# ---- How sic builds, checks and drives a build of this pack (docs/targets.md) -----------
# The pack says it, and sic runs it without knowing which pack it is. b is sic's build:
# its folder (dir), environment (env), IR (ir), project, sh(cmd, env=None, timeout=900),
# and errors(tool, output, again, blocks), the compiler's errors as sic shows them.

NEEDS = {"cargo": "a Rust toolchain (cargo, from rustup)"}  # the programs a build needs
KEEP = {"Cargo.lock", "target"}  # what stays in a build's folder between builds
CHECKED = ""  # what the build checks, besides building


def tool_env(env: dict) -> dict:
    """The environment with cargo in the PATH, where rustup put it and the PATH does not
    say (a shell that did not read rustup's profile)."""
    if not shutil.which("cargo", path=env.get("PATH")):
        for bin_ in [Path.home() / ".cargo" / "bin", *sorted((Path.home() / ".rustup" / "toolchains").glob("*/bin"))]:
            if (bin_ / "cargo").exists():
                return {**env, "PATH": f"{bin_}{os.pathsep}{env.get('PATH', '')}"}
    return env


def features(b) -> list[str]:
    """The crate's features for the project: postgres, when its database is."""
    database = (b.ir["project"].get("targets") or {}).get("database") or ""
    return ["--features", "postgres"] if database.startswith("postgres") else []


def target_dir(b) -> Path:
    return Path(b.env.get("CARGO_TARGET_DIR") or b.dir / "target")


def rust_errors(out: str) -> list[str]:
    blocks = [x for x in re.split(r"\n\s*\n", out) if x.lstrip().startswith("error")]
    return [x for x in blocks if not re.match(r"\s*error: could not compile", x)]


def own_driver(b) -> Path:
    """Where this build's driver is kept: every build names its binary "driver", and a
    CARGO_TARGET_DIR shared with other projects would give the last one built."""
    key = hashlib.sha256(str(Path(b.dir).resolve()).encode()).hexdigest()[:16]
    return target_dir(b) / "sic-drivers" / key / "driver"


def compile(b) -> str | None:
    """The build, with its driver and its examples: None, or the compiler's errors."""
    r = b.sh(["cargo", "build", "--quiet", *features(b), "--bin", "driver", "--tests"])
    if r.returncode:
        return b.errors("cargo build", r.stderr, "cargo build --tests", rust_errors(r.stderr))
    own = own_driver(b)
    own.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target_dir(b) / "debug" / "driver", own)
    return None


def examples(b, env: dict) -> tuple[bool, str]:
    """The spec's examples: (passed, how many) or (failed, the output)."""
    r = b.sh(["cargo", "test", "--quiet", "--test", "examples", *features(b)], env=env)
    out = r.stdout + r.stderr
    m = re.search(r"(\d+) passed", out)
    return (True, f"{m.group(1)} examples" if m else "") if r.returncode == 0 else (False, out[-3000:])


def driver(b) -> tuple[list[str], Path | None]:
    """The command that starts the driver, and its folder."""
    return [str(own_driver(b))], None


def gate(b) -> dict:
    """sic lock's cases (examples named "gate case N"): compiles, passed, the failures by
    case and the output."""
    r = b.sh(["cargo", "test", "--quiet", "--color", "never"], timeout=1200)
    out = r.stdout + r.stderr
    if r.returncode and ("error[" in out or "could not compile" in out):
        errors = "\n".join(line for line in out.splitlines() if not line.startswith("warning"))
        return {"compiles": False, "tool": "cargo test", "passed": False, "failures": {}, "output": errors}
    failures = {int(m.group(1)): m.group(2)
                for m in re.finditer(r"---- gate_case_(\d+) stdout ----\n(.*?)(?=\n---- |\nfailures:|\Z)", out, re.S)}
    return {"compiles": True, "passed": r.returncode == 0, "failures": failures, "output": out}
