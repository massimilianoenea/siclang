"""A copy of a project whose backend is the reference interpreter run as a driver
(tools/sic_refdriver.py), for the checks that try the language and sic itself rather
than a project's backend: the examples and sessions of `sic verify` go through the
driver's wire (seeds, calls, logic, together) and back, against the interpreter.

The interpreter is the oracle, not a backend: a project that declared it would verify
nothing (docs/native.md). Here it only lets a check run `sic verify` without a backend
of its own.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
LIBS = ["--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python", "--with", "gherkin-official"]


def under_uv(script: str) -> None:
    """Runs the calling check again with the spec tools' libraries (uv), unless it already
    has them: the drivers it declares run with the same Python."""
    if "--inner" not in sys.argv:
        r = subprocess.run([UV, "run", "--no-project", *LIBS, "python", script, *sys.argv[1:], "--inner"])
        sys.exit(r.returncode)


def reference() -> list[str]:
    return [sys.executable, str(TOOLS / "sic_refdriver.py")]


def copy(example: str, to: Path, drivers: dict[str, list[str]] | None = None, ui: bool = False) -> Path:
    """A copy of examples/<example> at `to`, its backend replaced by `drivers` (default: the
    reference interpreter on memory), without its UI unless ui."""
    shutil.copytree(ROOT / "examples" / example, to,
                    ignore=shutil.ignore_patterns(".sic", "node_modules", "native", *(() if ui else ("ui",))))
    use(to, drivers or {"memory": reference()}, ui)
    return to


def use(project: Path, drivers: dict[str, list[str]], ui: bool = False) -> None:
    """project.yaml with these drivers as its backend: name, language, docs_language,
    timezone and toolchain as they were."""
    text = (project / "project.yaml").read_text(encoding="utf-8")
    keep = [m.group(0) for m in re.finditer(r"^(name|language|docs_language|timezone|toolchain|ui):[^\n]*$", text, re.M)
            if ui or not m.group(0).startswith("ui:")]
    lines = keep + ["backend:", "  drivers:"] + [f"    {n}: {json.dumps(cmd)}" for n, cmd in drivers.items()]
    (project / "project.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def sic(*args: str, timeout: float = 1800) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOLS / "sic.py"), *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)
