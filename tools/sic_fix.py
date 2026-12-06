"""sic fix: from an incident in production to a fix (phase 4, docs/autofix.md).

The service a target generates makes an incident (sic-incident/0.1) for every call that
fails unexpectedly (internal) and hands it to the project's hook (report,
docs/native.md), which keeps it where the project chooses: the call, its user and time,
the spec line of the step that failed, and the records it read. sic fix takes one:

  1. reproduces it: the data becomes records written directly (seed), the call the last
     step; the steps go to the reference interpreter and to the target's driver
     (targets/driver/contract.py), built from the project as it is (lockfile included),
     on the memory store. The last step must fail there too;
  2. shrinks it: the records it does not need are dropped (ddmin, as in sic verify);
  3. tells whose bug it is, from the rule the failure names and the interpreter's answer:
       logic   a free logic broke one of its guarantees, or failed (an exception, a
               panic): the lockfile's fragment is wrong. The AI working on the
               project writes it again (sic never calls a model), and
               `sic fix <project> INCIDENT --check` locks it: the gate of sic lock,
               with the incident as one more case, then the incident again on a
               fresh build;
       pack    the interpreter answers, the target fails elsewhere: a bug of the target
               pack (its generator or its runtime), for its maintainers. The
               reproduction is written as an example, a test for the pack;
       spec    the interpreter fails too: the spec does not say what happens there. An
               example is proposed, for a person to complete and add to the spec;
  4. a new fragment is locked only if it passes the gate and the incident no longer
     fails on a fresh build of the target; otherwise it stays a draft, which sic build
     refuses.

sic fix never changes the spec: that is a person's decision. What it found is written
in <project>/.sic/fix/<incident>/.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import sic_verify as V

contract = V.contract  # targets/driver/contract.py, which sic_verify finds

MISSING = 10**12  # the id of a record the shrinking dropped: it exists nowhere


# The steps of an incident: records written directly, then the request.

class Seed:
    kind = "seed"

    def __init__(self, entity: str, old: int | str, values: dict, state):
        self.entity, self.old, self.values, self.state = entity, old, values, state


class Request:
    def __init__(self, kind: str, name: str, call: dict | None, input, user, now):
        self.kind, self.name, self.call, self.input, self.user, self.now = kind, name, call, input, user, now


def an_id(v) -> bool:
    """An id of the incident: an integer or text, as the production gives them."""
    return isinstance(v, (int, str)) and not isinstance(v, bool)


def translate(w: dict, v, ids: dict, missing):
    """A JSON value with the incident's ids -> the same with the ids of this run; a record
    the incident has not got gets missing(id), an id nobody has."""
    if v is None:
        return None
    k = w["k"]
    if k == "ref" and an_id(v):
        return ids[(w["entity"], v)] if (w["entity"], v) in ids else missing(v)
    if k == "list" and isinstance(v, list):
        return [translate(w["of"], x, ids, missing) for x in v]
    if k == "struct" and isinstance(v, dict):
        return {f: translate(w["fields"][f], x, ids, missing) if f in w["fields"] else x for f, x in v.items()}
    return v


def concrete(ir: dict, step, ids: dict, missing) -> V.Step:
    if isinstance(step, Seed):
        wire = contract.entity(ir, step.entity)["fields"]
        values = {f: translate(wire[f], v, ids, missing) for f, v in step.values.items() if f in wire}
        msg = {"seed": step.entity, "values": values}
        if step.state is not None:
            msg["state"] = step.state
        return V.Step("seed", msg)
    user = step.user
    if an_id(user):
        user = ids[("User", user)] if ("User", user) in ids else missing(user)
    if step.kind == "schedule":
        return V.Step("schedule", {"schedule": step.name, "now": step.now})
    raw = step.input if isinstance(step.input, dict) else {}
    raw = {p: translate(step.call["input"][p], v, ids, missing) if p in step.call["input"] else v
           for p, v in raw.items()}
    return V.Step("call", {"call": step.name, "input": raw, "user": user, "now": step.now})


class Replay:
    """A driver (or the interpreter) that takes the incident's steps: it writes the
    records and keeps, for each, the id it got."""

    def __init__(self, ir: dict, inner):
        self.ir, self.inner, self.ids, self.name = ir, inner, {}, inner.name
        self.text_ids = getattr(inner, "text_ids", False)
        self.sent: list[V.Step] = []
        self.unknown: dict = {}

    def missing(self, v):
        """The id, in this run's form, of a record the incident names but has not got."""
        if self.text_ids:
            return V.absent(v)
        if isinstance(v, int):
            return MISSING + v
        return self.unknown.setdefault(v, 2 * MISSING + len(self.unknown))

    def send(self, step):
        if isinstance(step, V.Step):  # the dump
            return self.inner.send(step)
        c = concrete(self.ir, step, self.ids, self.missing)
        self.sent.append(c)
        answer = self.inner.send(c)
        if isinstance(step, Seed) and "ok" in answer:
            self.ids[(step.entity, step.old)] = answer["ok"]
        return answer

    def stop(self):
        self.inner.stop()


def steps_of(ir: dict, inc: dict) -> list:
    """The incident as steps: the data, each record after those it needs, then the request."""
    data = inc.get("data") or {}
    seeds = []
    for entity in V.order(ir):
        for rec in sorted(data.get(entity) or [], key=lambda r: V.idkey(r["id"])):
            values = {f: v for f, v in rec.items() if f not in ("id", "state") and v is not None}
            seeds.append(Seed(entity, rec["id"], values, rec.get("state")))
    req = inc["request"]
    call = next((c for c in contract.calls(ir) if c["name"] == req["name"]), None)
    if req["kind"] == "call" and call is None:
        raise SystemExit(f"sic fix: the spec has no operation or query {req['name']} any more")
    if req["kind"] == "schedule" and req["name"] not in ir["schedules"]:
        raise SystemExit(f"sic fix: the spec has no schedule {req['name']} any more")
    return seeds + [Request(req["kind"], req["name"], call, req.get("input"), req.get("user"), req.get("now"))]


# Reproducing.

class Reproduction:
    def __init__(self, steps, failure, answers):
        self.steps, self.failure, self.answers = steps, failure, answers


def run_steps(ir: dict, build, steps: list, props) -> tuple:
    """(failure, the interpreter's last answer, the target's last answer)."""
    reference = Replay(ir, V.Reference(ir))
    server = Replay(ir, build.driver("memory", None))
    try:
        failure = V.play(steps, reference, server, props)
        last = steps[-1]
        # the last step once more, on its own, for its two answers
        reference2, server2 = Replay(ir, V.Reference(ir)), Replay(ir, build.driver("memory", None))
        try:
            for s in steps[:-1]:
                reference2.send(s)
                server2.send(s)
            answers = (reference2.send(last), server2.send(last))
        finally:
            server2.stop()
    finally:
        server.stop()
    return failure, answers


def reproduce(ir: dict, build, steps: list, seconds: float) -> Reproduction | str:
    props = V.Properties(ir)
    failure, answers = run_steps(ir, build, steps, props)
    if failure is None:
        return "it does not fail: the target answers as the interpreter, with the same data"
    if failure.step != len(steps) - 1:
        return f"the data of the incident does not load: step {failure.step + 1}: {failure.message}"
    make = lambda: (Replay(ir, V.Reference(ir)), Replay(ir, build.driver("memory", None)))  # noqa: E731
    small = V.shrink(steps, failure, make, props, seconds)
    failure, answers = run_steps(ir, build, small, props)
    if failure is None or failure.step != len(small) - 1:  # flaky: keep the whole incident
        small = steps
        failure, answers = run_steps(ir, build, small, props)
    return Reproduction(small, failure, answers)


# Whose bug.

def logic_at(ir: dict, at: str | None) -> tuple[str, str | None] | None:
    """(logic, guarantee) when `at` is one of its guarantees, (logic, None) when it is the
    logic itself (its fragment failed); None otherwise."""
    for name, decl in ir["logic"].items():
        if at and decl.get("at") == at:
            return name, None
        for g, e in decl["guarantees"].items():
            if at and e.get("at") == at:
                return name, g
    return None


def classify(ir: dict, inc: dict, rep: Reproduction) -> tuple[str, str | None, dict]:
    """-> (logic | pack | spec, the rule or step it names, details)."""
    expected, got = rep.answers
    at = got.get("at") or inc.get("at")
    hit = logic_at(ir, at)
    if expected.get("error") == "internal":
        return "spec", at, {}
    if hit:
        return "logic", at, {"logic": hit[0], "guarantee": hit[1]}
    return "pack", at, {}


# The example of a reproduction.

def concrete_steps(ir: dict, steps: list) -> list[V.Step]:
    """The steps with the ids a fresh interpreter gives: what sic_verify.example reads."""
    reference = Replay(ir, V.Reference(ir))
    for s in steps:
        reference.send(s)
    return reference.sent


def ir_example(ir: dict, steps: list, name: str) -> dict:
    """The reproduction as an example of the IR (for the gate of generate): the request
    must not fail; the runtime checks the guarantees of the logic it calls."""
    *seeds, last = steps
    names, given = {}, []
    for s in seeds:
        alias = f"{V.snake(s.entity)}_{s.old}"
        names[(s.entity, s.old)] = alias
    for s in seeds:
        fields = ir["entities"][s.entity]["fields"]
        values = {f: ir_data(ir, fields[f]["type"], v, names) for f, v in s.values.items() if f in fields}
        if s.state is not None:
            values["state"] = s.state
        given.append({"create": s.entity, "as": names[(s.entity, s.old)], "set": values, "at": "incident"})
    decl = ir["schedules"][last.name] if last.kind == "schedule" else ir["operations"][last.name]
    ex = {"name": name, "module": decl.get("module"), "at": "incident", "given": given,
          "then": {"checks": []}}
    if last.user is not None:
        ex["actor"] = names.get(("User", last.user))
    if last.now is not None:
        ex["now"] = last.now
    if last.kind == "schedule":
        ex["when"] = {"schedule": last.name}
    else:
        op = ir["operations"][last.name]
        raw = last.input if isinstance(last.input, dict) else {}
        ex["when"] = {"call": last.name, "kind": op["kind"],
                      "with": {p: ir_data(ir, op["input"][p]["type"], v, names) for p, v in raw.items()
                               if p in op["input"] and v is not None}}
    return ex


def ir_data(ir: dict, t: dict, v, names: dict):
    if v is None:
        return None
    k = t["kind"]
    if k == "alias":
        return ir_data(ir, ir["types"][t["name"]]["base"], v, names)
    if k == "entity":
        return names.get((t["name"], v), f"missing_{v}")
    if k == "list" and isinstance(v, list):
        return [ir_data(ir, t["of"], x, names) for x in v]
    if k == "struct" and isinstance(v, dict):
        fields = ir["types"][t["name"]]["fields"]
        return {f: ir_data(ir, fields[f]["type"], x, names) for f, x in v.items() if f in fields}
    return v


# The command.

def fix(project: Path, ir: dict, incident: Path, *, n_cases: int, shrink_seconds: float, check: bool = False,
        out=print) -> int:
    """0: fixed, or nothing to fix; 1: found, to be fixed (by the AI, or by a person);
    2: not reproduced. check: lock the fragment the AI wrote again for the incident."""
    import sic
    import sic_lock as G

    try:
        inc = json.loads(incident.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        out(f"sic fix: {incident} is not an incident: {e}")
        return 2
    missing = [k for k in ("target", "request", "error") if not isinstance(inc, dict) or k not in inc]
    if missing or not isinstance(inc.get("request"), dict) or not {"kind", "name"} <= inc["request"].keys():
        out(f"sic fix: {incident} is not an incident of sic-incident/0.1 (docs/autofix.md): "
            f"{'no ' + ', '.join(missing) if missing else 'its request has no kind or name'}")
        return 2
    # the pack's name: the incident may come from an older version of it, the project
    # builds with the one its manifest names
    target = str(inc.get("target") or "").split("@")[0]
    import sic_packs

    if target not in sic.EXT and target not in sic_packs.declared(project):
        out(f"sic fix: unknown target {inc.get('target')!r}")
        return 2
    where = project / ".sic" / "fix" / incident.stem
    if where.exists() and not check:
        shutil.rmtree(where)
    where.mkdir(parents=True, exist_ok=True)
    env = G.toolchain_env()

    def build_now():
        b = V.Build(project, ir, target, env)
        b.dir = project / ".sic" / "fix" / "build" / target
        why = b.compile()
        return b, why

    req = inc["request"]
    steps = steps_of(ir, inc)
    if check:
        return relock(project, ir, inc, incident, target, steps, build_now, n_cases, out)
    out(f"incident: {req['kind']} {req['name']} on {target}, at {inc.get('at') or '?'}")
    b, why = build_now()
    if why:
        out(f"FAIL the project does not build: {why}")
        return 2
    rep = reproduce(ir, b, steps, shrink_seconds)
    if isinstance(rep, str):
        out(f"NOT REPRODUCED: {rep}")
        return 2
    seeds = len(rep.steps) - 1
    out(f"reproduced: {rep.failure.message} ({seeds} of {len(steps) - 1} records needed)")
    kind, at, details = classify(ir, inc, rep)
    text = V.example(ir, concrete_steps(ir, rep.steps), 0,
                     title=f"incident {incident.stem}") or "(the reproduction does not fit an example)"
    (where / "reproduction.yaml").write_text(text + "\n", encoding="utf-8")
    (where / "incident.json").write_text(json.dumps(inc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    if kind == "spec":
        out(f"SPEC the interpreter fails too, at {at}: the spec does not say what happens here.")
        out(f"     A person decides: {where.relative_to(project)}/reproduction.yaml is the case, to complete")
        out("     with what should happen and add to the spec as an example.")
        return 1
    if kind == "pack":
        out(f"PACK the interpreter answers {V.fmt(rep.answers[0])}; {target} fails at {at}:")
        out(f"     a bug of the target pack {inc['target']}, not of the spec or of the lockfile.")
        out(f"     The reproduction, a test for the pack: {where.relative_to(project)}/reproduction.yaml")
        return 1

    name = details["logic"]
    how = f"broke its guarantee {details['guarantee']}" if details["guarantee"] else "failed"
    path = G.lock_path(project, target, name, sic.EXT[target])
    out(f"LOGIC {name} {how} ({at}): its fragment in the lockfile is wrong.")
    out(f"      Write {path.relative_to(project)} again (what it must do: sic lock {project} --brief {name} "
        f"--target {target}; the case: {where.relative_to(project)}/reproduction.yaml),")
    out(f"      then: sic fix {project} {incident} --check")
    return 1


def relock(project: Path, ir: dict, inc: dict, incident: Path, target: str, steps: list, build_now, n_cases: int,
           out) -> int:
    """The fragment the AI wrote again: the gate of sic lock with the incident as one
    more case, then the incident on a fresh build."""
    import sic
    import sic_lock as G

    hit = logic_at(ir, inc.get("at"))
    if hit is None:
        out(f"sic fix --check: the incident does not name a free logic (at {inc.get('at') or '?'}): "
            f"run sic fix {project} {incident} to find whose bug it is")
        return 2
    name = hit[0]
    path = G.lock_path(project, target, name, sic.EXT[target])
    case = {"example": ir_example(ir, steps, "gate case incident"),
            "shown": f"the incident {incident.stem}: {inc['request']['kind']} {inc['request']['name']} on the "
                     f"records it read", "expected": None}
    code = G.lock(project, ir, [target], logic=[name], check=True, n_cases=n_cases, extra={name: [case]},
                  out=lambda line, **_: out("     " + line))
    if code != 0:
        out(f"NOT FIXED: {path.relative_to(project)} does not pass the gate; it stays a draft.")
        return 1
    b, why = build_now()
    failure = why or V.play(steps, Replay(ir, V.Reference(ir)), Replay(ir, b.driver("memory", None)), V.Properties(ir))
    if failure:
        path.write_text(G.body(path.read_text(encoding="utf-8")), encoding="utf-8")
        out(f"NOT FIXED: {path.relative_to(project)} passes the gate but the incident still fails "
            f"({why or failure.message}); it stays a draft.")
        return 1
    where = project / ".sic" / "fix" / incident.stem
    (where / "fixed").write_text(f"{path.relative_to(project)}\n", encoding="utf-8")
    out(f"FIXED {path.relative_to(project)}: the gate passes, and the incident no longer fails on a fresh build.")
    out("      Review the diff of the lockfile, then deploy.")
    return 0
