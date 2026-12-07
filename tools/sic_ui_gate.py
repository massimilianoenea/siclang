"""The screens' gate: the examples of the spec, run through the project's UI.

The UI is project code, written by the AI in any stack (docs/screens.md). The gate knows
it through the contract ui@0.1: the map ui/screens.yaml (tools/sic_ui.py) and a few
marks in the page (tools/gate/runner.mjs). For each example that calls an operation it
looks for a screen that offers it (the map), opens it with the example's records as
params, and finds the operation's form or button in the page: the one in the entry of
the example's record, if the operation takes a record a list shows, and with a field for
every input the example gives. It then runs the example twice, on fresh data each time:

  - as a call, as `sic test` does, on the reference interpreter;
  - through the screen, in Chromium, on the project's own backend (project.yaml,
    backend:, tools/sic_backend.py): built once, then for each run a fresh process of
    one of its drivers (sic-driver@0.1, docs/driver.md), the first project.yaml names
    or the one asked for, which starts the project's transport on its service
    (`serve`), writes the example's records (`seed`), pins the example's actor and time
    (`pin`), so that every request runs as them whatever the login says, and gives what
    the browser needs to be the actor (`session`) when the project has a login. The gate
    fills the fields, presses, confirms if asked.

The data after the two runs must be the same, the ids paired as sic verify pairs them
(they are opaque). When the call answers an error, the screen
must show it (data-sic-error, and aria-invalid on the fields the spec ties it to), or not
offer the operation at all. An example that calls a query checks the element that lists
it: the same records, in the same order. Every screen visited is also checked with axe
and, at the width of a phone, for content wider than the screen.

An example no screen can make is listed as not reachable, which is not a failure: not
every operation has a screen.
"""
from __future__ import annotations

import fcntl
import hashlib
import itertools
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import sic_reference as R
import sic_run as run
import sic_ui
import sic_verify as V

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "tools" / "gate"
# what the browser side is made of: the folder it runs from is named by their hash
GATE_FILES = ("package.json", "package-lock.json", "runner.mjs")
VIEWPORTS = {"desktop": {"width": 1280, "height": 800}, "phone": {"width": 375, "height": 740}}
TRIES = 8  # the records tried as the params of a screen


def cache_root() -> Path:
    """sic's cache: SIC_CACHE, or the user's cache folder (XDG_CACHE_HOME, ~/Library/Caches
    on macOS, ~/.cache elsewhere), under siclang/."""
    if os.environ.get("SIC_CACHE"):
        return Path(os.environ["SIC_CACHE"])
    if os.environ.get("XDG_CACHE_HOME"):
        base = Path(os.environ["XDG_CACHE_HOME"])
    else:
        base = Path.home() / ("Library/Caches" if sys.platform == "darwin" else ".cache")
    return base / "siclang"


def gate_folder() -> Path:
    """The browser side of the gate (Playwright, axe and the runner), installed once in sic's
    cache, never inside sic's installation, which may be read-only (#22). The folder is
    named by the hash of its files, so another sic gets its own, and the lockfile pins
    what npm ci installs. Installed in a folder of its own and renamed when complete, under
    a lock, so a run stopped halfway or gates started together leave no half install."""
    digest = hashlib.sha256()
    for name in GATE_FILES:
        digest.update(name.encode() + b"\0" + (GATE / name).read_bytes() + b"\0")
    folder = cache_root() / "gate" / digest.hexdigest()[:16]
    if (folder / ".ready").exists():
        return folder
    folder.parent.mkdir(parents=True, exist_ok=True)
    with open(folder.parent / f"{folder.name}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (folder / ".ready").exists():
            return folder
        shutil.rmtree(folder, ignore_errors=True)  # a folder without .ready: not complete
        work = Path(tempfile.mkdtemp(prefix=f"{folder.name}-", dir=folder.parent))
        try:
            for name in GATE_FILES:
                shutil.copyfile(GATE / name, work / name)
            subprocess.run(V.program(["npm", "ci", "--no-audit", "--no-fund", "--silent"]), cwd=work, check=True)
            subprocess.run(V.program(["npx", "playwright", "install", "chromium"]), cwd=work, check=True)
            (work / ".ready").touch()
            work.rename(folder)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return folder


class NotReachable(Exception):
    pass


def free_port(taken: set[int] = frozenset()) -> int:
    """A free port: any, or one of SIC_PORTS (40000-40099) where the machine allows only
    some."""
    import random

    span = os.environ.get("SIC_PORTS", "").strip()
    if not span:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]
    try:
        low, high = (int(x) for x in span.split("-"))
    except ValueError:
        raise SystemExit(f"SIC_PORTS must be a range of ports, as 40000-40099: {span!r}")
    ports = [p for p in range(low, high + 1) if p not in taken]
    random.shuffle(ports)
    for port in ports:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise SystemExit(f"no free port in SIC_PORTS {span}")


def answers(url: str) -> bool:
    """Whether a server answers at url: any HTTP answer counts, an error page too."""
    import ssl
    import urllib.error
    import urllib.request

    try:
        urllib.request.urlopen(url, timeout=2, context=ssl._create_unverified_context())
    except urllib.error.HTTPError:
        return True
    except (OSError, ValueError):
        return False
    return True


# ---- the data of an example ------------------------------------------------------------

def moved(before: V.Ids, now: V.Ids) -> dict | None:
    """The ids a fresh run gave otherwise, through the interpreter's: {before's server id:
    now's}. None when one id moves to two (two entities with the same id, renumbered
    apart): the gate cannot tell which a value is."""
    move: dict = {}
    kept = set()
    for entity, pairs in before.srv.items():
        for ref_id, old in pairs.items():
            new = now.srv.get(entity, {}).get(ref_id, old)
            if new == old:
                kept.add(old)
            elif move.get(old, new) != new:
                return None
            else:
                move[old] = new
    return None if kept & set(move) else move


def renumber(v, move: dict):
    """params or steps with the ids of one run in another's (moved)."""
    if isinstance(v, dict):
        return {k: renumber(x, move) for k, x in v.items()}
    if isinstance(v, list):
        return [renumber(x, move) for x in v]
    if isinstance(v, (int, str)) and not isinstance(v, bool) and v in move:
        return move[v]
    return v


def wire(ir: dict, tref: dict, raw, id_of):
    """An example's value as JSON: records by their id, id_of(alias)."""
    if raw is None:
        return None
    k = tref["kind"]
    if k == "alias":
        return wire(ir, ir["types"][tref["name"]]["base"], raw, id_of)
    if k == "entity":
        return id_of(raw)
    if k == "list":
        return [wire(ir, tref["of"], x, id_of) for x in raw]
    if k == "struct":
        fields = ir["types"][tref["name"]]["fields"]
        return {f: wire(ir, fields[f]["type"], x, id_of) for f, x in raw.items()}
    return raw


class World:
    """Fresh data on the reference interpreter: the example's given."""

    def __init__(self, ir: dict, ex: dict):
        self.ir, self.ex = ir, ex
        self.driver = R.Driver(ir)
        it = self.driver.it
        self.names: dict = {}
        for g in ex["given"]:
            fields = it.entity_fields(g["create"])
            values = {k: it.data(fields[k]["type"], v, self.names) for k, v in g["set"].items() if k != "state"}
            self.names[g["as"]] = it.create(g["create"], values, g["at"], state=g["set"].get("state"))
        self.now = ex.get("now", run.DEFAULT_NOW)
        self.actor = self.names[ex["actor"]].id if ex.get("actor") in self.names else None

    def call(self, name: str, body: dict) -> dict:
        return self.driver.handle({"call": name, "input": body, "user": self.actor, "now": self.now})

    def dump(self) -> dict:
        return self.driver.dump()

    def wire(self, tref: dict, raw):
        return wire(self.ir, tref, raw, lambda alias: self.names[alias].id)


class Served:
    """The same data on the project's own server: a fresh driver of the backend, its
    transport started on the gate's port, the reference's records written in the given's
    order (seed), the example's actor and time pinned. ids: the pairs of the two sides'
    ids, the reference's to the server's."""

    session: dict | None = None  # what the browser needs to be the actor (the session hook)

    def __init__(self, gate: "Gate", ref: World):
        self.ir = gate.ir
        self.driver = gate.driver()
        try:
            served = self.driver.send(V.Step("serve", {"serve": {"port": gate.api_port}}))
            if "ok" not in served:
                raise SystemExit(no_transport(gate.backend.name, served))
            self.ids = V.Ids(self.ir, text=self.driver.text_ids)
            dump = {e: {r["id"]: r for r in rows} for e, rows in ref.dump().items()}
            for g in ref.ex["given"]:
                me = ref.names[g["as"]]
                rec = dump[me.entity][me.id]
                fields = self.ids.ents[me.entity]["fields"]
                values = {f: self.ids.walk(w, rec.get(f), self.ids.to_server) for f, w in fields.items()}
                answer = self.driver.send(V.Step("seed", {"seed": me.entity, "values": values, "state": rec.get("state")}))
                if "ok" not in answer:
                    raise SystemExit(f"the driver did not take {g['as']} of {ref.ex['at']}: {V.fmt(answer)}")
                self.ids.srv.setdefault(me.entity, {})[me.id] = answer["ok"]
                self.ids.ref.setdefault(me.entity, {})[answer["ok"]] = me.id
            user = self.ids.to_server("User", ref.actor) if ref.actor is not None else None
            pinned = self.driver.send(V.Step("pin", {"pin": {"user": user, "now": ref.now}}))
            if "ok" not in pinned:
                raise SystemExit(f"the driver did not pin the actor: {V.fmt(pinned)}")
            # the actor's session for the project's login, if the project has a session hook
            record = None
            if user is not None:
                rows = self.driver.send(V.DUMP).get("ok", {}).get("User") or []
                record = next((r for r in rows if r.get("id") == user), None)
            session = self.driver.send(V.Step("session", {"session": {"user": record}}))
            if "ok" in session:
                self.session = session["ok"]
            elif session.get("error") != "no_such_call":
                raise SystemExit(f"the project's session hook failed for the actor: {V.fmt(session)}")
        except BaseException:
            self.stop()
            raise
        self.names = {alias: self.ids.to_server(ref.names[alias].entity, ref.names[alias].id) for alias in ref.names}
        self.after = None

    def dump(self) -> dict:
        return self.driver.send(V.DUMP).get("ok") or {}

    def finish(self, ref_after: dict | None = None):
        """Reads the data after the screen, in the reference's ids, and stops."""
        try:
            srv = self.dump()
            self.ids.forget(ref_after or {}, srv)
            self.ids.learn(ref_after or {}, srv)
            self.after = self.ids.dump(srv)
        finally:
            self.stop()

    def stop(self):
        self.driver.stop()

    def wire(self, tref: dict, raw):
        return wire(self.ir, tref, raw, lambda alias: self.names[alias])


def kind(ir: dict, t: dict):
    """How a value is filled in a field (runner.mjs): text int dec bool time dur enum ref,
    or [kind] for a list; None for what no field holds (a struct)."""
    k = t["kind"]
    if k == "alias":
        return kind(ir, ir["types"][t["name"]]["base"])
    if k == "entity":
        return "ref"
    if k == "enum":
        return "enum"
    if k == "list":
        inner = kind(ir, t["of"])
        return [inner] if isinstance(inner, str) else None
    return {"Text": "text", "Email": "text", "Integer": "int", "Decimal": "dec", "Boolean": "bool",
            "Timestamp": "time", "Duration": "dur"}.get(t.get("name"), None if k == "struct" else "text")


def bind(screen: sic_ui.Screen, name: str, op: dict, body: dict) -> tuple[dict, set[str]]:
    """(params, inputs): the screen's params the example's inputs give, and those inputs.
    A param gives the input of the same name and entity; else the only input of its
    entity, if the screen has one param of that entity (Room's room is DeleteRoom's
    record)."""
    params, used = {}, set()
    entity = lambda k: op["input"][k]["type"].get("name") if op["input"][k]["type"]["kind"] == "entity" else None  # noqa: E731
    said = screen.binds.get(name, {})  # what the map says: param -> input, or None
    for p, i in said.items():
        if i is not None and i in body:
            params[p], used = body[i], used | {i}
    for p, e in screen.params.items():
        if p not in said and p in body and p in op["input"] and entity(p) == e:
            params[p], used = body[p], used | {p}
    for p, e in screen.params.items():
        if p in params or p in said or sum(1 for x in screen.params.values() if x == e) != 1:
            continue
        ks = [k for k in op.get("input") or {} if entity(k) == e and k not in used]
        if len(ks) == 1 and ks[0] in body:
            params[p], used = body[ks[0]], used | {ks[0]}
    return params, used


def records(output, answer) -> tuple[str, list[int]] | None:
    """The entity and the ids a query answers, in order; None when it answers no records."""
    if output is None:
        return None
    k = output["kind"]
    if k == "page":
        return output["of"]["name"], [r["id"] for r in (answer or {}).get("items", [])]
    if k == "list" and output["of"]["kind"] == "entity":
        return output["of"]["name"], [r["id"] for r in answer or []]
    if k == "entity":
        return output["name"], [answer["id"]] if isinstance(answer, dict) else []
    return None


def no_transport(driver: str, served: dict) -> str:
    """Why the screens cannot reach the backend, from its driver's answer to `serve`."""
    if served.get("error") == "no_such_call":
        return (f"the backend has no transport: its {driver} driver answers no_such_call to serve, and the "
                f"screens reach the service only through the project's transport (serve, docs/driver.md)")
    return f"the project's transport did not start ({driver} driver): {served.get('error')}: {served.get('detail')}"


# ---- running -----------------------------------------------------------------------------

class Gate:
    def __init__(self, project: Path, ir: dict, ui: sic_ui.UI, out=print, shots: Path | None = None,
                 driver: str | None = None):
        """shots: a folder for the canvas (tools/sic_canvas.py): each example is then
        photographed before its action and after, at each width. driver: the backend's
        driver the screens are served by (default: the first project.yaml names)."""
        self.project, self.ir, self.ui, self.out, self.shots = project, ir, ui, out, shots
        self.driver_name = driver
        self.n, self.current, self.last = 0, None, {}
        # what axe and the width say: the project's quality, reported, not the spec's
        self.warnings: dict[str, set[str]] = {}
        self.screens = sorted(ui.screens.values(), key=lambda s: (not s.home, s.path != "/", s.name))
        self.api_port = free_port()
        self.ui_port = free_port({self.api_port})
        self.ui_url = ui.url.replace("{port}", str(self.ui_port))
        self.locale = ir["project"].get("docs_language") or "en"
        self.timezone = ir["project"].get("timezone") or "UTC"  # a person writes dates in the project's zone

    def start(self):
        gate = gate_folder()
        if self.ui.install and not (self.ui.folder / "node_modules").exists():
            subprocess.run(self.ui.install, cwd=self.ui.folder, check=True)
        self.backend = self.built()
        env = dict(os.environ, SIC_API=self.api_address())
        cmd = [a.replace("{port}", str(self.ui_port)) for a in self.ui.dev]
        # its output in a file: a pipe nobody reads fills up and stops the server
        self.dev_log = tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace")
        self.dev = V.spawn(cmd, cwd=self.ui.folder, env=env, stdout=self.dev_log, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        deadline = time.time() + 90
        while not answers(self.ui_url + "/"):
            if time.time() > deadline or self.dev.poll() is not None:
                self.dev_log.seek(0)
                raise SystemExit(f"the UI did not start ({' '.join(cmd)}): "
                                 f"{'timeout' if self.dev.poll() is None else ''}\n{self.dev_log.read()[-1500:]}")
            time.sleep(0.3)
        self.runner_log = tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace")
        self.runner = V.spawn(["node", "runner.mjs"], cwd=gate, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=self.runner_log, text=True, encoding="utf-8", errors="replace")
        if not self.runner.stdout.readline():
            raise SystemExit(f"the browser did not start: {self.runner_said()}")

    def runner_said(self) -> str:
        self.runner_log.seek(0)
        return self.runner_log.read()[-1500:]

    def api_address(self) -> str:
        """Where the project's transport answers, as the driver's `serve` says: a transport
        under /api, or on https, is reached there."""
        probe = self.driver()
        try:
            served = probe.send(V.Step("serve", {"serve": {"port": self.api_port}}))
        finally:
            probe.stop()
        if "ok" not in served:
            raise SystemExit(no_transport(self.backend.name, served))
        address = served["ok"]
        return address.rstrip("/") if isinstance(address, str) and address.startswith(("http://", "https://")) \
            else f"http://127.0.0.1:{self.api_port}"

    def built(self) -> V.Backend:
        """The project's backend (project.yaml, backend:), built with its build command,
        and the driver the screens are served by."""
        import sic_backend

        backend = sic_backend.read(self.project)
        if backend is None:
            raise SystemExit("the screens need the project's backend, and project.yaml declares none "
                             "(backend:, with the drivers that run it)")
        name = self.driver_name or next(iter(backend.drivers))
        if name not in backend.drivers:
            raise SystemExit(f"the backend has no driver {name} (project.yaml names {', '.join(backend.drivers)})")
        env = sic_backend.environment(sic_backend.write_ir(self.ir, self.project / sic_backend.IR_FILE))
        if backend.build:
            why = sic_backend.build(self.project, backend.build, env)
            if why:
                raise SystemExit(f"the project's backend does not build: {why}")
        return V.Backend(name, backend.drivers[name], self.project, env)

    def driver(self) -> V.Target:
        """A fresh process of the backend's driver: fresh data."""
        try:
            return self.backend.start()
        except V.NotStarted as e:
            raise SystemExit(f"the {self.backend.name} driver of the backend did not start: {e}") from None

    def stop(self):
        """Stops the browser and the dev server with what they started (vite, chromium)."""
        for p in (getattr(self, "runner", None), getattr(self, "dev", None)):
            if p:
                V.end(p, 5)

    def play(self, scenario: dict) -> dict:
        self.runner.stdin.write(json.dumps(scenario) + "\n")
        self.runner.stdin.flush()
        line = self.runner.stdout.readline()
        if not line:
            raise SystemExit(f"the browser stopped: {self.runner_said()}")
        return json.loads(line)

    def through(self, ex: dict, screen: sic_ui.Screen, params: dict, steps: list[dict], names: dict,
                after: dict | None = None, shoot_after: bool = True, probed: V.Ids | None = None):
        """Run a scenario on fresh data on the project's server, at each width: (problems,
        the desktop's data after it, desktop answer). names: the server's ids of the
        example's records, as the probe found them, and probed its pairs of ids; after: the
        reference's data after the call, to pair the records each side made. A run may
        number the records otherwise (an unlinkable entity's ids are random): params and
        steps go to its ids through the interpreter's. The desktop answer says nomatch when
        the screen, with these params, does not show the example's record: the phone is
        then not tried."""
        problems, desktop = [], None
        for vp in VIEWPORTS:
            world = Served(self, World(self.ir, ex))
            try:
                run_params, run_steps = params, steps
                if world.names != names:
                    move = moved(probed, world.ids) if probed is not None else None
                    if move is None or {a: move.get(v, v) for a, v in names.items()} != world.names:
                        raise SystemExit(f"the {self.backend.name} driver numbers the same records differently from "
                                         f"one run to the next ({names} then {world.names}), and the gate cannot "
                                         f"pair them")
                    run_params, run_steps = renumber(params, move), renumber(steps, move)
                sc = {"base": self.ui_url, "url": self.ui_url + screen.url(run_params), "steps": run_steps,
                      "viewport": VIEWPORTS[vp], "axe": vp == "desktop", "locale": self.locale,
                      "timezone": self.timezone, "session": world.session}
                if self.shots:
                    sc["shots"] = {p: str(self.shots / f"{self.n:02d}-{vp}-{p}.jpg") for p in ("before", "confirm", "after")
                                   if p != "after" or shoot_after}
                r = self.play(sc)
                world.finish(after)
            finally:
                world.stop()
            self.last[vp] = r.get("shots", [])
            if vp == "desktop":
                desktop = (world.after, r)
                if r.get("nomatch"):
                    return [], world.after, r
            if not r["ok"]:
                problems.append(f"{vp}: {r['error']}" + (f" (step {r['at'] + 1}: {steps[r['at']]['do']})" if "at" in r else ""))
                continue
            for v in r.get("violations") or []:
                self.warnings.setdefault(screen.name, set()).add(f"axe: {v}")
            if r.get("overflow"):
                self.warnings.setdefault(screen.name, set()).add(f"{vp}: the screen is wider than the window")
        return problems, desktop[0], desktop[1]

    def probe(self, ex: dict) -> tuple[dict, dict, V.Ids]:
        """The example's records on the project's server once: (the server's id of each,
        its data, the pairs of ids)."""
        world = Served(self, World(self.ir, ex))
        try:
            return world.names, world.dump(), world.ids
        finally:
            world.stop()

    def candidates(self, screen: sic_ui.Screen, bound: dict, dump: dict, given_ids: set[int]) -> list[dict]:
        """The params a screen can be opened with: the example's records for the params it
        gives, the records of the right entity for the others (those the example names
        first). dump: the server's data, in its ids."""
        free = [p for p in screen.params if p not in bound]
        if not free:
            return [dict(bound)]
        linked = set(given_ids)
        for rows in dump.values():  # the records the example's records point to
            for r in rows:
                if r["id"] in given_ids:
                    linked |= {v for v in r.values() if isinstance(v, (int, str))}
        options = []
        for p in free:
            ids = [r["id"] for r in dump.get(screen.params[p], [])]
            options.append(sorted(ids, key=lambda i: (i not in linked, V.idkey(i))))
        return [dict(bound, **dict(zip(free, c))) for c in itertools.islice(itertools.product(*options), TRIES)]

    def example(self, ex: dict) -> tuple[str, str]:
        when = ex.get("when") or {}
        if "call" not in when or when.get("kind") == "logic":
            raise NotReachable("it does not call an operation or a query")
        api = World(self.ir, ex)
        name = when["call"]
        op = self.ir["operations"][name]
        given = when.get("with") or {}
        body = {k: api.wire(op["input"][k]["type"], v) for k, v in given.items()}
        if op["kind"] == "query":
            return self.query(ex, api, body)
        screens = [s for s in self.screens if name in s.offers]
        if not screens:
            raise NotReachable(f"no screen offers {name}")
        answer = api.call(name, body)
        code = answer.get("error")
        names, dump, probed = self.probe(ex)
        id_of = lambda alias: names[alias]  # noqa: E731
        shown = {k: wire(self.ir, op["input"][k]["type"], v, id_of) for k, v in given.items()}  # in the server's ids
        reasons, absent = [], None
        for screen in screens:
            bound, used = bind(screen, name, op, shown)
            inputs = {}
            for k, spec in (op.get("input") or {}).items():
                if k in used:
                    continue
                kd = kind(self.ir, spec["type"])
                if kd is None:
                    if k in given:
                        raise NotReachable(f"{name}.{k} is a structure, which no field holds")
                    continue
                if k in shown:
                    inputs[k] = {"kind": kd, "value": shown[k], "given": True}
                else:
                    inputs[k] = {"kind": kd, "value": wire(self.ir, spec["type"], spec.get("default"), id_of),
                                 "given": False}
            steps = [{"do": "op", "op": name, "inputs": inputs}]
            if code:
                steps.append({"do": "error", "op": name, "code": code, "fields": (op.get("error_fields") or {}).get(code, [])})
            ids = {v for k, v in shown.items() if inputs.get(k, {}).get("kind") == "ref"} | set(bound.values())
            for params in self.candidates(screen, bound, dump, ids):
                problems, after, r = self.through(ex, screen, params, steps, names, api.dump(), probed=probed)
                if r.get("nomatch"):
                    reasons.append(f"{screen.name} {params}: {r['nomatch']}")
                    continue
                if r.get("offered") is False and r.get("ok"):
                    absent = absent or (screen, params, problems, after, r)
                    continue
                return self.verdict(ex, api, code, screen, params, problems, after, r)
        if absent:
            return self.verdict(ex, api, code, *absent)
        raise NotReachable("; ".join(reasons))

    def verdict(self, ex, api, code, screen, params, problems, after, r) -> tuple[str, str]:
        name = ex["when"]["call"]
        self.current = {"screen": screen.name, "params": params, "kind": "call", "log": r.get("log", [])}
        where = f"{screen.name} {screen.url(params)}"
        note = ""
        if r.get("offered") is False:
            if code:
                note = f"not offered to the actor ({name} answers {code})"
            else:
                problems.append(f"the screen does not offer {name} to the actor, and the call succeeds")
        if r.get("ok") and after != V.by_id(api.dump()):
            problems.append("the data after the screen differ from the data after the call: "
                            + V.diff(api.dump(), after or {}))
        if problems:
            return "FAIL", f"{where}: " + "; ".join(problems)
        return "ok", where + (f": {note}" if note else f" (shows {code})" if code else "")

    def query(self, ex: dict, api: World, body: dict) -> tuple[str, str]:
        name = ex["when"]["call"]
        op = self.ir["operations"][name]
        if {"after", "limit"} & set(body):
            raise NotReachable("a page after the first is reached by pressing, not by opening a screen")
        reasons = []
        for screen in self.screens:
            if name not in screen.shows:
                continue
            names, dump, pairs = self.probe(ex)
            given = (ex.get("when") or {}).get("with") or {}
            shown = {k: wire(self.ir, op["input"][k]["type"], v, lambda alias: names[alias]) for k, v in given.items()}
            bound, used = bind(screen, name, op, shown)
            if set(shown) - used:
                reasons.append(f"{screen.name} shows {name} with its own inputs, the example gives {', '.join(sorted(set(shown) - used))}")
                continue
            answer = api.call(name, body)
            if "error" in answer:
                steps = [{"do": "error", "op": name, "code": answer["error"], "fields": []}]
            else:
                found = records(op.get("output"), answer["ok"])
                if found is None:
                    raise NotReachable(f"{name} answers no records: the gate checks queries that list records")
                entity, ids = found
                steps = [{"do": "rows", "query": name, "ids": [pairs.to_server(entity, i) for i in ids]}]
            params = self.candidates(screen, bound, dump, set(bound.values()))[0]
            self.current = {"screen": screen.name, "params": params, "kind": "query", "log": []}
            problems, _, _ = self.through(ex, screen, params, steps, names, shoot_after=False, probed=pairs)
            where = f"{screen.name} {screen.url(params)}"
            if problems:
                return "FAIL", f"{where}: " + "; ".join(problems)
            return "ok", where
        raise NotReachable("; ".join(reasons) or f"no screen shows {name}")


def run_gate(project: Path, ir: dict, ui: sic_ui.UI, out=print, results: list | None = None,
             shots: Path | None = None, states: list | None = None, driver: str | None = None) -> int:
    """Run every example through the screens; results, if given, gets (at, name, mark,
    message) for each, mark being ok, FAIL or -- (not reachable). With shots, states gets
    what the canvas shows of each example the screens reach. driver: the backend's driver
    the screens are served by (default: the first project.yaml names)."""
    gate = Gate(project, ir, ui, out, shots=shots, driver=driver)
    failed = reached = 0
    results = results if results is not None else []
    try:
        gate.start()
        for n, ex in enumerate(ir["examples"]):
            gate.n, gate.current, gate.last = n, None, {}
            try:
                mark, msg = gate.example(ex)
            except NotReachable as e:
                out(f"--   {ex['at']}  {ex['name']}\n     not reachable from the screens: {e}")
                results.append((ex["at"], ex["name"], "--", f"not reachable from the screens: {e}"))
                continue
            reached += 1
            failed += mark == "FAIL"
            results.append((ex["at"], ex["name"], mark, msg))
            if states is not None and gate.current:
                states.append({**gate.current, "at": ex["at"], "name": ex["name"], "actor": ex.get("actor"),
                               "mark": mark, "msg": msg, "shots": dict(gate.last)})
            out(f"{'ok  ' if mark == 'ok' else 'FAIL'} {ex['at']}  {ex['name']}\n     {msg}")
    finally:
        gate.stop()
    for screen, warnings in sorted(gate.warnings.items()):
        for w in sorted(warnings):
            out(f"warn {screen}: {w}")
    out(f"\n{reached - failed} passed through the screens, {failed} failed, "
        f"{len(ir['examples']) - reached} not reachable"
        + (f", {sum(map(len, gate.warnings.values()))} warnings (accessibility, width)" if gate.warnings else ""))
    return 1 if failed else 0
