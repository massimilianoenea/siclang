"""Lower a checked SicLang project to the intermediate representation (IR).

The IR is one JSON document: what every target pack and the reference interpreter read
instead of the Markdown. Compared with the spec it is

  - resolved: every type reference names its kind (scalar, alias, struct, enum,
    entity, list) and every name points to one declaration;
  - typed: every expression carries its CEL source, a small AST and the type of each
    node, as inferred by tools/sic_check.py;
  - desugared: `crud` becomes four operations, fixtures are inlined in the examples,
    and each step has one shape keyed by `op`;
  - traceable: declarations and steps carry `at`, the spec line they come from.

The shape is described in docs/ir.md.
"""

from __future__ import annotations

import re
from pathlib import Path

from sic_check import (DEFAULT_PAGE, PAGE, SCALARS, Ty, conjuncts, page_entity, points_to_records,  # noqa: F401
                       possible_errors, restricts, snake, to_cel)

IR_VERSION = "sic-ir/0.1"
BUILTINS = {"has", "same_elements", "all_distinct", "size", "days", "hours", "minutes", "consecutive", "date"}
MACROS = {"all", "exists", "exists_one", "map", "filter"}
CONSTRAINTS = ("length", "min", "max", "trim", "case")


def created(steps: list) -> set[str]:
    """The entities some step creates, in branches too."""
    out = set()
    for s in steps or []:
        if s.get("op") == "create":
            out.add(s["entity"])
        out |= created(s.get("then")) | created(s.get("else"))
    return out


def ty_json(t: Ty | None) -> dict | None:
    if t is None:
        return None
    if t.kind == "record" and t.name == "page":
        return {"kind": "page", "of": ty_json(t.fields[0][1].elem)}
    out: dict = {"kind": t.kind}
    if t.name:
        out["name"] = t.name
    if t.alias:
        out["alias"] = t.alias
    if t.elem is not None:
        out["of"] = ty_json(t.elem)
    if t.many:
        out["many"] = True
    # Record fields are not repeated on every node: the declaration (input, event)
    # has them, and each field read carries its own type.
    if t.opt:
        out["optional"] = True
    return out


def literal(n):
    kind, tok = n[1], n[2]
    if kind == "int":
        return int(str(tok).rstrip("uU"), 0)
    if kind == "float":
        return float(tok)
    return tok


def parse_range(text: str) -> dict:
    m = re.match(r"^\s*(-?\d+)?\s*\.\.\s*(-?\d+)?\s*$", str(text))
    out = {}
    if m and m.group(1) is not None:
        out["min"] = int(m.group(1))
    if m and m.group(2) is not None:
        out["max"] = int(m.group(2))
    return out


def constraints_of(spec: dict) -> dict:
    out = {}
    for key in CONSTRAINTS:
        if key in spec:
            out[key] = parse_range(spec[key]) if key == "length" else spec[key]
    return out


class Lowering:
    def __init__(self, analysis):
        self.a = analysis
        self.p = analysis.model
        self.root = analysis.project.resolve()
        self.decl = None

    # Sources.

    def at(self, decl, path=()) -> str:
        line = decl.line + self.p.line_of(decl.node, list(path))
        try:
            rel = decl.file.relative_to(self.root)
        except ValueError:
            rel = decl.file
        return f"{rel}:{line}"

    def value_at(self, path):
        node = self.decl.doc
        for key in path:
            node = node[key]
        return node

    # Types.

    def tref(self, ref: str) -> dict:
        opt = ref.endswith("?")
        core = ref.rstrip("?")
        m = re.match(r"^(list|many)<(\w+)>$", core)
        if m:
            out = {"kind": "list", "of": self.tref(m.group(2))}
            if m.group(1) == "many":
                out["many"] = True
        elif PAGE.match(core):
            out = {"kind": "page", "of": self.tref(PAGE.match(core).group(1))}
        elif core in SCALARS:
            out = {"kind": "scalar", "name": core}
        elif core == "User":
            out = {"kind": "entity", "name": "User"}
        else:
            d = self.p.get("type", core)
            if d is None:
                kind = "unknown"
            elif d.kind in ("entity", "event"):
                kind = d.kind
            elif "base" in d.doc:
                kind = "alias"
            elif "values" in d.doc:
                kind = "enum"
            else:
                kind = "struct"
            out = {"kind": kind, "name": core}
        if opt:
            out["optional"] = True
        return out

    def field(self, spec) -> dict:
        if isinstance(spec, str):
            return {"type": self.tref(spec)}
        out = {"type": self.tref(spec["type"])}
        c = constraints_of(spec)
        if c:
            out["constraints"] = c
        if "default" in spec:
            out["default"] = spec["default"]
        if "on_delete" in spec:
            out["on_delete"] = spec["on_delete"]
        return out

    def fields(self, fields: dict | None, path=None, decl=None) -> dict:
        """The fields of a declaration; with path, each carries `at`, its spec line."""
        out = {k: self.field(v) for k, v in (fields or {}).items()}
        if path is not None:
            for k, spec in out.items():
                spec["at"] = self.at(decl or self.decl, list(path) + [k])
        return out

    # Expressions.

    def expr(self, path) -> dict:
        entry = self.p.typed.get((id(self.decl), tuple(path)))
        src = to_cel(self.value_at(path))
        if entry is None or entry[0] is None:
            raise ValueError(f"{self.at(self.decl, path)}: expression not typed by the checker")
        ast, types = entry
        node = self.ast(ast, types)
        at = self.at(self.decl, path)

        def place(n):  # me.<field> answers forbidden, time out of range and a bad struct invalid_input, at its line
            if isinstance(n, dict):
                if n.get("k") in ("me", "struct") or (n.get("k") == "call" and n.get("fn") in ("days", "hours", "minutes")) \
                        or (n.get("k") == "binary" and n.get("op") in ("+", "-")
                            and (n.get("type") or {}).get("name") in ("Timestamp", "Duration")):
                    n["at"] = at
                for v in n.values():
                    place(v)
            elif isinstance(n, list):
                for v in n:
                    place(v)
        place(node)
        return {"src": src, "type": node.get("type"), "ast": node}

    def ast(self, n, types) -> dict:
        k = n[0]
        out: dict
        if k == "lit":
            out = {"k": "lit", "value": literal(n)}
        elif k == "id":
            out = {"k": "var", "name": n[1]}
        elif k == "sel" and n[1] == ("id", "me") and n[2] != "email" and self.p.me_entity():
            out = self.me_field(n[2])
        elif k == "sel":
            out = {"k": "field", "of": self.ast(n[1], types), "name": n[2]}
        elif k == "call":
            name, args = n[1], [self.ast(a, types) for a in n[2]]
            if name == "date" and n[2] and n[2][0][0] == "lit":
                # date("2026-12-05"): a Date written in the spec, a literal like any other
                out = {"k": "lit", "value": literal(n[2][0])}
            elif name in BUILTINS:
                out = {"k": "call", "fn": name, "args": args}
            elif name[:1].islower():
                out = {"k": "rule", "name": name, "args": args}
            else:
                out = {"k": "logic", "name": name, "args": args}
        elif k == "mcall":
            obj, name, args = n[1], n[2], n[3]
            if obj[0] == "id" and obj[1][:1].isupper() and self.p.get("integration", obj[1]):
                out = {"k": "integration", "integration": obj[1], "action": name,
                       "args": [self.ast(a, types) for a in args]}
            elif name in MACROS and len(args) == 2 and args[0][0] == "id":
                out = {"k": "macro", "name": name, "of": self.ast(obj, types),
                       "var": args[0][1], "body": self.ast(args[1], types)}
            else:
                out = {"k": "method", "name": name, "of": self.ast(obj, types),
                       "args": [self.ast(a, types) for a in args]}
        elif k == "bin":
            out = {"k": "binary", "op": n[1], "left": self.ast(n[2], types),
                   "right": self.ast(n[3], types)}
        elif k in ("not", "neg"):
            out = {"k": k, "of": self.ast(n[1], types)}
        elif k == "cond":
            out = {"k": "cond", "if": self.ast(n[1], types), "then": self.ast(n[2], types),
                   "else": self.ast(n[3], types)}
        elif k == "list":
            out = {"k": "list", "items": [self.ast(a, types) for a in n[1]]}
        elif k == "index":
            out = {"k": "index", "of": self.ast(n[1], types), "key": self.ast(n[2], types)}
        elif k == "map":
            # a value of a type with fields, written in the expression (D48): the checker gave it its type
            out = {"k": "struct", "fields": {key[2]: self.ast(v, types) for key, v in n[1]}}
        else:
            out = {"k": "unsupported", "what": k}
        t = ty_json(types.get(id(n)))
        if t is not None:
            out["type"] = t
        return out

    def me_field(self, name: str) -> dict:
        """me.<field> (D39): the field of the caller's record, read as
        `one: E where e.<via> == me`; without that record the answer is forbidden."""
        d = self.p.me_entity()
        entity, via, row = d.name, d.doc["me"], snake(d.name)
        user = {"kind": "entity", "name": "User"}
        cond = {"k": "binary", "op": "==",
                "left": {"k": "field", "of": {"k": "var", "name": row, "type": {"kind": "entity", "name": entity}},
                         "name": via, "type": user},
                "right": {"k": "var", "name": "me", "type": user},
                "type": {"kind": "scalar", "name": "Boolean"}}
        read = {"mode": "one", "entity": entity, "row": row,
                "where": {"src": f"{row}.{via} == me", "type": cond["type"], "ast": cond}}
        return {"k": "me", "name": name, "entity": entity, "read": read}

    # Reads and steps.

    def selection(self, sel: dict, mode: str, path) -> dict:
        entity = sel[mode]
        out = {"mode": mode, "entity": entity, "row": sel.get("as") or snake(entity)}
        if "where" in sel:
            out["where"] = self.expr(path + ["where"])
        order = []
        for i, key in enumerate(sel.get("order_by") or []):
            desc = isinstance(key, dict)
            entry = self.p.typed.get((id(self.decl), tuple(path + ["order_by", i])))
            ast, types = entry
            node = self.ast(ast, types)
            order.append({"expr": {"src": to_cel(key["desc"] if desc else key),
                                   "type": node.get("type"), "ast": node}, "desc": desc})
        if order:
            out["order_by"] = order
        return out

    def steps(self, steps, path) -> list:
        out = []
        for i, s in enumerate(steps or []):
            p = path + [i]
            kind = next(iter(s))
            step: dict = {"op": kind, "at": self.at(self.decl, p)}
            if kind == "let":
                step["name"] = s["let"]
                if "value" in s:
                    step["value"] = self.expr(p + ["value"])
                else:
                    mode = next(k for k in ("one", "all", "count", "exists") if k in s)
                    step["read"] = self.selection(s, mode, p)
            elif kind == "require":
                step.update(cond=self.expr(p + ["require"]), error=s["else"])
            elif kind == "if":
                step.update(cond=self.expr(p + ["if"]), then=self.steps(s["then"], p + ["then"]),
                            **{"else": self.steps(s.get("else"), p + ["else"])})
            elif kind == "create":
                step["entity"] = s["create"]
                if "as" in s:
                    step["bind"] = s["as"]
                step["set"] = {f: self.expr(p + ["set", f]) for f in s.get("set") or {}}
            elif kind == "update":
                if isinstance(s["update"], dict):  # every record of the read; set sees it as the row
                    step["read"] = self.selection(s["update"], "all", p + ["update"])
                else:
                    step["target"] = self.expr(p + ["update"])
                step["set"] = {f: self.expr(p + ["set", f]) for f in s.get("set") or {}}
                step["clear"] = list(s.get("clear") or [])
            elif kind == "apply":
                if isinstance(s["to"], dict):
                    step.update(transition=s["apply"], entity=s["to"]["all"],
                                read=self.selection(s["to"], "all", p + ["to"]))
                else:
                    target = self.expr(p + ["to"])
                    step.update(transition=s["apply"], entity=(target["type"] or {}).get("name"),
                                target=target)
            elif kind == "delete":
                value = s["delete"]
                if isinstance(value, dict):
                    mode = next(k for k in ("one", "all", "count", "exists") if k in value)
                    step["read"] = self.selection(value, mode, p + ["delete"])
                else:
                    step["target"] = self.expr(p + ["delete"])
            elif kind == "emit":
                step["event"] = s["emit"]
                step["with"] = {f: self.expr(p + ["with", f]) for f in s.get("with") or {}}
                # fields whose value the event's type checks: invalid_output if it does not fit (D51)
                step["check"] = [f for f in step["with"] if (id(self.decl), tuple(p + ["with", f])) in self.p.narrowed]
            elif kind == "return":
                value = s["return"]
                mode = next((k for k in ("one", "all", "count", "exists") if k in value), None) \
                    if isinstance(value, dict) else None
                if mode:
                    step["read"] = self.selection(value, mode, p + ["return"])
                else:
                    step["value"] = self.expr(p + ["return"])
                    # the output's type checks the value: invalid_output if it does not fit (D51)
                    step["check"] = (id(self.decl), tuple(p + ["return"])) in self.p.narrowed
            out.append(step)
        return out

    def allow(self, value, path) -> dict:
        at = self.at(self.decl, path)
        if value in ("anyone", "authenticated"):
            return {"kind": value, "at": at}
        return {"kind": "expr", "expr": self.expr(path), "at": at}

    # Declarations.

    def module_of(self, d) -> str:
        return self.p.module_of.get(d.file)

    def lower(self) -> dict:
        p = self.p
        project_file = self.a.project / "project.yaml"
        manifest = {}
        if project_file.exists():
            from ruamel.yaml import YAML

            manifest = YAML(typ="safe").load(project_file.read_text(encoding="utf-8")) or {}
        ir: dict = {
            "ir": IR_VERSION,
            "project": {k: manifest[k] for k in ("name", "language", "docs_language", "timezone", "targets")
                        if k in manifest},
            "modules": {}, "types": {}, "entities": {
                "User": {"builtin": True, "fields": {"email": {"type": {"kind": "scalar", "name": "Email"}}},
                         "unique": [{"fields": ["email"]}]},
            },
            "events": {}, "rules": {}, "operations": {}, "reactions": {}, "schedules": {},
            "logic": {}, "integrations": {}, "examples": [],
        }
        fixtures = {d.name: d for d in self.a.decls if d.kind == "fixture"}
        for d in self.a.decls:
            self.decl = d
            doc, kind = d.doc, d.kind
            base = {"module": self.module_of(d), "at": self.at(d)}
            if kind == "module":
                ir["modules"][d.name] = {"uses": list(doc.get("uses") or []), "at": self.at(d)}
            elif kind == "type":
                t = dict(base)
                if "base" in doc:
                    t.update(kind="alias", base=self.tref(doc["base"]))
                    c = constraints_of(doc)
                    if c:
                        t["constraints"] = c
                elif "values" in doc:
                    t.update(kind="enum", values=list(doc["values"]))
                else:
                    t.update(kind="struct", fields=self.fields(doc["fields"], ["fields"]))
                ir["types"][d.name] = t
            elif kind == "entity":
                e = {**base, "fields": self.fields(doc["fields"], ["fields"])}
                if "states" in doc:
                    st = doc["states"]
                    trans = {}
                    for name, spec in (st.get("transitions") or {}).items():
                        tp = ["states", "transitions", name]
                        froms = spec["from"] if isinstance(spec["from"], list) else [spec["from"]]
                        trans[name] = {
                            "from": froms, "to": spec["to"],
                            "set": {f: self.expr(tp + ["set", f]) for f in spec.get("set") or {}},
                            "clear": list(spec.get("clear") or []),
                            "at": self.at(d, tp),
                        }
                    e["states"] = {"values": list(st["values"]), "initial": st["initial"],
                                   "transitions": trans}
                uniques = []
                for i, u in enumerate(doc.get("unique") or []):
                    item = {"fields": list(u["fields"]), "at": self.at(d, ["unique", i])}
                    if "where" in u:
                        item["where"] = self.expr(["unique", i, "where"])
                    uniques.append(item)
                if uniques:
                    e["unique"] = uniques
                inv = {n: {**self.expr(["invariants", n]), "at": self.at(d, ["invariants", n])}
                       for n in doc.get("invariants") or {}}
                if inv:
                    e["invariants"] = inv
                for key in ("me", "unlinkable"):
                    if doc.get(key):
                        e[key] = doc[key]
                e["row"] = snake(d.name)
                ir["entities"][d.name] = e
            elif kind == "event":
                ir["events"][d.name] = {**base, "fields": self.fields(doc["fields"], ["fields"])}
            elif kind == "rule":
                ir["rules"][d.name] = {**base, "params": self.fields(doc.get("params")),
                                       "expr": self.expr(["expr"])}
            elif kind in ("operation", "query"):
                ir["operations"][d.name] = {
                    "kind": kind, **base,
                    "input": self.fields(doc.get("input"), ["input"]),
                    "output": self.tref(doc["output"]) if "output" in doc else None,
                    "allow": self.allow(doc["allow"], ["allow"]),
                    "steps": self.steps(doc["steps"], ["steps"]),
                    "errors": sorted(possible_errors(d, p)),
                }
                ir["operations"][d.name]["permission"] = ir["operations"][d.name]["allow"]
                if page_entity(doc):
                    # the page is cut from the read the query returns (always its last step)
                    op = ir["operations"][d.name]
                    op["page"] = doc.get("page", DEFAULT_PAGE)
                    op["steps"][-1]["read"]["page"] = True
            elif kind == "crud":
                ir["operations"].update(self.crud(d, base))
            elif kind == "reaction":
                ir["reactions"][d.name] = {**base, "on_event": doc["on_event"],
                                           "steps": self.steps(doc["steps"], ["steps"])}
            elif kind == "schedule":
                n, unit = duration(doc["every"])
                ir["schedules"][d.name] = {
                    **base, "every": {"n": n, "unit": unit},
                    "time": doc.get("at"), "cron": cron(n, unit, doc.get("at")),
                    "steps": self.steps(doc["steps"], ["steps"]),
                }
            elif kind == "logic":
                ir["logic"][d.name] = {
                    **base, "input": self.fields(doc["input"], ["input"]), "output": self.tref(doc["output"]),
                    "requires": {n: {**self.expr(["requires", n]), "at": self.at(d, ["requires", n])}
                                 for n in doc.get("requires") or {}},
                    "guarantees": {n: {**self.expr(["guarantees", n]), "at": self.at(d, ["guarantees", n])}
                                   for n in doc["guarantees"]},
                }
            elif kind == "integration":
                failure = doc.get("on_failure", "absent")
                ir["integrations"][d.name] = {
                    **base,
                    "actions": {n: {"input": self.fields(a.get("input")), "output": self.tref(a["output"])}
                                for n, a in doc["actions"].items()},
                    "on_failure": failure if isinstance(failure, str) else dict(failure),
                }
            elif kind == "example":
                ir["examples"].append(self.example(d, base, fixtures))
        for ex in ir["examples"]:
            durations_in_example(ir, ex)
        unlinkable = {n for n, e in ir["entities"].items() if e.get("unlinkable")}
        for op in ir["operations"].values():
            op["error_fields"] = error_fields(op)
            if unlinkable & created(op["steps"]):
                op["unlinkable"] = True  # D40: it does not pass its caller on
        constraint_reads(ir)
        return ir

    def given(self, items, fixtures, decl, path) -> list:
        out = []
        for i, item in enumerate(items):
            if "fixture" in item:
                f = fixtures[item["fixture"]]
                out.extend(self.given(f.doc["given"], fixtures, f, ["given"]))
                continue
            out.append({"create": item["create"], "as": item["as"], "set": dict(item["set"]),
                        "at": self.at(decl, path + [i])})
        return out

    def example(self, d, base, fixtures) -> dict:
        doc = d.doc
        ex = {"name": d.name, **base, "given": self.given(doc.get("given") or [], fixtures, d, ["given"])}
        if "actor" in doc:
            ex["actor"] = doc["actor"]
        if "now" in doc:
            ex["now"] = doc["now"]
        when = doc["when"]
        if "schedule" in when:
            ex["when"] = {"schedule": when["schedule"]}
        else:
            target = when["call"]
            kind = "logic" if self.p.get("logic", target) else "operation"
            ex["when"] = {"call": target, "kind": kind, "with": dict(when.get("with") or {})}
        then = doc["then"]
        if isinstance(then, dict):
            ex["then"] = {"error": then["error"]}
        else:
            checks = []
            for i, c in enumerate(then):
                at = self.at(d, ["then", i])
                if "expect" in c:
                    checks.append({"expect": self.expr(["then", i, "expect"]), "at": at})
                else:
                    mode = next(k for k in ("count", "exists", "none") if k in c)
                    sel = self.selection({**c, mode: c[mode]}, mode, ["then", i])
                    check = {"check": mode, "read": sel, "at": at}
                    if mode == "count":
                        check["equals"] = c["equals"]
                    checks.append(check)
            ex["then"] = {"checks": checks}
        return ex

    # crud -> four operations.

    def crud(self, d, base) -> dict:
        entity = d.name
        e = self.p.entity_decl(entity)
        ent_t = {"kind": "entity", "name": entity}
        fields = self.fields(e.doc["fields"], ["fields"], e) if e else {}
        allow = self.allow(d.doc["allow"], ["allow"])
        ops = {}
        at = base["at"]

        def var(name, t):
            return {"k": "var", "name": name, "type": t}

        def expr(node, src):
            return {"src": src, "type": node.get("type"), "ast": node}

        def input_field(name, t):
            node = {"k": "field", "of": var("input", {"kind": "record"}), "name": name,
                    "type": {**t, "optional": True} if t.get("optional") else t}
            return expr(node, f"input.{name}")

        def guard():
            if allow["kind"] != "expr":
                return []
            return [{"op": "require", "at": at, "cond": allow["expr"], "error": "forbidden"}]

        def bind_record():
            return {"op": "let", "at": at, "name": "record",
                    "value": expr(input_field("record", ent_t)["ast"], "input.record")}

        record = expr(var("record", ent_t), "record")
        op_allow = {"kind": "authenticated", "at": allow["at"]} if allow["kind"] == "expr" else allow
        crud_errors = ["forbidden", "invalid_input"] if allow["kind"] != "anyone" else ["invalid_input"]
        has_unique = bool(e and e.doc.get("unique"))
        # a field pointing to records that may not exist
        refs = {"not_found"} if e and any(points_to_records(self.p, self.p.field_type(v))
                                          for v in e.doc["fields"].values()) else set()
        for action in d.doc["actions"]:
            origin = {"crud": entity, "action": action}
            if action == "create":
                steps = [{"op": "create", "at": at, "entity": entity, "bind": "record",
                          "set": {f: input_field(f, spec["type"]) for f, spec in fields.items()}},
                         *guard(), {"op": "return", "at": at, "value": record}]
                ops[f"Create{entity}"] = {
                    "kind": "operation", **base, "origin": origin, "input": fields,
                    "output": ent_t, "allow": op_allow, "steps": steps,
                    "errors": sorted(set(crud_errors) | refs | ({"conflict"} if has_unique else set()))}
            elif action == "read":
                ops[f"Get{entity}"] = {
                    "kind": "query", **base, "origin": origin, "input": {"record": {"type": ent_t, "at": at}},
                    "output": ent_t, "allow": op_allow,
                    "steps": [bind_record(), *guard(), {"op": "return", "at": at, "value": record}],
                    "errors": sorted(set(crud_errors) | {"not_found"})}
            elif action == "update":
                # absent means unchanged: no default, or updating a record would reset
                # the fields with one
                optional = {f: {**{k: v for k, v in spec.items() if k != "default"},
                                "type": {**spec["type"], "optional": True}}
                            for f, spec in fields.items()}
                optional.pop("record", None)
                ops[f"Update{entity}"] = {
                    "kind": "operation", **base, "origin": origin,
                    "input": {"record": {"type": ent_t, "at": at}, **optional},
                    "output": ent_t, "allow": op_allow,
                    "steps": [bind_record(), *guard(),
                              {"op": "update", "at": at, "target": record, "only_present": True,
                               "set": {f: input_field(f, spec["type"]) for f, spec in optional.items()},
                               "clear": []},
                              *guard(), {"op": "return", "at": at, "value": record}],
                    "errors": sorted(set(crud_errors) | {"not_found"} | ({"conflict"} if has_unique else set()))}
            elif action == "delete":
                ops[f"Delete{entity}"] = {
                    "kind": "operation", **base, "origin": origin, "input": {"record": {"type": ent_t, "at": at}},
                    "output": None, "allow": op_allow,
                    "steps": [bind_record(), *guard(), {"op": "delete", "at": at, "target": record}],
                    "errors": sorted(set(crud_errors) | {"not_found"}
                                     | ({"restricted"} if restricts(self.p, entity) else set()))}
        for name, op in ops.items():
            op["permission"] = crud_permission(allow, op["origin"]["action"], op["input"])
        return ops


def error_fields(op: dict) -> dict[str, list[str]]:
    """The inputs each error of the spec speaks of: those its `require` reads, directly or
    through the `let`s it uses, in the input's order. A screen puts the message next to
    them. Errors whose condition reads no input (only `me`, `now` or the store) have none."""
    deps: dict[str, set[str]] = {}  # let name -> inputs it was computed from
    found: dict[str, set[str]] = {}

    def reads(node) -> set[str]:
        out: set[str] = set()

        def walk(n):
            if isinstance(n, list):
                for x in n:
                    walk(x)
            elif isinstance(n, dict):
                if n.get("k") == "field" and n["of"].get("k") == "var" and n["of"].get("name") == "input":
                    out.add(n["name"])
                elif n.get("k") == "var" and n.get("name") in deps:
                    out.update(deps[n["name"]])
                for v in n.values():
                    walk(v)
        walk(node)
        return out

    def steps(ss):
        for s in ss:
            if s["op"] == "let":
                deps[s["name"]] = reads({k: v for k, v in s.items() if k not in ("name", "at")})
            elif s["op"] == "require" and s["error"] not in TRANSPORT_ERRORS:
                found.setdefault(s["error"], set()).update(reads(s["cond"]))
            elif s["op"] == "if":
                steps(s.get("then") or [])
                steps(s.get("else") or [])

    steps(op["steps"])
    return {code: [i for i in op["input"] if i in found[code]] for code in sorted(found)}


TRANSPORT_ERRORS = {"forbidden", "not_found", "invalid_input", "invalid_output", "unauthenticated", "conflict",
                    "invalid_transition", "restricted", "internal"}


def crud_permission(allow: dict, action: str, inputs: dict) -> dict:
    """What the driver's `allowed` asks of a crud operation (docs/driver.md): its allow, which
    speaks of `record`, on the record the input names (read, update, delete) or on the
    fields the input gives the record it creates. Kept apart from allow, which for a crud
    operation is only `authenticated`: the rule on the record is a step."""
    if allow["kind"] != "expr":
        return allow
    approximate = False

    def var(name, t):
        return {"k": "var", "name": name, "type": t}

    def walk(node):
        nonlocal approximate
        if isinstance(node, list):
            return [walk(x) for x in node]
        if not isinstance(node, dict):
            return node
        if action == "create" and node.get("k") == "field" and node["of"].get("k") == "var" \
                and node["of"]["name"] == "record" and node["name"] in inputs:
            return {**node, "of": var("input", {"kind": "record"})}
        if node.get("k") == "var" and node.get("name") == "record":
            if action == "create":
                approximate = True
                return node
            return {"k": "field", "of": var("input", {"kind": "record"}), "name": "record", "type": node["type"]}
        return {k: walk(v) for k, v in node.items()}

    ast = walk(allow["expr"]["ast"])
    if approximate:  # the record as a whole, before it exists: only who may create at all
        return {"kind": "authenticated", "at": allow["at"]}
    src = (re.sub(r"\brecord\.", "input.", allow["expr"]["src"]) if action == "create"
           else re.sub(r"\brecord\b", "input.record", allow["expr"]["src"]))
    return {"kind": "expr", "at": allow["at"], "expr": {**allow["expr"], "src": src, "ast": ast}}


def lower(analysis) -> dict:
    return Lowering(analysis).lower()


def entities_read(ir: dict, ast, seen: frozenset = frozenset()) -> set[str] | None:
    """The entities whose records an expression may read: those of its values and of the
    fields it follows, and those of the rules it calls. None: any (a logic)."""
    out: set[str] = set()
    todo = [ast]
    while todo:
        n = todo.pop()
        if isinstance(n, list):
            todo.extend(n)
            continue
        if not isinstance(n, dict):
            continue
        if n.get("kind") == "entity" and isinstance(n.get("name"), str):
            out.add(n["name"])
        if n.get("k") == "logic":
            return None
        if n.get("k") == "rule" and n.get("name") not in seen:
            rule = ir["rules"].get(n.get("name"), {})
            inner = entities_read(ir, (rule.get("expr") or {}).get("ast"), seen | {n.get("name")})
            if inner is None:
                return None
            out |= inner
        todo.extend(v for v in n.values() if isinstance(v, (dict, list)))
    return out


def constraint_reads(ir: dict) -> None:
    """`reads` on every unique and invariant: the entities a transaction must have written
    for the constraint to need checking again at its end. Deleting a record
    writes those that point to it too (on_delete): the packs and the interpreter count
    those as written."""
    every = sorted(ir["entities"])
    for name, e in ir["entities"].items():
        for u in e.get("unique") or []:
            found = entities_read(ir, (u.get("where") or {}).get("ast"))
            u["reads"] = every if found is None else sorted(found | {name})
        for inv in (e.get("invariants") or {}).values():
            found = entities_read(ir, inv.get("ast"))
            inv["reads"] = every if found is None else sorted(found | {name})



# Durations: `every: 15 minutes`, and in the examples' data (`by: 90 minutes`).

DURATION = re.compile(r"^(?:(\d+) )?(minute|hour|day|week)s?$")
MILLISECONDS = {"minute": 60_000, "hour": 3_600_000, "day": 86_400_000, "week": 604_800_000}


def cron(n: int, unit: str, at: str | None) -> str:
    """When a schedule runs, as a cron expression (minute hour day month weekday), in the
    manifest's time zone: the form every scheduler reads. The compiler allows only what
    cron says exactly (E0271)."""
    hh, mm = (int(at[:2]), int(at[3:])) if at else (0, 0)
    return {
        "minute": "* * * * *" if n == 1 else f"*/{n} * * * *",
        "hour": "0 * * * *" if n == 1 else f"0 */{n} * * *",
        "day": f"{mm} {hh} * * *",
        "week": f"{mm} {hh} * * 1",
    }[unit]


def duration(text) -> tuple[int, str] | None:
    """'90 minutes' -> (90, 'minute'); 'day' -> (1, 'day'); anything else -> None."""
    m = DURATION.match(text) if isinstance(text, str) else None
    return (int(m.group(1) or 1), m.group(2)) if m else None


def durations_in_example(ir: dict, ex: dict) -> None:
    """In the IR a Duration of test data is a number of milliseconds, as over HTTP."""

    def convert(t: dict, v):
        if v is None:
            return v
        k = t["kind"]
        if k == "alias":
            return convert(ir["types"][t["name"]]["base"], v)
        if k == "scalar" and t["name"] == "Duration":
            d = duration(v)
            return d[0] * MILLISECONDS[d[1]] if d else v
        if k == "list" and isinstance(v, list):
            return [convert(t["of"], x) for x in v]
        if k == "struct" and isinstance(v, dict):
            fields = ir["types"][t["name"]]["fields"]
            return {f: convert(fields[f]["type"], x) if f in fields else x for f, x in v.items()}
        return v

    for g in ex["given"]:
        fields = ir["entities"].get(g["create"], {}).get("fields", {})
        g["set"] = {f: convert(fields[f]["type"], v) if f in fields else v for f, v in g["set"].items()}
    when = ex["when"]
    if "call" in when:
        decl = (ir["logic"] if when["kind"] == "logic" else ir["operations"]).get(when["call"], {})
        inputs = decl.get("input") or {}
        when["with"] = {f: convert(inputs[f]["type"], v) if f in inputs else v for f, v in when["with"].items()}
