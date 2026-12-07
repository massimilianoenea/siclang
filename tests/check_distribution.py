"""A new project is checked on a clean machine with only sic installed
(docs/distribution.md): the toolchain is one distribution, siclang, and fetches nothing
else.

The machine is simulated: a fresh home and uv cache, and an index made of the wheel
tools/dist.py builds from this checkout (UV_FIND_LINKS: nothing is published). sic is
installed with uv tool install from its wheel and runs from outside the repository.
Then:

- the wheel declares Apache-2.0 with its two license files (D42), and holds the tools,
  the driver's contract and the schemas, and no test tool;
- sic --version is the toolchain's;
- a copy of the meeting rooms, with its own backend (Python, in native/python), checks,
  runs its examples and passes sic verify offline: the driver's contract and the gate
  come with the toolchain;
- a manifest with targets: (the packs, D52) says what to write instead;
- a manifest asking for another sic says which one to install;
- the screens' gate installs its browser side once, in the user's cache, even when sic's
  installation is read-only;
- the tools read and write their files in UTF-8.

Usage: uv run --no-project python tests/check_distribution.py   (needs uv; the network,
once, for sic's own dependencies and hatchling)
"""
from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import dist  # noqa: E402
import sic_project  # noqa: E402

UV = shutil.which("uv")
HOME_PYTHONS = Path(os.environ.get("UV_PYTHON_INSTALL_DIR") or Path.home() / ".local/share/uv/python")


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="sic-clean-"))
    wheels = work / "index"
    print("building the wheel...", flush=True)
    toolchain = dist.build_toolchain(wheels)

    env = {
        "PATH": f"{work / 'bin'}:{Path(UV).parent}:/usr/bin:/bin",
        "HOME": str(work / "home"), "XDG_CACHE_HOME": str(work / "cache"), "UV_CACHE_DIR": str(work / "uv-cache"),
        "UV_TOOL_DIR": str(work / "tools"), "UV_TOOL_BIN_DIR": str(work / "bin"), "UV_NO_CONFIG": "1",
        "UV_PYTHON_INSTALL_DIR": str(HOME_PYTHONS), "UV_PYTHON_DOWNLOADS": "never",
    }
    print("installing sic...", flush=True)
    # the Python running this check: the one the machine has (no downloads)
    python = getattr(sys, "_base_executable", None) or sys.executable
    r = subprocess.run([UV, "tool", "install", "--python", python, str(toolchain)], env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout + r.stderr)
        return 1

    def sic(*args: str, extra: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([str(work / "bin" / "sic"), *args], cwd=work, env={**env, **(extra or {})},
                              capture_output=True, text=True, encoding="utf-8", errors="replace")

    results: list[tuple[str, bool, str]] = []

    def expect(what: str, ok: bool, detail: str = "") -> None:
        results.append((what, ok, detail))
        print(("OK  " if ok else "NO  ") + what + (f" | {detail[:600]}" if detail and not ok else ""), flush=True)

    with zipfile.ZipFile(toolchain) as z:
        names = z.namelist()
        meta = z.read(next(n for n in names if n.endswith(".dist-info/METADATA"))).decode("utf-8")
    spdx = re.search(r"^License-Expression: (.*)$", meta, re.M)
    got = ((spdx[1] if spdx else ""), re.findall(r"^License-File: (.*)$", meta, re.M))
    expect("siclang declares Apache-2.0 with its two license files", got == ("Apache-2.0", ["LICENSE", "LICENSE-0BSD"]),
           str(got))
    needed = ["siclang/tools/sic.py", "siclang/tools/sic_verify.py", "siclang/targets/driver/contract.py",
              "siclang/docs/project.schema.json", "siclang/docs/sic.schema.json", "siclang/tools/gate/runner.mjs"]
    unwanted = [n for n in names if n.startswith("siclang/") and (
        n.startswith("siclang/targets/") and not n.startswith("siclang/targets/driver/")
        or n.endswith(("tools/dist.py", "tools/sic_refdriver.py")) or "node_modules" in n or "/tools/bench/" in n)]
    missing = [n for n in needed if n not in names]
    expect("the wheel holds the tools, the driver's contract and the schemas, and no test tool",
           not missing and not unwanted, f"missing {missing}, unwanted {unwanted}")

    r = sic("--version")
    expect("sic --version", r.stdout.strip() == f"sic {sic_project.toolchain_version()}", r.stdout + r.stderr)

    project = work / "new-project"
    shutil.copytree(ROOT / "examples/meeting-rooms", project,
                    ignore=shutil.ignore_patterns(".sic", "ui", "node_modules", "__pycache__"))
    manifest = project / "project.yaml"
    base = manifest.read_text(encoding="utf-8")
    base = re.sub(r"\n# [^\n]*\nui: ui\n?", "\n", base)
    # the backend's drivers with this Python: the machine's /usr/bin may have an older one
    base = base.replace("python3 native/python/driver.py", f"{python} native/python/driver.py")
    manifest.write_text(base, encoding="utf-8")

    r = sic("check", str(project))
    expect("sic check on the new project", r.returncode == 0 and "0 errors" in r.stdout, r.stdout + r.stderr)
    r = sic("test", str(project))
    expect("sic test: the examples pass", r.returncode == 0 and " 0 failed" in r.stdout, r.stdout + r.stderr)
    r = sic("verify", str(project), "--sessions", "1", "--steps", "100", extra={"UV_OFFLINE": "1"})
    out = r.stdout + r.stderr
    expect("sic verify, offline, on the project's own backend",
           r.returncode == 0 and "OK   memory: the spec's examples" in out and "OK   sqlite: random sessions" in out, out)

    manifest.write_text(base + "\ntargets:\n  app: typescript@0.2\n", encoding="utf-8")
    r = sic("check", str(project))
    out = r.stdout + r.stderr
    expect("a manifest with targets says what to write instead",
           r.returncode != 0 and "E0270 targets: the packs that generated the backend are gone" in out, out)

    manifest.write_text(base.replace("toolchain: sic@0.1.0", "toolchain: sic@0.2.0"), encoding="utf-8")
    r = sic("check", str(project))
    expect("another sic: the manifest says which to install", r.returncode != 0 and "uv tool install siclang==0.2" in r.stderr,
           r.stdout + r.stderr)

    # the screens' gate installs its browser side in the user's cache, never in sic's installation,
    # which may be read-only (#22): npm and npx stand in for the real ones (no network)
    fake = work / "fake-npm"
    fake.mkdir()
    for name, does in (("npm", 'mkdir -p node_modules && echo npm >> "$FAKE_LOG"'), ("npx", 'echo npx >> "$FAKE_LOG"')):
        (fake / name).write_text(f"#!/bin/sh\n{does}\n", encoding="utf-8")
        (fake / name).chmod(0o755)
    installed = next((work / "tools" / "siclang").glob("lib/python*/site-packages/siclang"))
    for f in installed.rglob("*"):
        f.chmod(f.stat().st_mode & ~0o222)
    log = work / "fake-npm.log"
    call = ("import sys; sys.path.insert(0, sys.argv[1]); import sic_ui_gate as G; "
            "print(G.gate_folder()); print(G.gate_folder())")
    r = subprocess.run([str(work / "tools" / "siclang" / "bin" / "python"), "-c", call, str(installed / "tools")],
                       env={**env, "PATH": f"{fake}:{env['PATH']}", "FAKE_LOG": str(log)}, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    folders = set(r.stdout.split())
    folder = Path(next(iter(folders))) if len(folders) == 1 else None
    ran = log.read_text(encoding="utf-8").split() if log.exists() else []
    expect("the screens' gate installs once in the user's cache, outside a read-only sic",
           r.returncode == 0 and folder is not None and folder.parent == work / "cache" / "siclang" / "gate"
           and (folder / ".ready").exists() and (folder / "node_modules").is_dir() and (folder / "runner.mjs").exists()
           and ran == ["npm", "npx"] and not (installed / "tools" / "gate" / "node_modules").exists(),
           f"{r.stdout}{r.stderr} ran {ran}")
    for f in installed.rglob("*"):
        f.chmod(f.stat().st_mode | 0o200)

    # the files are read and written in UTF-8 whatever the system's locale
    def loose_calls(f: Path) -> list[str]:
        out = []
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            keys = {k.arg for k in node.keywords}
            text = any(k.arg == "text" and getattr(k.value, "value", None) is True for k in node.keywords)
            if "encoding" not in keys and (name in ("read_text", "write_text")
                                           or name in ("run", "Popen", "spawn") and text):
                out.append(f"{f.relative_to(ROOT)}:{node.lineno}")
        return out

    loose = [x for folder in ("tools", "targets") for f in sorted((ROOT / folder).rglob("*.py"))
             if "node_modules" not in f.parts for x in loose_calls(f)]
    expect("the tools read and write files in UTF-8", not loose, "\n".join(loose))

    shutil.rmtree(work, ignore_errors=True)
    wrong = sum(not ok for _, ok, _ in results)
    print(f"\n{len(results) - wrong} of {len(results)} as expected")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
