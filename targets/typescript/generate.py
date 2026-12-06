"""typescript target pack: IR -> a TypeScript backend with its tests.

Deterministic: the same IR, lockfile and pack version give the same files, byte for
byte. Each generated function starts with the spec line it comes from.

The pack has versions side by side (VERSIONS), each with its toolchain pinned: a project
builds with the version its manifest names, and sic upgrade moves it to another
(docs/upgrade.md). use() picks the version before generate().

Output (paths relative to the build directory):
  runtime.ts          copied from targets/typescript/runtime
  model.ts            types, entities, validators, constraints, the App
  app.ts              rules, logic wrappers, integrations, operations, reactions, schedules
  logic/<Name>.ts     free logic, copied from the lockfile
  examples.test.ts    the spec's examples, for node --test; on Postgres when
                      SIC_DATABASE_URL is set
  package.json, tsconfig.json
With database: postgres@0.1 and orm: drizzle@0.1 in the manifest, also:
  schema.ts           the tables, with Drizzle (targets/typescript/drizzle.py)
  drizzle.ts          copied from targets/typescript/runtime: the store on Drizzle
  drizzle.config.ts   for drizzle-kit
and the reads and constraints are written with Drizzle's query builder. The examples
then run on Postgres too, when SIC_DATABASE_URL is set.
The application as a service without a transport (targets/driver/contract.py):
  observe.ts          copied from targets/typescript/runtime: the units the project may watch
  service.ts          copied from targets/typescript/runtime: calls with JSON values
  drive.ts            copied from targets/typescript/runtime: the driver's loop
  calls.ts            the operations, wire types and records of this application, and
                      createService
  driver.ts           the driver sic checks it through: node driver.ts
How it is reached from outside (HTTP, WebSocket, a queue) is the project's code, in
native/typescript (docs/native.md); the pack writes no server.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

NAME = "typescript"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "postgres"))
sys.path.insert(0, str(HERE.parent / "driver"))
sys.path.insert(0, str(HERE))
import contract  # noqa: E402
import drizzle as drizzle_pack  # noqa: E402
import plan as neutral  # noqa: E402

# The versions of the pack. A version pins what changes the generated project: the
# compiler, the Node types, the language level tsc checks against, the Node release the
# logic contract names. A published version does not change: a new toolchain is a new
# version.
VERSIONS = {
    "0.1": {"typescript": "5.9.3", "@types/node": "24.10.1", "node": "24", "es": "es2023"},
    # TypeScript 7 (the native compiler), Node 26, ES2025
    "0.2": {"typescript": "7.0.2", "@types/node": "26.6.11", "node": "26", "es": "es2025"},
}
LATEST = "0.2"
# The project's transport hook (native/typescript): driver.ts starts it for the screens'
# gate when the project has one.
SERVE = "serve.ts"
SESSION = "session.ts"  # the project's session hook, for the screens' gate (docs/native.md)
# The runtime sources name the version they were first written for: the copy in a
# build names the version it is built with.
WRITTEN_FOR = "typescript@0.1"


def use(version: str) -> None:
    """Build with this version of the pack from now on."""
    global PACK, TOOLCHAIN
    if version not in VERSIONS:
        raise SystemExit(f"{NAME}: no version {version} (known: {', '.join(VERSIONS)})")
    PACK, TOOLCHAIN = f"{NAME}@{version}", VERSIONS[version]


use(LATEST)


def runtime(name: str) -> str:
    """A file of the runtime, as copied into a build."""
    return (HERE / "runtime" / name).read_text(encoding="utf-8").replace(WRITTEN_FOR, PACK)


def logic_contract() -> str:
    """The contract a free-logic fragment is written against (the AI reads it, in its brief)."""
    return (HERE / "logic.md").read_text(encoding="utf-8").replace(WRITTEN_FOR, PACK).replace(
        "run by Node 24", f"run by Node {TOOLCHAIN['node']}")

# The libraries for a database, by pack: today only Drizzle.
ORMS = {drizzle_pack.PACK: drizzle_pack.Drizzle}


def orm_of(ir: dict):
    """The ORM pack for the manifest's database, or None when the app has no database."""
    targets = ir["project"].get("targets") or {}
    if targets.get("database") is None:
        return None
    if targets["database"] != neutral.PACK:
        raise SystemExit(f"{PACK}: unknown database {targets['database']} (known: {neutral.PACK})")
    orm = targets.get("orm", drizzle_pack.PACK)
    if orm not in ORMS:
        raise SystemExit(f"{PACK}: unknown orm {orm} (known: {', '.join(ORMS)})")
    return ORMS[orm](ir)
RESERVED = {
    "break", "case", "catch", "class", "const", "continue", "debugger", "default", "delete",
    "do", "else", "enum", "export", "extends", "false", "finally", "for", "function", "if",
    "import", "in", "instanceof", "new", "null", "return", "super", "switch", "this", "throw",
    "true", "try", "typeof", "var", "void", "while", "with", "yield", "let", "static",
    "await", "async", "store", "ctx", "emit", "raw", "app",
}


def ident(name: str) -> str:
    return f"{name}_" if name in RESERVED else name


def camel(name: str) -> str:
    parts = name.split("_")
    return parts[0] + "".join(p[:1].upper() + p[1:] for p in parts[1:])


def js(value) -> str:
    return json.dumps(value, ensure_ascii=False)


class Gen:
    def __init__(self, ir: dict, fragments: dict[str, str]):
        self.ir = ir
        self.fragments = fragments
        self.ns = ""  # prefix of model names: "" in model.ts, "M." elsewhere
        self.fns = ""  # prefix of app functions: "" in app.ts, "A." in the tests
        self.orm = orm_of(ir)

    def transition_fn(self, entity: str, transition: str) -> str:
        return camel(entity[:1].lower() + entity[1:]) + transition[:1].upper() + camel(transition)[1:]

    # Types.

    def ts_type(self, t: dict) -> str:
        k = t["kind"]
        if k == "scalar":
            base = {"Text": "string", "Email": "string", "Integer": "number", "Decimal": "number",
                    "Boolean": "boolean", "Timestamp": "Timestamp", "Duration": "Duration",
                    "Date": "string"}[t["name"]]
        elif k in ("alias", "struct", "enum"):
            base = self.ns + t["name"]
        elif k == "entity":
            base = f'Id<"{t["name"]}">'
        elif k == "list":
            inner = self.ts_type(t["of"])
            base = f"({inner})[]" if " " in inner else f"{inner}[]"
        elif k == "page":
            base = f'Page<"{t["of"]["name"]}">'
        else:
            base = "unknown"
        return f"{base} | null" if t.get("optional") else base

    def is_ci(self, node: dict | None) -> bool:
        if not node:
            return False
        t = node.get("type") or {}
        alias = t.get("alias") or (t.get("name") if t.get("kind") == "alias" else None)
        if alias and (self.ir["types"].get(alias, {}).get("constraints") or {}).get("case") == "insensitive":
            return True
        if node.get("k") == "field":
            owner = (node["of"].get("type") or {})
            decl = None
            if owner.get("kind") == "entity":
                decl = self.ir["entities"].get(owner.get("name"), {}).get("fields")
            elif owner.get("kind") == "struct":
                decl = self.ir["types"].get(owner.get("name"), {}).get("fields")
            spec = (decl or {}).get(node["name"]) or {}
            return (spec.get("constraints") or {}).get("case") == "insensitive"
        return False

    def field_spec(self, node: dict) -> dict:
        owner = node["of"].get("type") or {}
        if owner.get("kind") == "entity":
            if node["name"] == "state":
                return {}
            return self.ir["entities"].get(owner.get("name"), {}).get("fields", {}).get(node["name"], {})
        if owner.get("kind") == "struct":
            return self.ir["types"].get(owner.get("name"), {}).get("fields", {}).get(node["name"], {})
        return {}

    def declared_optional(self, node: dict) -> bool:
        return bool((self.field_spec(node).get("type") or {}).get("optional"))

    def elem_ci(self, node: dict) -> bool:
        t = (node.get("type") or {}).get("of") or {}
        return self.is_ci({"type": t})

    # Validation of values entering a field or an input.

    @staticmethod
    def unit(kind: str, name: str, decl: dict) -> str:
        """The unit of a declaration that runs, for the project's observer (observe.ts)."""
        hidden = ", unlinkable: true" if decl.get("unlinkable") else ""
        return f"{{ kind: {js(kind)}, name: {js(name)}, at: {js(decl['at'])}, module: {js(decl.get('module'))}{hidden} }}"

    def located(self, decl: dict, expr: str) -> str:
        """expr, with the declaration's spec line as the rule of its errors."""
        if not decl.get("at"):
            return expr
        return f"(await located({js(decl['at'])}, async () => {expr}))"

    def check(self, t: dict, c: dict | None, v: str, where: str) -> str:
        """Expression that validates v (unknown) and returns it typed. May use await."""
        if t.get("optional"):
            inner = self.check({**t, "optional": False}, c, "x", where)
            return f"(await optional({v}, async (x) => {inner}))"
        k = t["kind"]
        cons = js(c) if c else "{}"
        if k == "scalar":
            fn = {"Text": "text", "Email": "email", "Integer": "integer", "Decimal": "number",
                  "Boolean": "boolean", "Timestamp": "time", "Duration": "number", "Date": "day"}[t["name"]]
            if fn in ("boolean", "time"):
                return f"{fn}({v}, {where})"
            return f"{fn}({v}, {where}, {cons})"
        if k in ("alias", "struct"):
            return f"(await {self.ns}check{t['name']}(store, {v}, {where}))"
        if k == "enum":
            return f"oneOf({v}, {js(self.ir['types'][t['name']]['values'])} as const, {where})"
        if k == "entity":
            return f'(await ref(store, "{t["name"]}", {v}, {where}))'
        if k == "list":
            inner = self.check(t["of"], None, "x", "w")
            unique = "true" if t.get("many") else "false"
            of = t["of"]
            # a list of records: their rows in one query, before each is checked
            first = (f'(await prefetched(store, "{of["name"]}", {v}), {v})'
                     if of["kind"] == "entity" and not of.get("optional") else v)
            return f"(await list({first}, {where}, async (x, w) => {inner}, {unique}))"
        return v

    # Expressions.

    def ex(self, n: dict, env: dict) -> str:
        k = n["k"]
        if k == "lit":
            v = n["value"]
            return "null" if v is None else js(v)
        if k == "var":
            name = n["name"]
            if name not in env:
                raise ValueError(f"unbound {name}")
            return env[name]
        if k == "field":
            of = n["of"]
            okind = (of.get("type") or {}).get("kind")
            obj = self.ex(of, env)
            # A field declared optional but known to be present here (after has() or
            # != null): the checker proved it, TypeScript needs to be told.
            sure = "!" if self.declared_optional(n) and not (n.get("type") or {}).get("optional") else ""
            if okind == "entity":
                return f'(await load(store, "{of["type"]["name"]}", {obj})).{n["name"]}{sure}'
            if okind == "struct":
                return f"{obj}!.{n['name']}{sure}"
            return f"{obj}.{n['name']}{sure}"
        if k == "me":  # me.<field>: the caller's record (D39)
            mine = self.read(n["read"], {"me": env["me"]})
            sure = "!" if self.field_spec({"of": {"type": {"kind": "entity", "name": n["entity"]}}, "name": n["name"]}) \
                .get("type", {}).get("optional") and not (n.get("type") or {}).get("optional") else ""
            return f'(await load(store, "{n["entity"]}", mine({mine}, "{n["entity"]}", {js(n.get("at"))}))).{n["name"]}{sure}'
        if k == "binary":
            return self.binary(n, env)
        if k == "not":
            return f"!({self.ex(n['of'], env)})"
        if k == "neg":
            return f"-({self.ex(n['of'], env)})"
        if k == "cond":
            return f"({self.ex(n['if'], env)} ? {self.ex(n['then'], env)} : {self.ex(n['else'], env)})"
        if k == "list":
            return "[" + ", ".join(self.ex(a, env) for a in n["items"]) + "]"
        if k == "struct":  # a value of a type with fields written in the expression (D48), checked as one
            fields = ", ".join(f"{js(f)}: {self.ex(v, env)}" for f, v in n["fields"].items())
            t = {**n["type"], "optional": False}
            return self.located(n, self.check(t, None, "{" + fields + "}", js(t["name"])))
        if k == "index":
            return f"{self.ex(n['of'], env)}[{self.ex(n['key'], env)}]"
        if k == "call":
            return self.call(n, env)
        if k == "rule":
            args = ", ".join(self.ex(a, env) for a in n["args"])
            return f"(await {self.fns}{camel(n['name'])}(ctx, {args}))"
        if k == "logic":
            args = ", ".join(self.ex(a, env) for a in n["args"])
            return f"(await {self.fns}{n['name']}(ctx, {args}))"
        if k == "integration":
            decl = self.ir["integrations"][n["integration"]]
            args = ", ".join(self.ex(a, env) for a in n["args"])
            failure = decl.get("on_failure", "absent")
            on = '"absent"' if failure == "absent" else js(failure)
            return (f"(await callIntegration(async () => ctx.app.integrations.{n['integration']}"
                    f".{n['action']}({args}), {on}, {js(decl.get('at'))}))")
        if k == "macro":
            fn = {"all": "every", "exists": "some", "exists_one": "exactlyOne",
                  "map": "map", "filter": "filter"}[n["name"]]
            var = ident(n["var"])
            body = self.ex(n["body"], {**env, n["var"]: var})
            return f"(await {fn}({self.ex(n['of'], env)}, async ({var}) => {body}))"
        if k == "method" and n["name"] == "size":
            return f"{self.ex(n['of'], env)}.length"
        if k == "method" and n["name"] in ("startsWith", "endsWith", "contains"):
            arg = n["args"][0]
            ci = self.is_ci(n["of"]) or self.is_ci(arg)
            return (f"textHas({js(n['name'])}, {self.ex(n['of'], env)}, {self.ex(arg, env)}"
                    f"{', true' if ci else ''})")
        raise ValueError(f"cannot compile {k}")

    def binary(self, n: dict, env: dict) -> str:
        op, l, r = n["op"], n["left"], n["right"]
        a, b = self.ex(l, env), self.ex(r, env)
        if op in ("&&", "||"):
            return f"({a} {op} {b})"
        lt = l.get("type") or {}
        if op in ("==", "!="):
            neg = op == "!="
            if l.get("k") == "lit" and l.get("value") is None or r.get("k") == "lit" and r.get("value") is None:
                other = b if l.get("k") == "lit" and l.get("value") is None else a
                return f"({other} {'!==' if neg else '==='} null)"
            ci = self.is_ci(l) or self.is_ci(r)
            if not ci and lt.get("kind") in ("entity", "enum", "scalar"):
                return f"({a} {'!==' if neg else '==='} {b})"
            call = f"eq({a}, {b}{', true' if ci else ''})"
            return f"!{call}" if neg else call
        if op == "in":
            return f"includes({b}, {a}{', true' if self.elem_ci(r) or self.is_ci(l) else ''})"
        if op in ("<", "<=", ">", ">="):
            if lt.get("kind") == "scalar" and lt.get("name") in ("Text", "Email"):
                ci = self.is_ci(l) or self.is_ci(r)
                return f"(compareText({a}, {b}{', true' if ci else ''}) {op} 0)"
            return f"({a} {op} {b})"
        if op == "+" and lt.get("kind") == "list":
            return f"[...{a}, ...{b}]"
        if op == "/" and lt.get("name") == "Integer":
            return f"idiv({a}, {b})"
        rt = (n.get("type") or {}).get("name")
        if op in ("+", "-") and rt in ("Timestamp", "Duration"):
            return f"inRange({a} {op} {b}, {'true' if rt == 'Timestamp' else 'false'}, {js(n.get('at'))})"
        return f"({a} {op} {b})"

    def call(self, n: dict, env: dict) -> str:
        fn, args = n["fn"], n["args"]
        if fn == "has":
            target = args[0]
            if target["k"] == "me":
                return f"({self.ex({**target, 'type': {**(target.get('type') or {}), 'optional': True}}, env)} !== null)"
            of = target["of"]
            okind = (of.get("type") or {}).get("kind")
            obj = self.ex(of, env)
            if okind == "entity":
                return f'((await load(store, "{of["type"]["name"]}", {obj})).{target["name"]} !== null)'
            if okind == "struct":
                return f"({obj}!.{target['name']} !== null)"
            return f"({obj}.{target['name']} !== null)"
        xs = [self.ex(a, env) for a in args]
        if fn in ("days", "hours", "minutes"):
            unit = {"days": "DAY", "hours": "HOUR", "minutes": "MINUTE"}[fn]
            return f"span({xs[0]}, {unit}, {js(fn)}, {js(n.get('at'))})"
        if fn == "size":
            return f"{xs[0]}.length"
        if fn == "date":
            return f"dateOf({xs[0]}, {js(self.ir['project'].get('timezone') or 'UTC')})"
        if fn == "consecutive":
            return f"consecutive({xs[0]})"
        if fn == "all_distinct":
            return f"allDistinct({xs[0]}{', true' if self.elem_ci(args[0]) else ''})"
        if fn == "same_elements":
            return f"sameElements({xs[0]}, {xs[1]}{', true' if self.elem_ci(args[0]) else ''})"
        raise ValueError(f"cannot compile function {fn}")

    # Reads.

    def read(self, sel: dict, env: dict) -> str:
        entity, mode = sel["entity"], sel["mode"]
        row = ident(sel["row"])
        inner = {**env, sel["row"]: row}
        where = f"async ({row}) => {self.ex(sel['where']['ast'], inner)}" if "where" in sel else "null"
        query, rest, ordered = "null", None, False
        if self.orm:
            query, plan = self.orm.read(sel, lambda ast: self.ex(ast, env))
            rest = f"async ({row}) => {self.ex(plan['rest'], inner)}" if plan["rest"] else "null"
            ordered = plan["ordered"]
        keys = []
        for o in sel.get("order_by") or []:
            key = self.ex(o["expr"]["ast"], inner)
            ci = "true" if self.is_ci(o["expr"]["ast"]) else "false"
            keys.append(f"{{ key: async ({row}) => {key}, desc: {js(o['desc'])}, ci: {ci} }}")
        q = (f"{{ query: {query}, ordered: {js(ordered)}, where: {where}, rest: {rest or "null"}, "
             f"order: [{', '.join(keys)}] }}")
        if mode == "one":
            return f'(await readOne(store, "{entity}", {q}))'
        if sel.get("page"):  # the last step of a page<E> query: its inputs are after and limit
            pages = "null"
            if self.orm:
                first, after = (self.orm.page(sel, lambda ast: self.ex(ast, env), a) for a in (False, True))
                if first and after:
                    pages = f"{{ first: {first}, after: {after} }}"
            return f'(await readPage(store, "{entity}", {q}, input.after, input.limit, {pages}))'
        call = f'(await readAll(store, "{entity}", {q}))'
        if mode == "all":
            return call
        if mode == "count":
            return f"{call}.length"
        if mode == "exists":
            return f"({call}.length > 0)"
        if mode == "none":
            return f"({call}.length === 0)"
        raise ValueError(mode)

    # Steps.

    def steps(self, steps: list, env: dict, depth: int) -> list[str]:
        pad = "  " * depth
        out = []
        env = dict(env)
        for s in steps:
            op = s["op"]
            out.append(f"{pad}// {s['at']}")
            out.append(f"{pad}ctx.step = {js(s['at'])};")
            if op == "let":
                value = self.read(s["read"], env) if "read" in s else self.ex(s["value"]["ast"], env)
                name = ident(s["name"])
                out.append(f"{pad}const {name} = {value};")
                env[s["name"]] = name
            elif op == "require":
                out.append(f"{pad}if (!({self.ex(s['cond']['ast'], env)})) throw new SpecError({js(s['error'])}, {js(s['at'])}, {js(s['at'])});")
            elif op == "if":
                out.append(f"{pad}if ({self.ex(s['cond']['ast'], env)}) {{")
                out += self.steps(s["then"], env, depth + 1)
                if s["else"]:
                    out.append(f"{pad}}} else {{")
                    out += self.steps(s["else"], env, depth + 1)
                out.append(f"{pad}}}")
            elif op == "create":
                values = ", ".join(f"{f}: {self.ex(e['ast'], env)}" for f, e in s["set"].items())
                call = f'await store.insert("{s["entity"]}", await {self.ns}new{s["entity"]}(store, {{ {values} }}, {js(s["at"])}))'
                if "bind" in s:
                    name = ident(s["bind"])
                    out.append(f'{pad}const {name} = ({call}) as Id<"{s["entity"]}">;')
                    env[s["bind"]] = name
                else:
                    out.append(f"{pad}{call};")
            elif op == "update" and "read" in s:
                # every record of the read (read once, before the first change); set sees it as the row
                sel = {**s["read"], "mode": "all"}
                row = ident(sel["row"])
                inner = {**env, sel["row"]: row}
                values = ", ".join(f"{f}: {self.ex(e['ast'], inner)}" for f, e in s["set"].items())
                clears = "".join(f", {f}: null" for f in s.get("clear") or [])
                out.append(f"{pad}for (const {row} of {self.read(sel, env)}) {{")
                out.append(f'{pad}  await store.update("{sel["entity"]}", {row}, {{ ...(await {self.ns}patch{sel["entity"]}(store, {{ {values} }}, {js(s["at"])})){clears} }});')
                out.append(f"{pad}}}")
            elif op == "update":
                entity = s["target"]["type"]["name"]
                target = self.ex(s["target"]["ast"], env)
                if s.get("only_present"):
                    out.append(f"{pad}const patch: Record<string, unknown> = {{}};")
                    for f, e in s["set"].items():
                        v = self.ex(e["ast"], env)
                        out.append(f"{pad}if ({v} !== null) patch.{f} = {v};")
                    out.append(f'{pad}await store.update("{entity}", ({target})!, await {self.ns}patch{entity}(store, patch, {js(s["at"])}));')
                else:
                    values = ", ".join(f"{f}: {self.ex(e['ast'], env)}" for f, e in s["set"].items())
                    clears = "".join(f", {f}: null" for f in s.get("clear") or [])
                    out.append(f'{pad}await store.update("{entity}", ({target})!, {{ ...(await {self.ns}patch{entity}(store, {{ {values} }}, {js(s["at"])})){clears} }});')
            elif op == "apply" and "read" in s:
                sel = {**s["read"], "mode": "all"}
                out.append(f"{pad}for (const id of {self.read(sel, env)}) await {self.fns}{self.transition_fn(s['entity'], s['transition'])}(ctx, id);")
            elif op == "apply":
                target = self.ex(s["target"]["ast"], env)
                out.append(f"{pad}await {self.fns}{self.transition_fn(s['entity'], s['transition'])}(ctx, ({target})!);")
            elif op == "delete":
                if "read" in s:
                    sel = {**s["read"], "mode": "all"}
                    out.append(f'{pad}for (const id of {self.read(sel, env)}) await store.remove("{sel["entity"]}", id);')
                else:
                    entity = s["target"]["type"]["name"]
                    out.append(f'{pad}await store.remove("{entity}", ({self.ex(s["target"]["ast"], env)})!);')
            elif op == "emit":
                fields = self.ir["events"][s["event"]]["fields"]
                parts = []
                for f, e in s["with"].items():
                    v = self.ex(e["ast"], env)
                    if f in (s.get("check") or []):  # the event's type checks the value (D51)
                        spec = fields[f]
                        v = (f"(await outgoing({js(spec['at'])}, async () => "
                             f"{self.check(spec['type'], spec.get('constraints'), v, js(f))}))")
                    parts.append(f"{f}: {v}")
                out.append(f'{pad}emit({{ type: "{s["event"]}", {", ".join(parts)} }});')
            elif op == "return":
                value = self.read(s["read"], env) if "read" in s else self.ex(s["value"]["ast"], env)
                if s.get("check") and getattr(self, "returns", None):  # the output's type checks the value (D51)
                    value = f"(await outgoing({js(s['at'])}, async () => {self.check(self.returns, None, value, js('output'))}))"
                out.append(f"{pad}return {value};")
        return out

    # Files.

    def model(self) -> str:
        ir = self.ir
        self.ns, self.fns = "", ""
        L = [
            f"// @generated by sic ({PACK}) from the IR. Do not edit: change the spec.",
            'import { SpecError, MemoryStore, eq, text, day, email, integer, number, boolean, time, oneOf, list, optional, ref, prefetched, located } from "./runtime.ts";',
            'import type { Id, Timestamp, Duration, Store, Reference, Event, Engine } from "./runtime.ts";',
            'import type { Observe } from "./observe.ts";',
            *self.orm_imports(),
            "",
        ]
        for name, t in sorted(ir["types"].items()):
            L.append(f"// {t['at']}")
            if t["kind"] == "alias":
                L.append(f"export type {name} = {self.ts_type(t['base'])};")
                L.append(f"export async function check{name}(store: Store, v: unknown, where: string): Promise<{name}> {{")
                L.append(f"  return {self.check(t['base'], t.get('constraints'), 'v', 'where')};")
                L.append("}")
            elif t["kind"] == "enum":
                L.append(f"export type {name} = {' | '.join(js(v) for v in t['values'])};")
            else:
                L.append(f"export interface {name} {{")
                for f, spec in t["fields"].items():
                    L.append(f"  {f}: {self.ts_type(spec['type'])};")
                L.append("}")
                L.append(f"export async function check{name}(store: Store, v: unknown, where: string): Promise<{name}> {{")
                L.append(f'  if (typeof v !== "object" || v === null) throw new SpecError("invalid_input", `${{where}} is not a {name}`);')
                L.append("  const o = v as Record<string, unknown>;")
                L.append("  return {")
                for f, spec in t["fields"].items():
                    L.append(f"    {f}: {self.check(spec['type'], spec.get('constraints'), f'o.{f} ?? null', f'`${{where}}.{f}`')},")
                L.append("  };")
                L.append("}")
            L.append("")
        for name, e in ir["entities"].items():
            L.append(f"// {e.get('at', 'built-in')}")
            if "states" in e:
                L.append(f"export type {name}State = {' | '.join(js(v) for v in e['states']['values'])};")
            L.append(f"export interface {name} {{")
            L.append(f'  id: Id<"{name}">;')
            for f, spec in e["fields"].items():
                L.append(f"  {f}: {self.ts_type(spec['type'])};")
            if "states" in e:
                L.append(f"  state: {name}State;")
            L.append("}")
            # new<Entity>: every field, defaults, initial state.
            L.append(f"export async function new{name}(store: Store, v: Record<string, unknown>, where: string, state?: string): Promise<Record<string, unknown>> {{")
            L.append("  return {")
            for f, spec in e["fields"].items():
                src = f"v.{f} ?? null"
                if "default" in spec:
                    src = f'("{f}" in v ? v.{f} ?? null : {js(spec["default"])})'
                L.append(f"    {f}: {self.located(spec, self.check(spec['type'], spec.get('constraints'), src, f'`${{where}}.{f}`'))},")
            if "states" in e:
                L.append(f"    state: {self.located(e, f'oneOf(state ?? {js(e['states']['initial'])}, {js(e['states']['values'])} as const, `${{where}}.state`)')},")
            L.append("  };")
            L.append("}")
            L.append(f"export async function patch{name}(store: Store, v: Record<string, unknown>, where: string): Promise<Record<string, unknown>> {{")
            L.append("  const out: Record<string, unknown> = {};")
            for f, spec in e["fields"].items():
                L.append(f'  if ("{f}" in v) out.{f} = {self.located(spec, self.check(spec["type"], spec.get("constraints"), f"v.{f} ?? null", f"`${{where}}.{f}`"))};')
            L.append("  return out;")
            L.append("}")
            L.append("")
        L.append("export interface Tables {")
        for name in ir["entities"]:
            L.append(f"  {name}: {name};")
        L.append("}")
        L.append("")
        L.append("export async function load<K extends keyof Tables>(store: Store, entity: K, id: number | null): Promise<Tables[K]> {")
        L.append("  return (await store.get(entity, id)) as unknown as Tables[K];")
        L.append("}")
        L.append("")
        refs = []
        for name, e in ir["entities"].items():
            for f, spec in e["fields"].items():
                t = spec["type"]
                if t["kind"] == "entity":
                    refs.append({"from": name, "field": f, "to": t["name"], "many": False,
                                 "onDelete": spec.get("on_delete", "restrict"), "at": spec.get("at")})
                elif t["kind"] == "list" and t["of"]["kind"] == "entity":
                    refs.append({"from": name, "field": f, "to": t["of"]["name"], "many": True,
                                 "onDelete": "clear", "at": spec.get("at")})
        L.append(f"export const references: Reference[] = {js(refs)};")
        L.append("/** The entities whose ids must not follow the order of creation (D40). */")
        L.append(f"export const unlinkable: string[] = {js(sorted(n for n, e in ir['entities'].items() if e.get('unlinkable')))};")
        L.append("")
        # Constraints at the end of every transaction.
        L.append("/** At the end of a transaction, those that read an entity it wrote (all, without written). */")
        L.append("export async function checkConstraints(store: Store, written?: ReadonlySet<string>): Promise<void> {")
        L.append("  const wrote = (reads: string[]) => !written || reads.some((e) => written.has(e));")

        def guard(c: dict) -> str:
            reads = c.get("reads")
            return "true" if reads is None else f"wrote({js(reads)})"
        for name, e in ir["entities"].items():
            row = ident(e.get("row", "user"))
            for u in e.get("unique") or []:
                fields_ = u["fields"]
                ci = [self.is_ci({"k": "field", "of": {"type": {"kind": "entity", "name": name}}, "name": f,
                                  "type": e["fields"][f]["type"]}) for f in fields_]
                error = f'throw new SpecError("conflict", "two {name} with the same {", ".join(fields_)}", {js(u.get("at"))});'
                L.append(f"  if ({guard(u)}) {{ // {name}: unique ({', '.join(fields_)}){' where ' + u['where']['src'] if 'where' in u else ''}")
                sql = self.orm.unique(name, u, e.get("row", "user")) if self.orm else None
                pad = "    "
                if sql:
                    L.append("    if (store.db) {")
                    L.append(f"      if ((await store.query({sql})).length > 0) {error}")
                    L.append("    } else {")
                    pad = "      "
                L.append(f"{pad}const seen: unknown[][] = [];")
                L.append(f'{pad}for (const {row} of (await store.ids("{name}")) as Id<"{name}">[]) {{')
                if "where" in u:
                    L.append(f"{pad}  if (!({self.ex(u['where']['ast'], {e.get('row', 'user'): row})})) continue;")
                L.append(f'{pad}  const r = await load(store, "{name}", {row});')
                L.append(f"{pad}  const key = [{', '.join('r.' + f for f in fields_)}];")
                L.append(f"{pad}  const ci = {js(ci)};")
                L.append(f"{pad}  if (seen.some((k) => k.every((x, i) => eq(x, key[i], ci[i])))) {error}")
                L.append(f"{pad}  seen.push(key);")
                L.append(f"{pad}}}")
                if sql:
                    L.append("    }")
                L.append("  }")
            for iname, inv in (e.get("invariants") or {}).items():
                error = f'throw new SpecError("invalid_input", "{name} breaks {iname}", {js(inv.get("at"))});'
                sql = self.orm.invariant(name, inv["ast"], e["row"]) if self.orm else None
                L.append(f"  if ({guard(inv)}) {{ // {name}: invariant {iname}")
                if sql:
                    L.append(f"    if (store.db && (await store.query({sql})).length > 0) {error}")
                loop = f'for (const {row} of (await store.ids("{name}")) as Id<"{name}">[]) {{'
                L.append(f"    if (!store.db) {loop}" if sql else f"    {loop}")
                L.append(f"      if (!({self.ex(inv['ast'], {e['row']: row})})) {error}")
                L.append("    }")
                L.append("  }")
        L.append("}")
        L.append("")
        # Events.
        for name, ev in ir["events"].items():
            L.append(f"// {ev['at']}")
            L.append(f"export interface {name}Event extends Event {{")
            L.append(f'  type: "{name}";')
            for f, spec in ev["fields"].items():
                L.append(f"  {f}: {self.ts_type(spec['type'])};")
            L.append("}")
        L.append("")
        # Integrations.
        L.append("export interface Integrations {")
        for name in ir["integrations"]:
            L.append(f"  {name}: {name};")
        L.append("}")
        for name, integ in ir["integrations"].items():
            L.append(f"// {integ['at']}")
            L.append(f"export interface {name} {{")
            for a, spec in integ["actions"].items():
                params = ", ".join(f"{p}: {self.ts_type(ps['type'])}" for p, ps in spec["input"].items())
                L.append(f"  {a}({params}): Promise<{self.ts_type(spec['output'])}>;")
            L.append("}")
        L.append("")
        L.append("/** No integration is bound: every call fails, and on_failure decides. */")
        L.append("export const unbound: Integrations = {")
        for name, integ in ir["integrations"].items():
            L.append(f"  {name}: {{")
            for a in integ["actions"]:
                L.append(f'    {a}: async () => {{ throw new Error("{name}.{a} is not bound"); }},')
            L.append("  },")
        L.append("};")
        L.append("")
        L.append("export abstract class Base implements Engine {")
        L.append("  store: Store;")
        L.append("  integrations: Integrations;")
        L.append("  /** The project's observer (observe.ts): given by the Service. */")
        L.append("  observe: Observe | null = null;")
        L.append("  constructor(store: Store = new MemoryStore(references, unlinkable), integrations: Integrations = unbound) {")
        L.append("    this.store = store;")
        L.append("    this.integrations = integrations;")
        L.append("  }")
        L.append("  checkConstraints(store: Store, written?: ReadonlySet<string>): Promise<void> {")
        L.append("    return checkConstraints(store, written);")
        L.append("  }")
        L.append("  abstract react(event: Event, now: Timestamp): Promise<void>;")
        L.append("  /** Test data: a record written directly, as `given` does. */")
        L.append("  async seed<K extends keyof Tables>(entity: K, values: Record<string, unknown>, state?: string): Promise<Id<K>> {")
        L.append("    const make: Record<string, (v: Record<string, unknown>) => Promise<Record<string, unknown>>> = {")
        for name in ir["entities"]:
            L.append(f'      {name}: (v) => new{name}(this.store, v, "given", state),')
        L.append("    };")
        L.append("    return (await this.store.insert(entity, await make[entity](values))) as Id<K>;")
        L.append("  }")
        L.append("}")
        L.append("")
        units = [u for u in ("DAY", "HOUR", "MINUTE") if any(f", {u}, " in line for line in L)]
        units += [f for f in ("span", "inRange") if any(f"{f}(" in line for line in L[2:])]
        if units:
            L[1] = L[1].replace(" } from", ", " + ", ".join(units) + " } from")
        return "\n".join(L) + "\n"

    def app(self) -> str:
        ir = self.ir
        self.ns, self.fns = "M.", ""
        L = [
            f"// @generated by sic ({PACK}) from the IR. Do not edit: change the spec.",
            "import {",
            "  SpecError, transaction, reacting, readAll, readOne, readPage, eq, includes, compareText, textHas, dateOf, mine, permitted, sameElements, allDistinct,",
            "  consecutive, idiv, every, some, exactlyOne, map, filter, callIntegration, DAY, HOUR, MINUTE, span, inRange,",
            "  text, day, email, integer, number, boolean, time, oneOf, list, optional, ref, prefetched, located, outgoing,",
            '} from "./runtime.ts";',
            'import type { Id, Page, Timestamp, Duration, Event } from "./runtime.ts";',
            'import { Base, load } from "./model.ts";',
            'import * as M from "./model.ts";',
            *self.orm_imports(),
        ]
        for name in sorted(ir["logic"]):
            L.append(f'import {{ implementation as {name}Implementation }} from "./logic/{name}.ts";')
        L += [
            "",
            "export interface Ctx {",
            "  app: App;",
            '  me: Id<"User"> | null;',
            "  now: Timestamp;",
            "  /** The spec line of the step running: where an unexpected error comes from. */",
            "  step?: string | null;",
            "}",
            "",
        ]
        base_env = {"me": "ctx.me!", "now": "ctx.now"}
        # Rules.
        for name, r in ir["rules"].items():
            params = ", ".join(f"{ident(p)}: {self.ts_type(s['type'])}" for p, s in r["params"].items())
            env = {**base_env, **{p: ident(p) for p in r["params"]}}
            L.append(f"// {r['at']}: rule {name}")
            L.append(f"export async function {camel(name)}(ctx: Ctx, {params}): Promise<boolean> {{")
            L.append("  const store = ctx.app.store;")
            L.append(f"  return {self.ex(r['expr']['ast'], env)};")
            L.append("}")
            L.append("")
        # Logic: requires checked here, the body comes from the lockfile.
        for name, lg in ir["logic"].items():
            params = ", ".join(f"{ident(p)}: {self.ts_type(s['type'])}" for p, s in lg["input"].items())
            L.append(f"// {lg['at']}: logic {name}")
            L.append(f"export async function {name}(ctx: Ctx, {params}): Promise<{self.ts_type(lg['output'])}> {{")
            L.append("  const store = ctx.app.store;")
            L.append("  const input = {")
            for p, s in lg["input"].items():
                L.append(f"    {p}: {self.located(s, self.check(s['type'], s.get('constraints'), ident(p), js('input.' + p)))},")
            L.append("  };")
            env = {"input": "input"}
            for rname, e in lg["requires"].items():
                L.append(f"  if (!({self.ex(e['ast'], env)})) throw new SpecError(\"invalid_input\", {js(name + ': requires ' + rname)}, {js(e.get('at'))});")
            # a fragment that fails (an exception, not a rule of the spec) is a bug of the
            # generated code too: the error names the logic's line, the cause keeps the stack
            L.append(f"  const output = await {name}Implementation(input, <K extends keyof M.Tables>(entity: K, id: number | null) => load(store, entity, id))")
            L.append(f"    .catch((e: unknown) => {{ throw e instanceof SpecError ? e : Object.assign(new SpecError(\"internal\", {js(name + ' failed')}, {js(lg['at'])}), {{ cause: e }}); }});")
            # the guarantees, checked on every result: a fragment that breaks one is a bug of
            # the generated code, with the guarantee's line (docs/autofix.md)
            genv = {"input": "input", "output": "output"}
            for gname, g in lg["guarantees"].items():
                L.append(f"  if (!({self.ex(g['ast'], genv)})) throw new SpecError(\"internal\", {js(name + ' broke its guarantee ' + gname)}, {js(g.get('at'))});")
            L.append("  return output;")
            L.append("}")
            L.append("")
        # Transitions.
        for ename, e in ir["entities"].items():
            for tname, t in ((e.get("states") or {}).get("transitions") or {}).items():
                fn = self.transition_fn(ename, tname)
                row = ident(e["row"])
                env = {**base_env, e["row"]: row}
                L.append(f"// {e['at']}: transition {ename}.{tname}")
                L.append(f'export async function {fn}(ctx: Ctx, {row}: Id<"{ename}">): Promise<void> {{')
                L.append("  const store = ctx.app.store;")
                L.append(f'  const current = (await load(store, "{ename}", {row})).state;')
                L.append(f"  if (!{js(t['from'])}.includes(current)) {{")
                L.append(f'    throw new SpecError("invalid_transition", `{tname} from ${{current}}`, {js(t.get("at"))});')
                L.append("  }")
                values = ", ".join(f"{f}: {self.ex(x['ast'], env)}" for f, x in t["set"].items())
                clears = "".join(f", {f}: null" for f in t["clear"])
                L.append(f'  await store.update("{ename}", {row}, {{ state: {js(t["to"])}, ...(await {self.ns}patch{ename}(store, {{ {values} }}, "{e["at"]}")){clears} }});')
                L.append("}")
                L.append("")
        # Operations and queries.
        for name, op in ir["operations"].items():
            L += self.operation(name, op, base_env)
        # Reactions.
        for name, r in ir["reactions"].items():
            ev = r["on_event"]
            L.append(f"// {r['at']}: reaction {name}")
            L.append(f"export async function {name}(ctx: Ctx, event: M.{ev}Event): Promise<void> {{")
            L.append("  return transaction(ctx.app, ctx.now, async (emit) => {")
            L.append("    const store = ctx.app.store;")
            L += self.steps(r["steps"], {"now": "ctx.now", "event": "event"}, 2)
            L.append("    void emit;")
            L.append(f"  }}, {self.unit('reaction', name, r)}, ctx);")
            L.append("}")
            L.append("")
        # Schedules.
        for name, s in ir["schedules"].items():
            when = f" at {s['time']}" if s.get("time") else ""
            L.append(f"// {s['at']}: schedule {name}, every {s['every']['n']} {s['every']['unit']}{when}")
            L.append(f"export async function {name}(ctx: Ctx): Promise<void> {{")
            L.append("  return transaction(ctx.app, ctx.now, async (emit) => {")
            L.append("    const store = ctx.app.store;")
            L += self.steps(s["steps"], {"now": "ctx.now"}, 2)
            L.append("    void emit;")
            L.append(f"  }}, {self.unit('schedule', name, s)}, ctx);")
            L.append("}")
            L.append("")
        L.append("export class App extends Base {")
        L.append("  async react(event: Event, now: Timestamp): Promise<void> {")
        L.append("    const ctx: Ctx = { app: this, me: null, now };")
        for name, r in ir["reactions"].items():
            L.append(f'    if (event.type === "{r["on_event"]}") await reacting({js(name)}, {js(r["at"])}, () => {name}(ctx, event as M.{r["on_event"]}Event));')
        L.append("    void ctx;")
        L.append("  }")
        L.append("}")
        L.append("")
        return "\n".join(L) + "\n"

    def operation(self, name: str, op: dict, base_env: dict) -> list[str]:
        L = []
        out_t = self.ts_type(op["output"]) if op.get("output") else "void"
        L.append(f"// {op['at']}: {op['kind']} {name}{' (from crud ' + op['origin']['crud'] + ')' if op.get('origin') else ''}")
        L.append(f"// errors: {', '.join(op['errors'])}")
        L.append(f"export interface {name}Input {{")
        for p, s in op["input"].items():
            opt = "?" if s["type"].get("optional") or "default" in s else ""
            L.append(f"  {p}{opt}: {self.ts_type(s['type'])};")
        L.append("}")
        L.append(f"export async function {name}(ctx: Ctx, raw: {name}Input): Promise<{out_t}> {{")
        L.append(f"  return {name}Then(ctx, raw, async (out) => out);")
        L.append("}")
        L.append("/** The same, with view(output) run inside the transaction (the Service reads records there). */")
        L.append(f"export async function {name}Then<V>(ctx: Ctx, raw: {name}Input, view: (out: {out_t}) => Promise<V>): Promise<V> {{")
        L.append("  return transaction(ctx.app, ctx.now, async (emit) => {")
        L.append("    const store = ctx.app.store;")
        L.append("    const input = {")
        for p, s in op["input"].items():
            src = f"raw.{p} ?? null"
            if "default" in s:
                src = f"raw.{p} ?? {js(s['default'])}"
            L.append(f"      {p}: {self.located(s, self.check(s['type'], s.get('constraints'), src, js('input.' + p)))},")
        L.append("    };")
        allow = op["allow"]
        env = {**base_env, "input": "input"}
        if allow["kind"] == "authenticated":
            L.append(f'    if (ctx.me === null) throw new SpecError("forbidden", "no user", {js(allow.get("at"))});')
        elif allow["kind"] == "expr":
            L.append(f"    if (ctx.me === null || !({self.ex(allow['expr']['ast'], env)})) throw new SpecError(\"forbidden\", {js(op['at'])}, {js(allow.get('at'))});")
        L.append(f"    const out = await (async (): Promise<{out_t}> => {{")
        self.returns = op.get("output")
        L += ["  " + line for line in self.steps(op["steps"], env, 2)]
        self.returns = None
        L.append("      void emit; void input;")
        if out_t != "void":
            L.append(f'      throw new Error("{name} ended without return");')
        L.append("    })();")
        L.append("    return view(out);")
        read_only = ", true" if op["kind"] == "query" else ""
        L.append(f"  }}, {self.unit(op['kind'], name, op)}, ctx{read_only});")
        L.append("}")
        L += self.allowed(name, op, base_env)
        L.append("")
        return L

    def allowed(self, name: str, op: dict, base_env: dict) -> list[str]:
        """The permission alone, on the inputs it reads (the contract's `allowed`)."""
        perm = op.get("permission") or op["allow"]
        needs = contract.permission_inputs(op)
        L = [f"/** Whether the user may {name}: its permission alone, on the inputs it reads. */",
             f"export async function {name}Allowed(ctx: Ctx, raw: Partial<{name}Input>): Promise<boolean> {{",
             "  return transaction(ctx.app, ctx.now, async () => {",
             "    const store = ctx.app.store;",
             "    const input = {"]
        for p in needs:
            s = op["input"][p]
            src = f"raw.{p} ?? null" if "default" not in s else f"raw.{p} ?? {js(s['default'])}"
            L.append(f"      {p}: {self.located(s, self.check(s['type'], s.get('constraints'), src, js('input.' + p)))},")
        L.append("    };")
        L.append("    void store; void input;")
        if perm["kind"] == "anyone":
            L.append("    return true;")
        elif perm["kind"] == "authenticated":
            L.append("    return ctx.me !== null;")
        else:
            L.append(f"    return ctx.me !== null && await permitted(async () => !!({self.ex(perm['expr']['ast'], {**base_env, 'input': 'input'})}));")
        L.append("  }, null, undefined, true);")
        L.append("}")
        return L

    def tests(self) -> str:
        ir = self.ir
        self.ns, self.fns = "M.", "A."
        L = [
            f"// @generated by sic ({PACK}): the spec's examples. Run with node --test.",
            'import { test } from "node:test";',
            'import assert from "node:assert/strict";',
            "import {",
            "  SpecError, timestamp, readAll, readOne, eq, includes, compareText, textHas, dateOf, mine, permitted, sameElements, allDistinct,",
            "  consecutive, idiv, every, some, exactlyOne, map, filter, DAY, HOUR, MINUTE, span, inRange,",
            '} from "./runtime.ts";',
            'import { load } from "./model.ts";',
            'import * as M from "./model.ts";',
            'import * as A from "./app.ts";',
            *self.orm_imports(),
            "",
            *self.open(),
            "",
            "async function expectError(run: () => Promise<unknown>, code: string, at: string): Promise<void> {",
            "  try {",
            "    await run();",
            "  } catch (e) {",
            "    if (e instanceof SpecError && e.code === code) return;",
            "    assert.fail(`${at}: expected error ${code}, got ${e instanceof SpecError ? e.code + ' ' + e.detail : e}`);",
            "  }",
            "  assert.fail(`${at}: expected error ${code}, but it succeeded`);",
            "}",
            "",
        ]
        for ex in ir["examples"]:
            L.append(f"// {ex['at']}")
            L.append(f"test({js(ex['name'])}, async () => {{")
            L.append("  const app = await open();")
            L.append("  const store = app.store;")
            L.append("  try {")
            body_start = len(L)
            names = {}
            for g in ex["given"]:
                entity = g["create"]
                fields = ir["entities"][entity]["fields"]
                vals = ", ".join(f"{k}: {self.data(fields[k]['type'], v, names)}"
                                 for k, v in g["set"].items() if k != "state")
                state = g["set"].get("state")
                var = ident(g["as"])
                L.append(f'  const {var} = await app.seed("{entity}", {{ {vals} }}{", " + js(state) if state else ""}); // {g["at"]}')
                names[g["as"]] = var
            L.append("  await app.checkConstraints(store);")
            now = ex.get("now", "2026-01-01T00:00:00Z")
            me = names[ex["actor"]] if "actor" in ex else "null"
            L.append(f"  const ctx: A.Ctx = {{ app, me: {me}, now: timestamp({js(now)}) }};")
            when = ex["when"]
            if "schedule" in when:
                call = f"A.{when['schedule']}(ctx)"
                has_output = False
            elif when["kind"] == "logic":
                decl = ir["logic"][when["call"]]
                args = ", ".join(self.data(s["type"], when["with"].get(p), names) for p, s in decl["input"].items())
                call = f"A.{when['call']}(ctx, {args})"
                has_output = True
            else:
                op = ir["operations"][when["call"]]
                args = ", ".join(f"{p}: {self.data(op['input'][p]['type'], v, names)}" for p, v in when["with"].items())
                call = f"A.{when['call']}(ctx, {{ {args} }})"
                has_output = op.get("output") is not None
            then = ex["then"]
            if "error" in then:
                L.append(f"  await expectError(() => {call}, {js(then['error'])}, {js(ex['at'])});")
            else:
                L.append(f"  {'const output = ' if has_output else ''}await {call};")
                env = {**{k: v for k, v in names.items()}, "now": "ctx.now", "me": "ctx.me!"}
                if has_output:
                    env["output"] = "output"
                for c in then["checks"]:
                    if "expect" in c:
                        L.append(f"  assert.ok({self.ex(c['expect']['ast'], env)}, {js(c['at'] + ': expect ' + c['expect']['src'])});")
                    else:
                        sel = {**c["read"], "mode": "count" if c["check"] == "count" else c["check"]}
                        if c["check"] == "count":
                            L.append(f"  assert.equal({self.read(sel, env)}, {c['equals']}, {js(c['at'])});")
                        else:
                            L.append(f"  assert.ok({self.read(sel, env)}, {js(c['at'] + ': ' + c['check'])});")
            L[body_start:] = ["  " + line for line in L[body_start:]]
            L.append("  } finally {")
            L.append("    await store.close();")
            L.append("  }")
            L.append("});")
            L.append("")
        return "\n".join(L) + "\n"

    def orm_imports(self) -> list[str]:
        if not self.orm:
            return []
        return ['import * as orm from "drizzle-orm";',
                'import { alias } from "drizzle-orm/pg-core";',
                'import * as D from "./drizzle.ts";',
                'import * as S from "./schema.ts";']

    def open(self) -> list[str]:
        if not self.orm:
            return ["async function open(): Promise<A.App> {", "  return new A.App();", "}"]
        return [
            "/** The memory store, or a new Postgres schema when SIC_DATABASE_URL is set. */",
            "async function open(): Promise<A.App> {",
            "  const url = process.env.SIC_DATABASE_URL;",
            "  if (!url) return new A.App();",
            "  return new A.App(await D.DrizzleStore.scratch(url, S, S.tables, M.references));",
            "}",
        ]

    def data(self, t: dict, v, names: dict) -> str:
        if v is None:
            return "null"
        k = t["kind"]
        if k == "entity":
            return names[v]
        if k == "list":
            return "[" + ", ".join(self.data(t["of"], x, names) for x in v) + "]"
        if k == "struct":
            fields = self.ir["types"][t["name"]]["fields"]
            return "{ " + ", ".join(f"{f}: {self.data(fields[f]['type'], x, names)}" for f, x in v.items()) + " }"
        if k == "scalar" and t["name"] == "Timestamp":
            return f"timestamp({js(v)})"
        return js(v)


def generate(ir: dict, fragments: dict[str, str], native: frozenset[str] = frozenset(),
             migrations: tuple[tuple[str, str], ...] = ()) -> dict[str, str]:
    """native: the paths of the project's own files (native/typescript, docs/native.md),
    which sic copies next to these: driver.ts binds serve.ts, the project's transport,
    for the screens' gate.
    migrations: the project's (stem, SQL), in order (docs/migrations.md): they go to
    ./drizzle in the format drizzle-kit migrate reads; applying them is the project's deploy."""
    g = Gen(ir, fragments)
    pg = g.orm is not None
    v = drizzle_pack.VERSIONS
    files = {
        "runtime.ts": runtime("runtime.ts"),
        "observe.ts": runtime("observe.ts"),
        "service.ts": runtime("service.ts"),
        "drive.ts": runtime("drive.ts"),
        "model.ts": g.model(),
        "app.ts": g.app(),
        "calls.ts": calls(ir),
        "driver.ts": driver_ts(ir, pg, native),
        "examples.test.ts": g.tests(),
        "package.json": json.dumps({
            "name": ir["project"].get("name", "app"), "private": True, "type": "module",
            "scripts": {"test": "node --test", "typecheck": "tsc -p .", "driver": "node driver.ts"},
            "dependencies": {**({"drizzle-orm": v["drizzle-orm"], "pg": v["pg"]} if pg else {})},
            "devDependencies": {"typescript": TOOLCHAIN["typescript"], "@types/node": TOOLCHAIN["@types/node"],
                                **({"drizzle-kit": v["drizzle-kit"], "@types/pg": v["@types/pg"]} if pg else {})},
        }, indent=2) + "\n",
        "tsconfig.json": json.dumps({
            "compilerOptions": {
                "target": TOOLCHAIN["es"], "module": "nodenext", "moduleResolution": "nodenext",
                "strict": True, "noEmit": True, "allowImportingTsExtensions": True,
                "erasableSyntaxOnly": True, "verbatimModuleSyntax": True, "types": ["node"],
                "skipLibCheck": True,
            },
            "include": ["*.ts", "logic/*.ts", *sorted({f"{p.rsplit('/', 1)[0]}/*.ts" for p in native if "/" in p})],
        }, indent=2) + "\n",
    }
    if pg:
        files["schema.ts"] = g.orm.schema()
        files["drizzle.config.ts"] = g.orm.config()
        files["drizzle.ts"] = runtime("drizzle.ts")
        for stem, text in migrations:
            files[f"drizzle/{stem}.sql"] = text
        if migrations:
            # drizzle-kit migrate (drizzle-orm's migrator) applies the entries after the last
            # one the database has (its `when`): here the number of the migration
            files["drizzle/meta/_journal.json"] = json.dumps({
                "version": "7", "dialect": "postgresql",
                "entries": [{"idx": i, "version": "7", "when": int(stem[:4]), "tag": stem, "breakpoints": False}
                            for i, (stem, _) in enumerate(migrations)],
            }, indent=2) + "\n"
    for name, source in sorted(fragments.items()):
        files[f"logic/{name}.ts"] = source
    return files


# The service (targets/driver/contract.py) and its driver.

def calls(ir: dict) -> str:
    L = [
        f"// @generated by sic ({PACK}, {contract.PACK}) from the IR. Do not edit: change the spec.",
        'import { Service } from "./service.ts";',
        'import type { Calls, Ctx, Options, Schedule } from "./service.ts";',
        'import type { Id } from "./runtime.ts";',
        'import type { Tables } from "./model.ts";',
        'import * as A from "./app.ts";',
        "",
        "const ctx = (c: Ctx<A.App>): A.Ctx => ({ app: c.app, me: c.me as Id<\"User\"> | null, now: c.now });",
        "",
        "export const calls: Calls<A.App> = {",
        "  calls: [",
    ]
    for r in contract.calls(ir):
        n = r["name"]
        L.append(f"    // {ir['operations'][n]['at']}")
        L.append(f"    {{ name: {js(n)}, kind: {js(r['kind'])}, input: {js(r['input'])}, output: {js(r['output'])},")
        L.append(f"      errors: {js(r['errors'])},{' unlinkable: true,' if ir['operations'][n].get('unlinkable') else ''}")
        L.append(f"      run: (c, raw, view) => A.{n}Then(ctx(c), raw as unknown as A.{n}Input, view) }},")
    L.append("  ],")
    L.append("  allowed: [")
    for r in contract.allowed(ir):
        n = r["name"]
        L.append(f"    {{ name: {js(n)}, input: {js(r['input'])},")
        L.append(f"      run: (c, raw) => A.{n}Allowed(ctx(c), raw as Partial<A.{n}Input>) }},")
    L.append("  ],")
    L.append(f"  entities: {js(contract.entities(ir))},")
    L.append("  schedules: {")
    for n in ir["schedules"]:
        L.append(f"    {n}: (c) => A.{n}({{ app: c.app, me: null, now: c.now }}),")
    L.append("  },")
    L.append("  seed: (app, entity, values, state) => app.seed(entity as keyof Tables, values, state),")
    L.append("};")
    L.append("")
    L.append("/** The spec's schedules, for the project's scheduler: Service.schedule runs one. */")
    L.append(f"export const schedules: Schedule[] = {js(contract.schedules(ir))};")
    L.append("")
    L.append("/** The application as a service, for the project's transport and the driver. */")
    L.append("export function createService(app: A.App, options: Options = {}): Service<A.App> {")
    L.append("  return new Service(app, calls, schedules, options);")
    L.append("}")
    L.append("")
    return "\n".join(L)


def driver_ts(ir: dict, pg: bool, native: frozenset[str] = frozenset()) -> str:
    L = [
        f"// @generated by sic ({PACK}, {contract.PACK}). Do not edit: change the spec.",
        "// node driver.ts: the driver sic checks the application through (targets/driver/contract.py),",
        "// on a fresh store: in memory, or a Postgres schema of its own when SIC_DATABASE_URL is",
        "// set, dropped at exit. No integration is bound. With the project's serve.ts",
        "// (native/typescript), the screens' gate reaches the service through its transport.",
        'import { drive } from "./drive.ts";',
        'import { createService } from "./calls.ts";',
        'import * as A from "./app.ts";',
    ]
    if pg:
        L += ['import * as D from "./drizzle.ts";', 'import * as S from "./schema.ts";', 'import * as M from "./model.ts";']
    if SERVE in native:
        L.append('import { serve } from "./serve.ts";')
    if SESSION in native:
        L.append('import { session } from "./session.ts";')
    L.append("")
    if pg:
        L += [
            "const url = process.env.SIC_DATABASE_URL;",
            "const store = url ? await D.DrizzleStore.scratch(url, S, S.tables, M.references) : undefined;",
            "const app = new A.App(store);",
        ]
    else:
        L.append("const app = new A.App();")
    hooks = ", serve" if SERVE in native else (", null" if SESSION in native else "")
    hooks += ", session" if SESSION in native else ""
    L.append(f'await drive(createService(app), {js(PACK)}{hooks});')
    L.append("")
    return "\n".join(L)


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
    """signature: the function the fragment exports; declarations: the types it touches,
    as model.ts declares them; stub: a fragment that builds but fails when called (for a
    logic still to generate, while another one is checked)."""
    g = Gen(ir, {})
    g.ns = ""
    decl = ir["logic"][name]
    params = "; ".join(f"{p}: {g.ts_type(s['type'])}" for p, s in decl["input"].items())
    signature = (f"export async function implementation(input: {{ {params} }}, load: Load): "
                 f"Promise<{g.ts_type(decl['output'])}>")
    model = g.model()
    found = []
    for t in types + ["Tables"]:
        for start in (f"export interface {t} {{", f"export type {t} =", f"export type {t}State ="):
            d = declaration(model, start)
            if d:
                found.append(d)
    stub = ("// Not written yet: the AI writes it, sic lock checks it.\n"
            "export async function implementation(): Promise<never> {\n"
            f'  throw new Error("{name} is not generated yet");\n'
            "}\n")
    return {"signature": signature, "declarations": "\n".join(found), "stub": stub,
            "path": f"logic/{name}.ts", "fence": "ts"}


# ---- How sic builds, checks and drives a build of this pack (docs/targets.md) -----------
# The pack says it, and sic runs it without knowing which pack it is. b is sic's build:
# its folder (dir), environment (env), IR (ir), project, sh(cmd, env=None, timeout=900),
# and errors(tool, output, again, blocks), the compiler's errors as sic shows them.

NEEDS = {"npx": "Node.js (npx)"}  # the programs a build needs, and where they come from
KEEP = {"node_modules", "package-lock.json"}  # what stays in a build's folder between builds
CHECKED = "tsc --strict"  # what the build checks, besides building


def installed(modules: Path, package: Path) -> bool:
    """node_modules holds every dependency of package.json at the version it pins (the
    pack pins exact versions): a node_modules of another version of the pack does not do."""
    pkg = json.loads(package.read_text(encoding="utf-8"))
    for name, version in {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}.items():
        try:
            if json.loads((modules / name / "package.json").read_text(encoding="utf-8")).get("version") != version:
                return False
        except (OSError, ValueError):
            return False
    return True


def dependencies(b) -> str | None:
    """node_modules for the build: one already installed for the same package.json (the
    project's build, SIC_NODE_MODULES) or npm install. None, or why not."""
    modules, package = b.dir / "node_modules", b.dir / "package.json"
    if modules.is_symlink() and not installed(modules, package):
        modules.unlink()
    elif modules.exists() and not installed(modules, package):
        shutil.rmtree(modules)
        (b.dir / "package-lock.json").unlink(missing_ok=True)
    if modules.exists():
        return None
    caches = [Path(p) for p in os.environ.get("SIC_NODE_MODULES", "").split(os.pathsep) if p]
    caches.append(b.project.resolve() / ".sic" / "build" / NAME / "node_modules")
    cache = next((c for c in caches if c.exists() and installed(c, package)), None)
    if cache:
        modules.symlink_to(cache)
        return None
    r = b.sh(["npm", "install", "--no-audit", "--no-fund", "--silent"])
    return f"npm install failed\n{r.stderr[-2000:]}" if r.returncode else None


def ts_errors(out: str) -> list[str]:
    return [line for line in out.splitlines() if "error TS" in line]


def compile(b) -> str | None:
    """The build, with its driver and its examples: None, or the compiler's errors."""
    why = dependencies(b)
    if why:
        return why
    r = b.sh(["npx", "tsc", "-p", "."])
    return b.errors("tsc --strict", r.stdout, "npx tsc -p .", ts_errors(r.stdout)) if r.returncode else None


def examples(b, env: dict) -> tuple[bool, str]:
    """The spec's examples: (passed, how many) or (failed, the output)."""
    r = b.sh(["node", "--test", "examples.test.ts"], env=env)
    out = r.stdout + r.stderr
    m = re.search(r"(?:#|ℹ) pass (\d+)", out)  # the spec reporter, or TAP off a terminal
    return (True, f"{m.group(1)} examples" if m else "") if r.returncode == 0 else (False, out[-3000:])


def driver(b) -> tuple[list[str], Path | None]:
    """The command that starts the driver, and its folder."""
    return ["node", "driver.ts"], b.dir


def gate(b) -> dict:
    """sic lock's cases (examples named "gate case N"): compiles, passed, the failures by
    case and the output."""
    why = dependencies(b)
    if why:
        return {"compiles": False, "tool": "npm install", "passed": False, "failures": {}, "output": why}
    r = b.sh(["npx", "tsc", "-p", "."])
    if r.returncode:
        return {"compiles": False, "tool": "tsc --strict", "passed": False, "failures": {}, "output": r.stdout}
    r = b.sh(["node", "--test", "--test-reporter=tap", "examples.test.ts"], timeout=600)
    failures = {}
    for block in re.split(r"\n(?=\s*(?:not )?ok \d+ - )", r.stdout):
        m = re.match(r"\s*not ok \d+ - gate case (\d+)", block)
        if m:
            failures[int(m.group(1))] = block
    return {"compiles": True, "passed": r.returncode == 0, "failures": failures, "output": r.stdout + r.stderr}
