"""The language's semantics through a driver: a short, fixed list of requests that pin
down what a runtime written by hand most easily gets subtly wrong, each one compared
with the interpreter as sic verify compares any request (its answer, with the rule's
`at`, and all the data after it). The phase runs before the random sessions, on a fresh
driver, and is deterministic: the same IR, the same requests.

Everything comes from the IR: its calls, its entities, their types and constraints,
and the records of a small world written first. Nothing names a project. The cases:

  - text: `trim` with the white space the interpreter strips (Python's str.strip():
    U+001C-U+001F and U+0085 are white space, U+FEFF and U+200B are not, the no-break
    and ideographic spaces are), before `length`; `length` in code points (astral
    characters count one, combining marks count one each); `case: insensitive` as the
    interpreter compares (its lower case: É and é are the same, ß and SS are not, Σ at
    the end of a word, the Kelvin sign, İ);
  - order: texts sorted by code points (an astral character after U+FFFF, which UTF-16
    puts before it), case-insensitive texts by their lower case, missing values, ties
    on the first keys: records copied from one a query returns, with the key changed;
  - Timestamp: the forms the wire accepts (1 to 3 fraction digits, Z) and those it
    refuses (an offset, 4 digits, no seconds, lower case, 29 February of a common year,
    31 April, hour 24, second 60, year 0, digits other than ASCII, a final line feed), in
    `now` and in the inputs and fields;
  - Integer (and Duration, in milliseconds): ±(2^53 - 1) accepted, one more refused,
    5.0 is 5, 5.5 is not; a sum of two edges refused when `+` or `-` computes it; the
    first and the last instant, where a span added or taken leaves the range; a Duration
    as long as years 1 to 9999 accepted, one millisecond more refused;
  - Email: a final line feed refused, in the inputs and fields;
  - ids written as integral floats (1.0 is the record 1), in inputs, users and fields;
  - the order of the checks, with requests wrong in two ways at once: the time, the
    user, the name, the shape of the whole input, then its records and constraints in
    the order of the input, then the permission; for records written directly, the
    state before the values' constraints.
"""

from __future__ import annotations

import json
import random
from datetime import timedelta

import sic_edges
import sic_verify as V

R, run, contract = V.R, V.run, V.contract
Step = V.Step
MAX = run.MAX_INT

TRIM = [("U+001C to U+001F and U+0085 are white space", "\x1c\x1d{}\x1e\x1f\x85"),
        ("U+FEFF is not white space", "﻿{}﻿"),
        ("no-break and ideographic spaces are white space", "  {} 　"),
        ("U+200B is not white space", "​{}"),
        ("tab, line feed and line separator are white space", "\t\n{} "),
        ("a text of white space only", "　 \x85")]
CASES = [("ÉCOLE", "école", "É and é are the same letter"),
         ("Straße", "STRASSE", "ß is not SS"),
         ("ΟΔΟΣ", "οδος", "Σ at the end of a word is ς"),
         ("Kelvin", "kelvin", "the Kelvin sign is K"),
         ("İz", "iz", "İ is not I"),
         ("Milk", "mILK", "case apart, the same text")]
ORDER = ["\U0001F600x", "Ａx", "x", "Zx", "ax", "éx"]  # astral, fullwidth A, private use, ...
WRONG = {"text": 5, "enum": 5, "int": "1", "ref": "x", "dur": "1", "dec": "1", "bool": "true",
         "time": "yesterday", "list": "x", "struct": 5}
BAD_TIME = "2026-13-01T00:00:00Z"
FULLWIDTH = {ord("0") + i: 0xFF10 + i for i in range(10)}
ARABIC = {ord("0") + i: 0x0660 + i for i in range(10)}
SPAN = run.MAX_SPAN // timedelta(milliseconds=1)  # the longest Duration: years 1 to 9999
BAD_EMAILS = [("a final line feed", "someone@example.com\n"), ("a line feed inside", "some\none@example.com")]
NOBODY = 999999


def time_forms(day: str, clock: str) -> list[tuple[str, str]]:
    """(why, text): forms of a time on the wire, accepted and refused."""
    return [("no fraction", f"{day}T{clock}Z"), ("one fraction digit", f"{day}T{clock}.5Z"),
            ("two fraction digits", f"{day}T{clock}.05Z"), ("three fraction digits", f"{day}T{clock}.123Z"),
            ("four fraction digits", f"{day}T{clock}.1234Z"), ("a point without digits", f"{day}T{clock}.Z"),
            ("an offset +00:00", f"{day}T{clock}+00:00"), ("an offset +01:00", f"{day}T{clock}+01:00"),
            ("a lower-case z", f"{day}T{clock}z"), ("a lower-case t", f"{day}t{clock}Z"),
            ("a space for T", f"{day} {clock}Z"), ("no seconds", f"{day}T{clock[:5]}Z"),
            ("29 February of a leap year", f"2024-02-29T{clock}Z"),
            ("29 February of a common year", f"2026-02-29T{clock}Z"),
            ("29 February 1900", f"1900-02-29T{clock}Z"), ("29 February 2000", f"2000-02-29T{clock}Z"),
            ("31 April", f"2026-04-31T{clock}Z"), ("hour 24", f"{day}T24:00:00Z"), ("minute 60", f"{day}T23:60:00Z"),
            ("second 60", f"{day}T23:59:60Z"), ("year 0", "0000-01-01T00:00:00Z"),
            ("the first instant", "0001-01-01T00:00:00Z"), ("the last instant", "9999-12-31T23:59:59.999Z"),
            ("a year of five digits", "10000-01-01T00:00:00Z"), ("a sign before the year", f"+{day}T{clock}Z"),
            ("a space after", f"{day}T{clock}Z "), ("a final line feed", f"{day}T{clock}Z\n"),
            ("fullwidth digits", f"{day}T{clock}Z".translate(FULLWIDTH)),
            ("Arabic-Indic digits", f"{day}T{clock}Z".translate(ARABIC))]


def same_instant(text: str) -> list[tuple[str, str]]:
    """Other forms of the instant a wire time writes, two refused ones, and the ends of
    the range of Timestamp (where adding or taking a span leaves it)."""
    day, rest = text.split("T")
    clock, ms = rest[:8], rest[9:12]
    forms = [("no fraction", f"{day}T{clock}Z")] if ms == "000" else []
    forms += [("fewer fraction digits", f"{day}T{clock}.{ms.rstrip('0') or '0'}Z"),
              ("an offset", f"{day}T{clock}.{ms}+00:00"), ("four fraction digits", f"{day}T{clock}.{ms}0Z"),
              ("the last instant", "9999-12-31T23:59:59.999Z"), ("the first instant", "0001-01-01T00:00:00.000Z"),
              ("a final line feed", f"{text}\n"), ("fullwidth digits", text.translate(FULLWIDTH))]
    return forms


class Cases:
    """The cases for one IR, played on ref (the interpreter they are compared with)."""

    def __init__(self, ir: dict, ref: V.Reference):
        self.ir, self.ref = ir, ref
        self.rnd = random.Random("sic semantics")
        self.gen = V.Requests(ir, self.rnd, ref)
        self.calls = {c["name"]: c for c in contract.calls(ir)}
        self.ents = contract.entities(ir)
        self.edges = sic_edges.edges(ir)
        self.bases: dict[str, dict | None] = {}

    # What the cases start from.

    def store(self):
        return self.ref.driver.it.store

    def trial(self, msg: dict) -> dict:
        """The interpreter's answer, the data left as they were."""
        store = self.store()
        rows, next_id = store.snapshot()
        try:
            return self.ref.driver.handle(json.loads(json.dumps(msg)))
        finally:
            store.rows, store.next_id = rows, next_id  # a copy nothing else holds: no need to copy it again

    def base(self, name: str) -> dict | None:
        """A request of the call that the interpreter answers ok now (valid inputs, a
        user it allows), or one with valid inputs that it does not; None if no input of
        the call can be made."""
        if name in self.bases:
            return json.loads(json.dumps(self.bases[name]))
        op, values, found, fallback = self.ir["operations"][name], self.gen.values, None, None
        values.strict = True
        try:
            for k in range(100):
                body, refs = {}, []
                values.recent = []
                for p, spec in op["input"].items():
                    if ("default" in spec or spec["type"].get("optional")) and self.rnd.random() < 0.5:
                        continue
                    body[p] = values.of(spec["type"], spec.get("constraints"))
                    refs += [run.Ref(t["name"], i) for t, i in V.typed_ids(self.ir, spec["type"], body[p])]
                near = self.gen.near_users(refs) or self.gen.ids("User")
                user = self.rnd.choice(near) if near else None
                now = V.show_time(V.BASE + timedelta(days=(-40, 0, 40)[k % 3], hours=9))
                msg = {"call": name, "input": body, "user": user, "now": now}
                answer = self.trial(msg)
                if "ok" in answer:
                    found = msg
                    break
                if fallback is None or answer.get("error") not in ("invalid_input", "not_found"):
                    fallback = msg
        finally:
            values.strict = False
        self.bases[name] = found or fallback
        return json.loads(json.dumps(self.bases[name])) if self.bases[name] else None

    def record(self, entity: str, field: str | None = None) -> dict | None:
        """A record of entity as the wire writes it (one with field set, if given)."""
        enc = R.Encoder(self.ref.driver.it, self.ents)
        for ref in self.store().all(entity):
            rec = enc.record(ref)
            if field is None or rec.get(field) is not None:
                return rec
        return None

    @staticmethod
    def copy(entity: str, rec: dict, **values) -> dict:
        """A record written directly with rec's values, some changed."""
        msg = {"seed": entity, "values": {**{k: v for k, v in rec.items() if k not in ("id", "state")}, **values},
               "now": V.show_time(V.BASE)}
        if "state" in rec:
            msg["state"] = rec["state"]
        return msg

    def broken(self, tref: dict, constraints: dict | None):
        """A value of the right shape that the type's constraints or the records refuse
        (V.NOPE if the type has none)."""
        t, c = sic_edges.base(self.ir, tref)
        c = {**c, **(constraints or {})}
        kind = t["kind"]
        if kind == "entity":
            return max(self.gen.ids(t["name"]) or [0]) + 1000
        if kind == "list":
            inner = self.broken(t["of"], None)
            return V.NOPE if inner is V.NOPE else [inner]
        if kind == "struct":
            fields = self.ir["types"][t["name"]]["fields"]
            for f, s in fields.items():
                v = self.broken(s["type"], s.get("constraints"))
                if v is not V.NOPE:
                    self.gen.values.strict = True
                    try:
                        return {g: v if g == f else self.gen.values.of(x["type"], x.get("constraints"))
                                for g, x in fields.items()}
                    finally:
                        self.gen.values.strict = False
            return V.NOPE
        if kind != "scalar":
            return V.NOPE
        name, length = t["name"], c.get("length") or {}
        if name == "Text" and "max" in length:
            return "x" * (length["max"] + 1)
        if name == "Text" and length.get("min", 0) >= 1:
            return " " if c.get("trim") else ""
        if name == "Email":
            return "not an email"
        if name in ("Integer", "Decimal") and "min" in c:
            return c["min"] - 1
        if name in ("Integer", "Decimal") and "max" in c:
            return c["max"] + 1
        if name == "Date":
            return "2026-02-30"
        return V.NOPE

    # The cases.

    def steps(self):
        """(label, step): label None for the records the cases start from."""
        for step in self.gen.world():
            yield None, step
        for group in (self.texts, self.emails, self.orders, self.times, self.integers, self.ids, self.checks):
            for label, msg in group():
                yield label, Step(msg_kind(msg), msg)

    def text_slots(self):
        """(where, slot, constraints): every Text input of a call, every Text field."""
        for name in self.calls:
            for p, spec in self.ir["operations"][name]["input"].items():
                t, c = sic_edges.base(self.ir, spec["type"])
                if t.get("kind") == "scalar" and t.get("name") == "Text":
                    yield ("call", name), p, {**c, **(spec.get("constraints") or {})}
        for entity, decl in self.ir["entities"].items():
            for f, spec in decl["fields"].items():
                t, c = sic_edges.base(self.ir, spec["type"])
                if t.get("kind") == "scalar" and t.get("name") == "Text":
                    yield ("seed", entity), f, {**c, **(spec.get("constraints") or {})}

    def with_value(self, where, slot: str, value, rec: dict | None = None):
        """The base request of where with slot set to value (for a record written
        directly, a copy of rec or of the first record); None without a base."""
        kind, name = where
        if kind == "call":
            msg = self.base(name)
            if msg is None:
                return None
            msg["input"][slot] = value
            return msg
        rec = rec or self.record(name)
        return self.copy(name, rec, **{slot: value}) if rec else None

    def colliding(self, entity: str, field: str) -> dict | None:
        """A record (in one of its entity's states) whose copies with two texts that
        differ only in case collide on a unique key; else the first record."""
        enc = R.Encoder(self.ref.driver.it, self.ents)
        recs = [enc.record(ref) for ref in self.store().all(entity)[:10]]
        store = self.store()
        for rec in recs:
            for state in self.ents[entity]["states"] or [None]:
                r = {**rec, "state": state} if state else rec
                snap = store.snapshot()
                try:
                    first = self.ref.driver.handle(self.copy(entity, r, **{field: "Collide"}))
                    second = self.ref.driver.handle(self.copy(entity, r, **{field: "cOLLIDE"}))
                finally:
                    store.restore(snap)
                if "ok" in first and second.get("error") == "conflict":
                    return r
        return recs[0] if recs else None

    def texts(self):
        for k, (where, slot, c) in enumerate(self.text_slots()):
            at = f"{where[1]}.{slot}"
            variants = []
            if c.get("trim"):
                variants += [(f"trim: {why}", form.format(f"t{k}x{j}")) for j, (why, form) in enumerate(TRIM)]
                if (c.get("length") or {}).get("max"):
                    variants.append(("trim before length", " " + "y" * c["length"]["max"] + "\t"))
            length = c.get("length") or {}
            if length.get("max"):
                n = length["max"]
                variants += [("length in code points: as many astral characters as the maximum", "\U0001F600" * n),
                             ("length in code points: one astral character more", "\U0001F601" * (n + 1))]
                if n >= 2:
                    variants.append(("length in code points: a combining mark counts", "é" * (n // 2 + 1)))
            if length.get("min", 0) > 1:
                variants.append(("length in code points: astral characters one short",
                                 "\U0001F602" * (length["min"] - 1)))
            for why, value in variants:
                msg = self.with_value(where, slot, value)
                if msg:
                    yield f"{at}: {why}", msg
            if c.get("case") == "insensitive":
                rec = self.colliding(where[1], slot) if where[0] == "seed" else None
                for a, b, why in CASES:
                    first = self.with_value(where, slot, f"{a}{k}", rec)
                    second = self.with_value(where, slot, f"{b}{k}", rec)
                    if first and second:
                        yield f"{at}: case-insensitive, {why} ({a!r} written first)", first
                        yield f"{at}: case-insensitive, {why} ({b!r} after {a!r})", second

    def emails(self):
        """Every Email input of a call and Email field, with the forms the wire refuses."""
        for name in self.calls:
            for p, spec in self.ir["operations"][name]["input"].items():
                t, _ = sic_edges.base(self.ir, spec["type"])
                if t.get("kind") == "scalar" and t.get("name") == "Email":
                    for why, value in BAD_EMAILS:
                        msg = self.with_value(("call", name), p, value)
                        if msg:
                            yield f"{name}.{p}: an email with {why}", msg
        for entity, decl in self.ir["entities"].items():
            for f, spec in decl["fields"].items():
                t, _ = sic_edges.base(self.ir, spec["type"])
                if t.get("kind") == "scalar" and t.get("name") == "Email":
                    for why, value in BAD_EMAILS:
                        msg = self.with_value(("seed", entity), f, value)
                        if msg:
                            yield f"{entity}.{f}: an email with {why}", msg

    def orders(self):
        """For each query that sorts: records copied from one it returns, the sort key
        changed (texts by code points, missing values), then the query again."""
        for name, op in self.ir["operations"].items():
            if name not in self.calls or op["kind"] != "query":
                continue
            reads = [n for n in sic_edges.walk(op["steps"]) if n.get("order_by") and "entity" in n and "row" in n]
            for sel in reads:
                entity, row = sel["entity"], sel["row"]
                keys = [key["expr"]["ast"]["name"] for key in sel["order_by"]
                        if key["expr"]["ast"].get("k") == "field" and sic_edges.root(key["expr"]["ast"]) == row
                        and key["expr"]["ast"]["of"].get("k") == "var"]
                msg = self.base(name)
                answer = self.trial(msg) if msg else {}
                out = answer.get("ok")
                out = out.get("items") if isinstance(out, dict) else out
                ids = set(self.store().rows.get(entity, {}))
                rec = next((x for x in out or [] if isinstance(x, dict) and x.get("id") in ids), None)
                if rec is None:
                    continue
                rec = R.Encoder(self.ref.driver.it, self.ents).record(run.Ref(entity, rec["id"]))
                for field in dict.fromkeys(keys):
                    spec = self.ir["entities"][entity]["fields"].get(field)
                    if spec is None:
                        continue
                    t, _ = sic_edges.base(self.ir, spec["type"])
                    copies = []
                    if t.get("name") == "Text":
                        copies += [(f"{v}{field}", f"by {field}, by code points") for v in ORDER]
                    if spec["type"].get("optional"):
                        copies.append((None, f"by {field}, a missing value"))
                    for value, why in copies:
                        yield (f"order of {name}: {why} (a copy of {entity}#{rec['id']})",
                               self.copy(entity, rec, **{field: value}))
                    if copies:
                        yield f"order of {name}: by {field}, ties broken by the next keys", self.base(name)

    def times(self):
        msg = next((m for m in (self.base(n) for n in self.calls) if m), None)
        if msg:
            day, rest = msg["now"].split("T")
            for why, text in time_forms(day, rest[:8]):
                yield f"now: {why} ({text!r})", {**msg, "now": text}
        for name in self.calls:
            for p, spec in self.ir["operations"][name]["input"].items():
                t, _ = sic_edges.base(self.ir, spec["type"])
                if t.get("name") != "Timestamp":
                    continue
                msg = self.base(name)
                if msg and V.contract_time(msg["input"].get(p)):
                    for why, text in same_instant(msg["input"][p]):
                        yield (f"{name}.{p}: the same instant, {why} ({text!r})",
                               {**msg, "input": {**msg["input"], p: text}})
        for entity, field in self.edges.times:
            rec = self.record(entity, field)
            if rec:
                for why, text in same_instant(rec[field]):
                    yield (f"{entity}.{field}: the same instant, {why} ({text!r})",
                           self.copy(entity, rec, **{field: text}))

    def integers(self):
        for name in self.calls:
            for p, spec in self.ir["operations"][name]["input"].items():
                t, _ = sic_edges.base(self.ir, spec["type"])
                if t.get("name") not in ("Integer", "Duration"):
                    continue
                msg = self.base(name)
                if not msg:
                    continue
                v = msg["input"].get(p)
                v = v if isinstance(v, int) and not isinstance(v, bool) else 1
                edges = [("2^53 - 1", MAX), ("2^53", MAX + 1), ("-(2^53 - 1)", -MAX), ("-2^53", -MAX - 1),
                         (f"{float(v)}", float(v)), (f"{v + 0.5}", v + 0.5)]
                if t.get("name") == "Duration":
                    edges += [("as long as years 1 to 9999", SPAN), ("one millisecond longer", SPAN + 1),
                              ("as long as years 1 to 9999, negative", -SPAN), ("one millisecond longer, negative", -SPAN - 1)]
                for why, value in edges:
                    yield f"{name}.{p}: the {t['name']} {why}", {**msg, "input": {**msg["input"], p: value}}
                if (name, p) in self.edges.big_inputs:
                    for n in (1, 2):
                        yield (f"{name}.{p}: 2^53 - 1, sent twice (a sum out of range is refused) ({n})",
                               {**msg, "input": {**msg["input"], p: MAX}})
        for entity, decl in self.ir["entities"].items():
            for f, spec in decl["fields"].items():
                t, _ = sic_edges.base(self.ir, spec["type"])
                rec = self.record(entity) if t.get("name") == "Integer" else None
                if rec:
                    v = rec.get(f) if isinstance(rec.get(f), int) else 1
                    for why, value in (("2^53 - 1", MAX), ("2^53", MAX + 1), (f"{float(v)}", float(v))):
                        yield f"{entity}.{f}: the Integer {why}", self.copy(entity, rec, **{f: value})

    def ids(self):
        for name, c in self.calls.items():
            if not any(contains_ref(w) for w in c["input"].values()):
                continue
            msg = self.base(name)
            if msg:
                msg["input"] = {p: floats(c["input"][p], v) if p in c["input"] else v for p, v in msg["input"].items()}
                yield f"{name}: ids written as integral floats", msg
        msg = next((m for m in (self.base(n) for n in self.calls) if m and isinstance(m.get("user"), int)), None)
        if msg:
            yield "the user written as an integral float", {**msg, "user": float(msg["user"])}
        for entity, e in self.ents.items():
            if any(contains_ref(w) for w in e["fields"].values()):
                rec = self.record(entity)
                if rec:
                    values = {f: floats(e["fields"][f], v) for f, v in rec.items() if f in e["fields"]}
                    yield f"{entity}: references written as integral floats", self.copy(entity, rec, **values)

    def checks(self):
        """Requests wrong in two ways at once: the interpreter's order of the checks says
        which error comes first."""
        for name, c in self.calls.items():
            op = self.ir["operations"][name]
            msg = self.base(name)
            if msg is None:
                continue
            yield f"{name}: the time before the user", {**msg, "now": BAD_TIME, "user": NOBODY}
            yield f"{name}: the user before the name", {**msg, "call": f"No{name}", "user": NOBODY}
            yield f"{name}: the name before the input", {**msg, "call": f"No{name}", "input": 5}
            inputs = list(op["input"])
            if not inputs:
                continue
            last = inputs[-1]
            wrong = {**msg["input"], last: WRONG[c["input"][last]["k"]]}
            yield f"{name}: the user before the input", {**msg, "user": NOBODY, "input": wrong}
            if op["allow"]["kind"] != "anyone":
                yield f"{name}: the input's shape before the permission", {**msg, "user": None, "input": wrong}
            broken = {p: self.broken(op["input"][p]["type"], op["input"][p].get("constraints")) for p in inputs}
            broken = {p: v for p, v in broken.items() if v is not V.NOPE}
            if not broken:
                continue
            first = next(iter(broken))
            if op["allow"]["kind"] != "anyone":
                yield (f"{name}: {first}'s records and constraints before the permission",
                       {**msg, "user": None, "input": {**msg["input"], first: broken[first]}})
            yield (f"{name}: the input's records and constraints in its order",
                   {**msg, "input": {**msg["input"], **broken}})
            later = dict(list(broken.items())[1:])
            if later:
                yield (f"{name}: the input's records and constraints in its order, from the second",
                       {**msg, "input": {**msg["input"], **later}})
            if len(inputs) > 1 and any(p != last for p in broken):
                before = {p: v for p, v in broken.items() if p != last}
                yield (f"{name}: the shape of the whole input before its records and constraints",
                       {**msg, "input": {**msg["input"], **before, last: WRONG[c["input"][last]["k"]]}})
        for entity, e in self.ents.items():
            rec = self.record(entity)
            yield f"seed {entity}: the time before the entity", {"seed": f"No{entity}", "values": {}, "now": BAD_TIME}
            yield f"seed {entity}: the entity before the values", {"seed": f"No{entity}", "values": 5}
            if not rec:
                continue
            decl = self.ir["entities"][entity]
            broken = {f: self.broken(s["type"], s.get("constraints")) for f, s in decl["fields"].items()}
            broken = {f: v for f, v in broken.items() if v is not V.NOPE}
            if broken and e["states"]:
                f, v = next(iter(broken.items()))
                yield (f"seed {entity}: the state before {f}'s constraints",
                       {**self.copy(entity, rec, **{f: v}), "state": "nope"})
            fields = list(e["fields"])
            if broken and len(fields) > 1:
                last = fields[-1]
                before = {f: v for f, v in broken.items() if f != last}
                if before:
                    yield (f"seed {entity}: the shape of the values before their constraints",
                           self.copy(entity, rec, **before, **{last: WRONG[e["fields"][last]["k"]]}))
        if self.ir["schedules"]:
            yield "schedule: the time before the name", {"schedule": "Nope", "now": BAD_TIME}
        for a in contract.allowed(self.ir):
            needs = a["needs"]
            if needs:
                yield (f"allowed {a['name']}: the user before the input",
                       {"allowed": a["name"], "input": {needs[0]: WRONG[a["input"][needs[0]]["k"]]}, "user": NOBODY,
                        "now": V.show_time(V.BASE)})


def msg_kind(msg: dict) -> str:
    return next(k for k in ("call", "seed", "schedule", "allowed") if k in msg)


def contains_ref(w: dict) -> bool:
    return w["k"] == "ref" or (w["k"] == "list" and contains_ref(w["of"])) or (
        w["k"] == "struct" and any(contains_ref(x) for x in w["fields"].values()))


def floats(w: dict, v):
    """v with every id of the wire type w written as an integral float (3 -> 3.0)."""
    if w["k"] == "ref" and isinstance(v, int) and not isinstance(v, bool):
        return float(v)
    if w["k"] == "list" and isinstance(v, list):
        return [floats(w["of"], x) for x in v]
    if w["k"] == "struct" and isinstance(v, dict):
        return {f: floats(w["fields"][f], x) if f in w["fields"] else x for f, x in v.items()}
    return v


def check(ir: dict, server, props: V.Properties, limit: int = 8) -> tuple[int, list[tuple]]:
    """The cases on a fresh driver: (the number of cases, what differs: (the case, the
    request and the problem, the problem) for V.grouped). After a case
    whose data differ, the rest would compare different data: it stops there."""
    ref = V.Reference(ir)
    ids = V.Ids(ir, text=getattr(server, "text_ids", False))
    before = {"ref": None, "srv": None}
    n, bad = 0, []
    for label, step in Cases(ir, ref).steps():
        n += label is not None
        expected = ref.send(step)
        e_dump = ref.send(V.DUMP)["ok"]
        got, dump = V.exchange(server, ids, step, e_dump)
        what = label or "the records the cases start from"
        stop = dump != {"ok": V.by_id(e_dump)}
        problem = None
        if not V.agree(expected, got, V.loose_for(ir, step)):
            problem = f"answered {V.fmt(got)}, the interpreter {V.fmt(expected)}"
        elif stop:
            problem = ("its data after the request differ from the interpreter's: "
                       + (V.diff(e_dump, dump["ok"]) if isinstance(dump.get("ok"), dict) else V.fmt(dump)))
        else:
            # the data are the interpreter's: their properties are checked once, when they change
            mine = (props.answer(step, expected) or props.change(step, expected, before["ref"], e_dump)
                    or (props.data(e_dump) if e_dump != before["ref"] else None))
            problem = props.answer(step, got) or props.change(step, got, before["srv"], dump["ok"])
            if mine and not problem:
                problem = f"the interpreter breaks a property of the spec: {mine}"
        if problem:
            bad.append((f"  {what}", f"    {step!r}\n    {problem}", problem))
        if stop or len(bad) >= limit:
            break
        before = {"ref": e_dump, "srv": dump["ok"]}
    return n, bad
