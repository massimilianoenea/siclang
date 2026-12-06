"""sic-driver@0.1: how sic talks to a project's backend to check it, whatever its language.

The backend is the project's own code (project.yaml, `backend:`; docs/native.md), which
sic sees as a service without a transport: calls that take and give JSON values, the
same as the reference interpreter's (tools/sic_reference.py). How the application is
reached from outside (HTTP, WebSocket, a queue, a command line) is the project's choice,
with the libraries it picks. sic checks the service itself, through a driver: a program
of the project that reads one JSON object per line on stdin and writes one per line on
stdout. The contract comes from the IR alone.

Starting. The driver starts the application on a fresh store, the one its command names
(memory, a file, a database: the project's choice), with no data of an earlier run.
Integrations are not bound: every call fails and on_failure decides, as in the
interpreter. Its first line is {"ready": "sic-driver@0.1", "target": "<free text>"}. It
ends at the end of stdin. When SIC_DRIVER_OUT names a file descriptor (sic opens one),
the answers go there and stdout is the project's code's, for its logs; otherwise on
stdout.

Requests, one per line, each answered by one line in order:
  {"call": Name, "input": v, "user": u, "now": t}
                          an operation or a query; the output, or null
  {"allowed": Name, "input": v, "user": u, "now": t}
                          the operation's permission alone (the IR's `permission`: its
                          allow, and for a crud operation the rule on the record), without
                          its steps: true or false. Only the inputs the permission reads
                          are needed (and checked: a record must exist); the others may be
                          absent, and if present they are only checked against their type.
                          With no user, false. It changes nothing.
  {"seed": Entity, "values": {...}, "state": s, "now": t}
                          a record written directly, as `given` does: its id
  {"dump": null}          every record of every entity, by id: {Entity: [records]}
  {"schedule": Name, "now": t}
                          a schedule run now: null
  {"pin": {"user": u, "now": t}} or {"pin": null}
                          from now on every call to the service runs as that user at that
                          time, whoever makes it (the project's transport included): the
                          screens' gate plays an example's actor this way. null unpins.
  {"serve": {"port": n}}  starts the project's own transport on the same service, through
                          its serve hook (docs/native.md): the address it listens on
  {"logic": Name, "input": v}
                          a logic block run on its own, as the interpreter runs it for an
                          example whose `when` calls it: its output. It reads and writes
                          no data: the records it takes come whole in the input (the
                          logic's input types, a record instead of a reference), and the
                          records of its output are whole too.
  {"together": [call, ...]}
                          call requests run at the same time, each in its own transaction:
                          their answers, in the order of the requests. A call may answer
                          retry (the store gave it up for another: it wrote nothing). The
                          answers and the data must be those of some serial order of the
                          calls not retried: a service that runs them one after the other
                          passes.
When sic starts a driver (and the backend's build), SIC_IR is
the absolute path of the IR, as JSON, that sic wrote for this run: the backend may read
the spec's lines (`at`) and anything else from it, or keep its own copy.
`user` is null (nobody), the id of a User (which must exist), or {"email": e} (the User
with that email, as a login library would say). `now` is null (the clock) or a time.

Answers: {"ok": value} or {"error": code, "detail": text, "at": line or null}. Besides
the codes the specification declares and the language's own (forbidden, not_found,
conflict, invalid_transition, restricted, invalid_output, internal), the driver answers invalid_input
when a value does not fit its type, unauthenticated for a user that is no User, and
no_such_call for a name the application does not have. A service whose calls run at the
same time answers retry when the database gives a call up for another (a serialization
failure or a deadlock): nothing was written, and whether to run it again is the caller's
choice. `at` is the spec line of the rule that rejected, or of the step that was running
for an internal error.

Values (a "wire type" is a plain dict, so the runtimes can read it as data):
  text, enum          a string (an enum must be one of its values)
  int                 a number with no fractional part, |n| <= 2^53 - 1 (5.0 is 5)
  dec                 a finite number
  bool                true or false
  time                "YYYY-MM-DDTHH:MM:SS[.sss]Z"; written with milliseconds
  dur                 milliseconds, an int
  ref                 a record's id, an int (or text: below); in outputs a "record" instead
  record              {"id": n, <fields>, "state"?}: the whole record, its references as ids
  list, struct        an array; an object with exactly the struct's fields
  page<E>             {"items": [records], "next": id | null}: next is the last record's
                      id when more follow, the `after` of the next page
A null or missing value is absent: the input's default applies, an optional value is
null, and a required one is an error. Unknown keys are an error. The input is checked
against its wire types as a whole (invalid_input) before the operation runs; the
operation then checks its constraints and records in the order of its input. An output
that is a record, or a list of records, carries the whole records, read inside the
operation's transaction, before its reactions.

Ids are opaque: each backend numbers its records as it likes, and sic pairs them with the
interpreter's (docs/verify.md). They are integers, or text when the ready line says
"ids": "text" (UUIDs, text keys). An id of the right form that the driver has not given
is a record that does not exist; a reference of the other form is invalid_input.
"""

from __future__ import annotations

PACK = "sic-driver@0.1"

MAX_INT = 2**53 - 1

TIME_PATTERN = r"^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(\.[0-9]{1,3})?Z$"


def enum_values(ir: dict, name: str) -> list[str]:
    if name.endswith(".state"):
        return list(ir["entities"][name.split(".")[0]]["states"]["values"])
    return list(ir["types"][name]["values"])


def wire(ir: dict, t: dict, output: bool = False) -> dict:
    """The wire type of a type reference. output: records instead of references."""
    k = t["kind"]
    if k == "alias":
        w = wire(ir, ir["types"][t["name"]]["base"], output)
    elif k == "scalar":
        w = {"k": {"Text": "text", "Email": "text", "Date": "text", "Integer": "int",
                   "Decimal": "dec", "Boolean": "bool", "Timestamp": "time",
                   "Duration": "dur"}[t["name"]]}
    elif k == "enum":
        w = {"k": "enum", "values": enum_values(ir, t["name"])}
    elif k == "entity":
        w = {"k": "record" if output else "ref", "entity": t["name"]}
    elif k == "list":
        w = {"k": "list", "of": wire(ir, t["of"], output)}
    elif k == "page":
        w = page_wire(t["of"]["name"])
    elif k == "struct":
        fields = ir["types"][t["name"]]["fields"]
        w = {"k": "struct", "name": t["name"],
             "fields": {f: wire(ir, s["type"]) for f, s in fields.items()}}
    else:
        raise SystemExit(f"{PACK}: no wire type for {t}")
    if t.get("optional"):
        w["opt"] = True
    return w


def page_wire(entity: str) -> dict:
    """page<E> on the wire: a struct <E>Page of the page's records, and the id of the last
    one when more follow (the `after` of the next page), else null."""
    return {"k": "struct", "name": f"{entity}Page", "fields": {
        "items": {"k": "list", "of": {"k": "record", "entity": entity}},
        "next": {"k": "ref", "entity": entity, "opt": True}}}


def inputs(ir: dict, op: dict) -> dict:
    """The input's wire types; a value with a default may be absent."""
    out = {}
    for p, s in op["input"].items():
        w = wire(ir, s["type"])
        if "default" in s:
            w["opt"] = True
        out[p] = w
    return out


def entity(ir: dict, name: str) -> dict:
    """A record's fields on the wire. In a seed, a field with a default may be absent."""
    decl = ir["entities"][name]
    fields = {}
    for f, s in decl["fields"].items():
        w = wire(ir, s["type"])
        if "default" in s:
            w["default"] = True
        fields[f] = w
    return {"fields": fields, "states": list(decl["states"]["values"]) if "states" in decl else None}


def calls(ir: dict) -> list[dict]:
    """The operations and queries, with their wire types and the errors they declare."""
    out = []
    for name, op in ir["operations"].items():
        out.append({
            "name": name,
            "kind": op["kind"],
            "input": inputs(ir, op),
            "output": wire(ir, op["output"], output=True) if op.get("output") else None,
            "errors": list(op["errors"]),
        })
    return out


def permission_inputs(op: dict) -> list[str]:
    """The inputs the permission reads, in the input's order."""
    seen: set[str] = set()

    def walk(node):
        if isinstance(node, list):
            for x in node:
                walk(x)
        elif isinstance(node, dict):
            if node.get("k") == "field" and node["of"].get("k") == "var" and node["of"].get("name") == "input":
                seen.add(node["name"])
            for v in node.values():
                walk(v)

    perm = op.get("permission") or op["allow"]
    if perm["kind"] == "expr":
        walk(perm["expr"]["ast"])
    return [p for p in op["input"] if p in seen]


def allowed(ir: dict) -> list[dict]:
    """The permission of each operation: the inputs it does not read may be absent."""
    out = []
    for name, op in ir["operations"].items():
        needs = permission_inputs(op)
        ins = inputs(ir, op)
        out.append({
            "name": name,
            "needs": needs,
            "input": {p: (w if p in needs else {**w, "opt": True}) for p, w in ins.items()},
        })
    return out


ALLOWED_ERRORS = ["invalid_input", "not_found"]


def logics(ir: dict) -> list[dict]:
    """The logic blocks, for the `logic` request: their input and output as wire types,
    with whole records on both sides (the request carries the data the logic reads)."""
    out = []
    for name, decl in ir["logic"].items():
        ins = {}
        for p, s in decl["input"].items():
            w = wire(ir, s["type"], output=True)
            if "default" in s:
                w["opt"] = True
            ins[p] = w
        out.append({"name": name, "input": ins, "output": wire(ir, decl["output"], output=True)})
    return out


def entities(ir: dict) -> dict:
    return {name: entity(ir, name) for name in ir["entities"]}


def schedules(ir: dict) -> list[dict]:
    """The spec's schedules, for the project's scheduler: when each runs (a cron
    expression, minute hour day month weekday, in the manifest's time zone)."""
    tz = ir["project"].get("timezone") or "UTC"
    return [{"name": n, "cron": s["cron"], "timeZone": tz} for n, s in ir["schedules"].items()]
