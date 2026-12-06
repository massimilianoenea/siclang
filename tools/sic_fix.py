"""sic fix: from an incident in production to a fix (phase 4, docs/autofix.md).

A project's backend is its own code (project.yaml, backend:, tools/sic_backend.py). When
a call fails unexpectedly (internal) in production, the project may keep an incident
(sic-incident/0.1, the contract sic fix reads): the call, its user and time, the spec
line of the step that failed, and the records it read. Where it keeps it is the
project's choice. sic fix takes one:

  1. reproduces it: the data becomes records written directly (seed), the call the last
     step; the steps go to the reference interpreter and to the backend, built as it is
     and run through one of its drivers (sic-driver@0.1, the first project.yaml names or
     --driver). The last step must fail there too;
  2. shrinks it: the records it does not need are dropped (ddmin, as in sic verify);
  3. tells whose bug it is, from the rule the failure names and the interpreter's answer:
       logic    a logic block broke one of its guarantees, or failed (an exception, a
                panic): the backend's code for that logic is wrong. The AI working on
                the project writes it again (sic never calls a model), and
                `sic fix <project> INCIDENT --check` checks the fix;
       backend  the interpreter answers, the backend fails elsewhere: the project's
                code is wrong, not the spec. The AI fixes it, and --check checks it;
       spec     the interpreter fails too: the spec does not say what happens there. An
                example is proposed, for a person to complete and add to the spec;
  4. --check: the backend built again from the project as it is, the incident replayed
     on a fresh driver must answer as the interpreter, and, when the incident names a
     logic block, the logic's cases (those sic verify makes) through the driver's
     `logic` request must meet its guarantees.

sic fix never changes the spec, nor the project's code: those are the AI's work, and the
spec's a person's decision. What it found is written in <project>/.sic/fix/<incident>/.
"""

from __future__ import annotations

import json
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


def run_steps(ir: dict, backend: V.Backend, steps: list, props) -> tuple:
    """(failure, (the interpreter's last answer, the backend's last answer))."""
    reference = Replay(ir, V.Reference(ir))
    server = Replay(ir, backend.start())
    try:
        failure = V.play(steps, reference, server, props)
        last = steps[-1]
        # the last step once more, on its own, for its two answers
        reference2, server2 = Replay(ir, V.Reference(ir)), Replay(ir, backend.start())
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


def reproduce(ir: dict, backend: V.Backend, steps: list, seconds: float) -> Reproduction | str:
    props = V.Properties(ir)
    failure, answers = run_steps(ir, backend, steps, props)
    if failure is None:
        return "it does not fail: the backend answers as the interpreter, with the same data"
    if failure.step != len(steps) - 1:
        return f"the data of the incident does not load: step {failure.step + 1}: {failure.message}"
    make = lambda: (Replay(ir, V.Reference(ir)), Replay(ir, backend.start()))  # noqa: E731
    small = V.shrink(steps, failure, make, props, seconds)
    failure, answers = run_steps(ir, backend, small, props)
    if failure is None or failure.step != len(small) - 1:  # flaky: keep the whole incident
        small = steps
        failure, answers = run_steps(ir, backend, small, props)
    return Reproduction(small, failure, answers)


# Whose bug.

def logic_at(ir: dict, at: str | None) -> tuple[str, str | None] | None:
    """(logic, guarantee) when `at` is one of its guarantees, (logic, None) when it is the
    logic itself (its code failed); None otherwise."""
    for name, decl in ir["logic"].items():
        if at and decl.get("at") == at:
            return name, None
        for g, e in decl["guarantees"].items():
            if at and e.get("at") == at:
                return name, g
    return None


def classify(ir: dict, inc: dict, rep: Reproduction) -> tuple[str, str | None, dict]:
    """-> (logic | backend | spec, the rule or step it names, details)."""
    expected, got = rep.answers
    at = got.get("at") or inc.get("at")
    hit = logic_at(ir, at)
    if expected.get("error") == "internal":
        return "spec", at, {}
    if hit:
        return "logic", at, {"logic": hit[0], "guarantee": hit[1]}
    return "backend", at, {}


# The example of a reproduction.

def concrete_steps(ir: dict, steps: list) -> list[V.Step]:
    """The steps with the ids a fresh interpreter gives: what sic_verify.example reads."""
    reference = Replay(ir, V.Reference(ir))
    for s in steps:
        reference.send(s)
    return reference.sent


# The command.

def backend_of(project: Path, ir: dict, driver: str | None, out):
    """(a function that builds the backend and gives (its driver, why it does not
    build)), or None after saying why there is none."""
    import sic_backend

    backend = sic_backend.read(project)
    if backend is None:
        out("sic fix: project.yaml declares no backend (backend:, with the drivers that run it): "
            "the incident has nothing to be replayed on")
        return None
    name = driver or next(iter(backend.drivers))
    if name not in backend.drivers:
        out(f"sic fix: the backend has no driver {name} (project.yaml names {', '.join(backend.drivers)})")
        return None

    def build_now() -> tuple[V.Backend, str | None]:
        env = sic_backend.environment(sic_backend.write_ir(ir, project / sic_backend.IR_FILE))
        why = sic_backend.build(project, backend.build, env) if backend.build else None
        return V.Backend(name, backend.drivers[name], project, env), why

    return build_now


def fix(project: Path, ir: dict, incident: Path, *, n_cases: int, shrink_seconds: float, check: bool = False,
        driver: str | None = None, out=print) -> int:
    """0: fixed, or nothing to fix; 1: found, to be fixed (by the AI, or by a person);
    2: not reproduced, or the backend does not build or start. check: check the backend
    the AI fixed for the incident."""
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
    build_now = backend_of(project, ir, driver, out)
    if build_now is None:
        return 2
    where = project / ".sic" / "fix" / incident.stem
    if where.exists() and not check:
        shutil.rmtree(where)
    where.mkdir(parents=True, exist_ok=True)
    req = inc["request"]
    steps = steps_of(ir, inc)
    try:
        if check:
            return recheck(project, ir, inc, incident, steps, build_now, n_cases, out)
        b, why = build_now()
        out(f"incident: {req['kind']} {req['name']} on {inc.get('target')}, at {inc.get('at') or '?'}; "
            f"replayed on the {b.name} driver")
        if why:
            out(f"FAIL the backend does not build: {why}")
            return 2
        rep = reproduce(ir, b, steps, shrink_seconds)
    except V.NotStarted as e:
        out(f"FAIL the backend's driver did not start: {e}")
        return 2
    if isinstance(rep, str):
        out(f"NOT REPRODUCED: {rep}")
        return 2
    seeds = len(rep.steps) - 1
    out(f"reproduced: {rep.failure.message} ({seeds} of {len(steps) - 1} records needed)")
    kind, at, details = classify(ir, inc, rep)
    text = V.example(ir, concrete_steps(ir, rep.steps), 0,
                     title=f"incident {incident.stem}") or "(the reproduction does not fit an example)"
    case = f"{where.relative_to(project)}/reproduction.yaml"
    (where / "reproduction.yaml").write_text(text + "\n", encoding="utf-8")
    (where / "incident.json").write_text(json.dumps(inc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    if kind == "spec":
        out(f"SPEC the interpreter fails too, at {at}: the spec does not say what happens here.")
        out(f"     A person decides: {case} is the case, to complete")
        out("     with what should happen and add to the spec as an example.")
        return 1
    if kind == "backend":
        out(f"BACKEND the interpreter answers {V.fmt(rep.answers[0])}; the backend fails at {at}:")
        out(f"        a bug of the project's backend ({inc.get('target')}), not of the spec.")
        out(f"        Fix it (the case: {case}), then: sic fix {project} {incident} --check")
        return 1
    name = details["logic"]
    how = f"broke its guarantee {details['guarantee']}" if details["guarantee"] else "failed"
    out(f"LOGIC {name} {how} ({at}): the backend's code for it is wrong.")
    out(f"      Write it again (what it must do: the logic block at {ir['logic'][name]['at']}; the case: {case}),")
    out(f"      then: sic fix {project} {incident} --check")
    return 1


def recheck(project: Path, ir: dict, inc: dict, incident: Path, steps: list, build_now, n_cases: int, out) -> int:
    """The backend the AI fixed: built again, the incident replayed on a fresh driver, and
    the cases of the logic the incident names through the driver's `logic` request."""
    reference = Replay(ir, V.Reference(ir))
    for s in steps:
        expected = reference.send(s)
    if expected.get("error") == "internal":
        out(f"NOT FIXED: the interpreter fails too, at {expected.get('at') or '?'}: the spec does not say what "
            f"happens here, and a person decides (sic fix {project} {incident})")
        return 1
    b, why = build_now()
    if why:
        out(f"NOT FIXED: the backend does not build: {why}")
        return 1
    server = Replay(ir, b.start())
    try:
        failure = V.play(steps, Replay(ir, V.Reference(ir)), server, V.Properties(ir))
    finally:
        server.stop()
    if failure:
        out(f"NOT FIXED: the incident still fails on the {b.name} driver (step {failure.step + 1}: {failure.message})")
        return 1
    hit = logic_at(ir, inc.get("at"))
    if hit:
        name = hit[0]
        results = V.backend_logic(dict(ir, logic={name: ir["logic"][name]}), b, n_cases)
        for ok, msg in results:
            out(f"     {'OK  ' if ok else 'FAIL'} {msg}")
        if not all(ok for ok, _ in results):
            out(f"NOT FIXED: the incident no longer fails, but {name} breaks its guarantees on other cases.")
            return 1
    where = project / ".sic" / "fix" / incident.stem
    (where / "fixed").write_text(f"{b.name}\n", encoding="utf-8")
    what = f"{hit[0]} meets its guarantees on its cases, and " if hit else ""
    out(f"FIXED: {what}the incident no longer fails on a fresh build ({b.name} driver).")
    out("      Review the diff of the backend, then deploy.")
    return 0
