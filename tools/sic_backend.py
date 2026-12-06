"""A project's backend as project.yaml declares it: its own code, which sic checks only
through sic-driver@0.1 (targets/driver/contract.py, tools/sic_verify.py). A project that
declares none has its spec checked and its examples run, and nothing verified.

    backend:
      build: npm ci --prefix native/typescript          # optional, run once before the drivers
      drivers:                                          # one or more, by the store they run on
        memory: node native/typescript/driver.ts
        sqlite: [node, native/typescript/driver.ts, --store, sqlite]

A command is a string, split into words as a POSIX shell splits them (shlex: quotes and
backslashes, but no pipes, variables or globs: nothing runs through a shell), or the
list of its words. Every command runs in the project's folder, with the environment sic
runs with plus SIC_IR, the absolute path of the IR sic wrote for this run (JSON, in the
project's .sic/). The drivers also get SIC_DRIVER=1 and SIC_DRIVER_OUT (docs/driver.md).
What the commands are, and which language and libraries they start, is the project's
choice: sic only runs them.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

IR_FILE = Path(".sic") / "ir.json"


@dataclass
class Backend:
    build: list[str] | None
    drivers: dict[str, list[str]]


def words(v) -> list[str]:
    """A command's words; ValueError says why it is not a command."""
    if isinstance(v, str):
        try:
            out = shlex.split(v)
        except ValueError as e:
            raise ValueError(f"{v!r} cannot be split into words: {e} (quote it, or write the command as a list)")
    elif isinstance(v, list) and all(isinstance(x, str) for x in v):
        out = list(v)
    else:
        raise ValueError(f"{json.dumps(v)} is not a command: a string, or a list of its words")
    if not out or not out[0]:
        raise ValueError("the command is empty")
    return out


# Keys of the manifest from the time of the packs, gone with them (D52): what to write instead.
RETIRED = {
    "targets": "the packs that generated the backend are gone (D52): the backend is the project's own code, "
               "declared as backend: {build: <command>, drivers: {memory: <command>, ...}} (docs/native.md)",
    "packs": "packs are gone (D52): nothing is fetched; the backend is the project's own code, declared under "
             "backend: (docs/native.md)",
}


def problems(manifest: dict) -> list[tuple[list[str], str]]:
    """What is wrong with the manifest's backend beyond its shape (docs/project.schema.json
    says that): (the path of the key, the message)."""
    out = [([key], why) for key, why in RETIRED.items() if key in manifest]
    backend = manifest.get("backend")
    if backend is None:
        return out
    if not isinstance(backend, dict):
        return out
    commands = [(["backend", "build"], backend["build"])] if backend.get("build") is not None else []
    drivers = backend.get("drivers")
    if isinstance(drivers, dict):
        commands += [(["backend", "drivers", str(name)], cmd) for name, cmd in drivers.items()]
    for path, cmd in commands:
        if isinstance(cmd, (str, list)):
            try:
                words(cmd)
            except ValueError as e:
                out.append((path, str(e)))
    return out


def read(project: Path) -> Backend | None:
    """The backend the manifest declares, or None (a project that declares none: its
    spec is checked and its examples run, but nothing is verified). A manifest that `sic
    check` rejects stops here with the first problem."""
    import sic_project

    m = sic_project.manifest(project)
    wrong = problems(m)
    b = m.get("backend")
    if b is None and not wrong:
        return None
    if not wrong and (not isinstance(b, dict) or not isinstance(b.get("drivers"), dict) or not b["drivers"]):
        wrong = [(["backend", "drivers"], "the backend names no driver: drivers maps a store's name to the "
                                          "command that starts its driver")]
    if wrong:
        path, message = wrong[0]
        raise SystemExit(f"{project / 'project.yaml'}: error: E0270 {'/'.join(path)}: {message} (sic check says more)")
    return Backend(build=words(b["build"]) if b.get("build") is not None else None,
                   drivers={str(name): words(cmd) for name, cmd in b["drivers"].items()})


def write_ir(ir: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ir, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return path


def environment(ir_path: Path) -> dict:
    """The environment of the build and of the drivers."""
    env = dict(os.environ)
    env["SIC_IR"] = str(ir_path.resolve())
    return env


def build(project: Path, cmd: list[str], env: dict, timeout: float = 900) -> str | None:
    """Runs the build command; None, or why it failed (its output's end)."""
    from sic_verify import program

    try:
        r = subprocess.run(program(cmd, env), cwd=project, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except FileNotFoundError as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return f"`{shlex.join(cmd)}` did not end in {timeout:.0f}s"
    if r.returncode != 0:
        return f"`{shlex.join(cmd)}` exited with {r.returncode}:\n{(r.stdout + r.stderr)[-3000:].rstrip()}"
    return None
