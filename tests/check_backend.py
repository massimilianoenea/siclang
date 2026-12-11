"""sic verify on a project whose backend is its own code (project.yaml, `backend:`),
checked only through its drivers (tools/sic_backend.py, tools/sic_verify.py).

The backend here is the reference interpreter run as a process (tools/sic_refdriver.py),
which is not a backend: it is the oracle, and it lets this test check `sic verify`
itself. On the IR of the spec it must pass: the small project in tests/backend (also
behind drivers that run calls `together` in another serial order or give one up with
retry, and behind one with text ids) and the two examples' specs. Then it is made wrong on purpose, each time in one way, and `sic verify` must
fail with the right message:

  - a rule only an example shows (a body given with a note already there replaces it)
    removed from the driver's IR: the example fails, named with its line;
  - a guarantee of a logic block broken: the logic's cases say which;
  - the line of a rule (`at`) wrong: the example of the error fails;
  - calls run together with lost updates: no serial order explains them, and the
    session is shrunk;
  - an off-by-one in meeting-rooms: the session's failure shrinks to the three requests
    it needs, though dropping a record moves the ids of those made after it;
  - a manifest with targets (the packs, gone), one with no backend, a command that
    cannot be split, a build that fails, a driver that does not start.

Usage: python3 tests/check_backend.py   (needs uv)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
FIXTURE = ROOT / "tests" / "backend"
FAST = ["--sessions", "1", "--steps", "150", "--shrink-seconds", "10"]

if "--inner" not in sys.argv:
    # the drivers run with this Python: the one uv gives, with the spec tools' libraries
    sys.exit(subprocess.run([UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with",
                             "cel-python", "--with", "gherkin-official", "python", __file__, "--inner"]).returncode)

PY = sys.executable
REF = [PY, str(TOOLS / "sic_refdriver.py")]


def project(where: Path, name: str, spec: Path, manifest: str) -> Path:
    p = where / name
    shutil.copytree(spec / "spec", p / "spec")
    (p / "project.yaml").write_text(f"name: {name}\nlanguage: 0.1\ntimezone: Europe/Rome\ntoolchain: sic@0.1.0\n"
                                    + manifest, encoding="utf-8")
    return p


def backend(drivers: dict[str, list[str]], build: list[str] | None = None) -> str:
    lines = ["backend:"]
    if build:
        lines.append(f"  build: {json.dumps(build)}")
    lines.append("  drivers:")
    lines += [f"    {name}: {json.dumps(cmd)}" for name, cmd in drivers.items()]
    return "\n".join(lines) + "\n"


def sic(command: str, p: Path, *args: str, env: dict | None = None) -> tuple[int, str]:
    r = subprocess.run([PY, str(TOOLS / "sic.py"), command, str(p), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env={**os.environ, **(env or {})}, timeout=900)
    return r.returncode, r.stdout + r.stderr


def ir_of(p: Path) -> dict:
    code, out = sic("ir", p, "-o", str(p / "ir.json"))
    assert code == 0, out
    return json.loads((p / "ir.json").read_text(encoding="utf-8"))


def write(ir: dict, path: Path) -> Path:
    path.write_text(json.dumps(ir), encoding="utf-8")
    return path


def walk(node, fn):
    """fn on every dict of the IR's tree."""
    if isinstance(node, dict):
        fn(node)
        for v in node.values():
            walk(v, fn)
    elif isinstance(node, list):
        for v in node:
            walk(v, fn)


failures: list[str] = []


def expect(label: str, code: int, out: str, *needles: str, ok: bool = False) -> None:
    missing = [n for n in needles if n not in out]
    if (code == 0) != ok or missing:
        failures.append(f"{label}: exit {code}" + (f", missing {missing}" if missing else "") + f"\n{out[-4000:]}")
        print(f"FAIL {label}")
    else:
        print(f"ok   {label}")


def float_ids() -> None:
    """An id written 1.0 is the interpreter's id 1: it goes to the server paired as 1 does."""
    sys.path.insert(0, str(TOOLS))
    import sic_verify as V

    ids = V.Ids({"entities": {}, "operations": {}, "logic": {}, "types": {}})
    ids.srv, ids.ref = {"User": {1: 103}}, {"User": {103: 1}}
    got = (ids.to_server("User", 1.0), ids.to_server("User", 1), ids.to_server("User", 2.5))
    ok = got == (103.0, 103, 2.5) and isinstance(got[0], float)
    expect("an id written 1.0 is paired as 1", 0 if ok else 1, f"to_server gave {got}", ok=True)


def main() -> int:
    float_ids()
    with tempfile.TemporaryDirectory(prefix="sic-backend-") as tmp:
        tmp = Path(tmp)
        odd = lambda mode: [PY, str(FIXTURE / "odd_driver.py"), str(TOOLS), mode]  # noqa: E731

        # the reference passes: on the fixture with a build (in the project's folder, with SIC_IR), with
        # calls together in another serial order or given up, with each entity numbered on its own, and
        # with text ids (logic and together included)
        check = ("import os, pathlib, sys; ir = pathlib.Path(os.environ['SIC_IR']); "
                 "sys.exit(not (ir.is_absolute() and ir.exists() and pathlib.Path.cwd() == ir.parents[1]))")
        text = [PY, str(ROOT / "tests" / "text_ids_driver.py"), str(tmp / "notes"), str(TOOLS), *REF]
        drivers = {"memory": REF, "reverse": odd("reverse"), "retry": odd("retry"), "own-ids": odd("own-ids"),
                   "text": text}
        good = project(tmp, "notes", FIXTURE, backend(drivers, [PY, "-c", check]))
        code, out = sic("check", good)
        expect("the fixture checks", code, out, "0 errors", ok=True)
        code, out = sic("verify", good, "--sessions", "2", env={"SIC_VERIFY_CODES": "1"})
        expect("the reference driver passes, with its build", code, out, "OK   build", "OK   memory: the spec's examples (7",
               "OK   memory: logic ByCopies: 40 cases", "together:ok",
               *(f"OK   {d}: the spec's examples" for d in drivers), *(f"OK   {d}: random sessions" for d in drivers),
               "OK   text: logic ByCopies", ok=True)
        for name in ("shopping-list", "meeting-rooms"):
            # own-ids: meeting-rooms takes Users in its input, where 1.0 is the interpreter's User 1
            p = project(tmp, name, ROOT / "examples" / name, backend({"memory": REF, "own-ids": odd("own-ids")}))
            code, out = sic("verify", p, "--sessions", "1", "--steps", "200")
            expect(f"the reference driver passes on {name}", code, out, "OK   memory: the spec's examples",
                   "OK   memory: random sessions", "OK   own-ids: the spec's examples", "OK   own-ids: random sessions",
                   ok=True)

        ir = ir_of(good)

        # a rule only an example shows: AddNote no longer replaces the body
        broken = json.loads(json.dumps(ir))
        then = broken["operations"]["AddNote"]["steps"][1]["then"]
        then[:] = [s for s in then if s.get("op") != "if"]
        p = project(tmp, "no-body", FIXTURE, backend({"memory": REF + [str(write(broken, tmp / "no-body.json"))]}))
        code, out = sic("verify", p, *FAST)
        expect("an example-only rule broken", code, out, "FAIL memory: the spec's examples: 1 of 7 differ",
               "a body given with a note already there replaces its body", '"body": "any brand"')

        # a guarantee broken: with as many copies, by title backwards
        broken = json.loads(json.dumps(ir))
        walk(broken["logic"]["ByCopies"]["guarantees"]["tie_break"],
             lambda n: n.update(op=">=") if n.get("op") == "<=" else None)
        p = project(tmp, "guarantee", FIXTURE, backend({"memory": REF + [str(write(broken, tmp / "guarantee.json"))]}))
        code, out = sic("verify", p, *FAST)
        expect("a logic guarantee broken", code, out, "FAIL memory: logic ByCopies:", "cases break its guarantees",
                "guarantees not met: tie_break", "the only result the guarantees admit")

        # the line of a rule wrong
        broken = json.loads(json.dumps(ir))
        walk(broken["operations"]["RenameNote"]["steps"][0], lambda n: n.update(at="spec/notes.md:1") if "at" in n else None)
        p = project(tmp, "wrong-at", FIXTURE, backend({"memory": REF + [str(write(broken, tmp / "wrong-at.json"))]}))
        code, out = sic("verify", p, *FAST)
        expect("a wrong at", code, out, "an archived note cannot be renamed", '"at": "spec/notes.md:1"')

        # calls together that no serial order explains
        p = project(tmp, "lost-update", FIXTURE, backend({"memory": odd("lost-update")}))
        code, out = sic("verify", p, "--sessions", "2", "--steps", "300", "--shrink-seconds", "30")
        expect("calls together with lost updates", code, out, "OK   memory: the spec's examples",
               "FAIL memory: random sessions", "no serial order", "requests reproduce it")

        # an off-by-one in meeting-rooms (the organizer not counted): the session's failure shrinks to
        # the records it needs, though dropping a record moves the ids of those made after it
        rooms = project(tmp, "rooms", ROOT / "examples" / "meeting-rooms", "")
        broken = ir_of(rooms)
        cond = broken["operations"]["RequestBooking"]["steps"][2]["cond"]
        assert cond["src"] == "size(input.attendees) < input.room.capacity", cond["src"]
        cond["ast"]["op"] = "<="
        p = project(tmp, "off-by-one", ROOT / "examples" / "meeting-rooms",
                    backend({"memory": REF + [str(write(broken, tmp / "off-by-one.json"))]}))
        # one session, on a seed whose session reaches the edge (seed 0's does not)
        code, out = sic("verify", p, "--sessions", "1", "--shrink-seconds", "60", "--seed", "1")
        expect("a failure shrinks across records", code, out, "spec/bookings.md:381  a room too small for the attendees",
               "FAIL memory: random sessions", "3 requests reproduce it", "Then it fails with room_too_small")

        # the manifest and the commands
        p = project(tmp, "targets", FIXTURE, "targets:\n  app: typescript@0.2\n" + backend({"memory": REF}))
        code, out = sic("check", p)
        expect("a manifest with targets", code, out, "E0270 targets: the packs that generated the backend are gone",
               "backend: {build: <command>, drivers:")
        p = project(tmp, "no-backend", FIXTURE, "")
        code, out = sic("verify", p)
        expect("a project with no backend", code, out, "declares no backend: nothing to verify")
        p = project(tmp, "split", FIXTURE, "backend:\n  drivers:\n    memory: python \"driver.py\n")
        code, out = sic("check", p)
        expect("a command that cannot be split", code, out, "project.yaml:7: error: E0270 backend/drivers/memory:",
               "cannot be split into words")
        p = project(tmp, "none", FIXTURE, "backend:\n  drivers: {}\n")
        code, out = sic("check", p)
        expect("a backend with no driver", code, out, "E0270 backend/drivers")
        p = project(tmp, "build", FIXTURE, backend({"memory": REF}, [PY, "-c", "print('no'); raise SystemExit(3)"]))
        code, out = sic("verify", p, *FAST)
        expect("a build that fails", code, out, "FAIL build", "exited with 3", "no")
        p = project(tmp, "silent", FIXTURE, backend({"memory": [PY, "-c", "print('hello')"]}))
        code, out = sic("verify", p, *FAST)
        expect("a driver that does not start", code, out, "FAIL memory: the memory driver did not start: hello")
    for f in failures:
        print(f"\n{f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
