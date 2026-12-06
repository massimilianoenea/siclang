"""The exit criterion of phase 7: a new project builds on a clean machine with only sic
installed, fetching only the packs it names (docs/distribution.md).

The machine is simulated: a fresh home, uv cache and sic cache, and an index made of the
wheels tools/dist.py builds from this checkout (UV_FIND_LINKS, UV_NO_INDEX for the packs:
nothing is published). sic is installed with uv tool install from its wheel and runs from
outside the repository, so every pack comes from the index. Then:

- a copy of the shopping list that names only typescript checks, runs its examples and
  builds: the lock pins sic-pack-typescript and sic-pack-postgres with their hashes, the
  cache has those two and not rust, and the build is the one a checkout makes;
- offline, after the project's build folder is gone, it builds again from the cache;
- a lock with a wrong hash stops the build;
- naming typescript@0.1 locks again, at 0.1 (and the build stops: the logic in the
  lockfile is for 0.2, sic upgrade moves it);
- a pack of the project only (a folder) builds with nothing fetched;
- a third-party pack (another distribution under packs) is fetched by its name;
- a manifest asking for another sic says which one to install;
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

UV = shutil.which("uv")
HOME_PYTHONS = Path(os.environ.get("UV_PYTHON_INSTALL_DIR") or Path.home() / ".local/share/uv/python")


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="sic-clean-"))
    wheels = work / "index"
    print("building the wheels...", flush=True)
    toolchain = dist.build_toolchain(wheels)
    for name in dist.PACKS:
        for v in dist.versions(name):
            dist.build_pack(name, v, wheels)
    dist.build_pack("typescript", "0.2", wheels, distribution="acme-sic-typescript")

    env = {
        "PATH": f"{work / 'bin'}:{Path(UV).parent}:/usr/bin:/bin",
        "HOME": str(work / "home"), "XDG_CACHE_HOME": str(work / "cache"), "UV_CACHE_DIR": str(work / "uv-cache"),
        "UV_TOOL_DIR": str(work / "tools"), "UV_TOOL_BIN_DIR": str(work / "bin"), "UV_NO_CONFIG": "1",
        "UV_PYTHON_INSTALL_DIR": str(HOME_PYTHONS), "UV_PYTHON_DOWNLOADS": "never",
    }
    print("installing sic...", flush=True)
    # the Python running this check: the one the machine has (no downloads)
    python = getattr(sys, "_base_executable", None) or sys.executable
    r = subprocess.run([UV, "tool", "install", "--python", python, str(toolchain)], env=env, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout + r.stderr)
        return 1
    packs_env = {**env, "UV_FIND_LINKS": str(wheels), "UV_NO_INDEX": "1"}
    sic_cache = work / "cache" / "sic" / "packs"

    def sic(*args: str, extra: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([str(work / "bin" / "sic"), *args], cwd=work, env={**packs_env, **(extra or {})},
                              capture_output=True, text=True)

    project = work / "new-project"
    shutil.copytree(ROOT / "examples/shopping-list", project,
                    ignore=shutil.ignore_patterns(".sic", "ui", "node_modules", "rust", "packs.txt"))
    manifest = project / "project.yaml"
    base = manifest.read_text(encoding="utf-8")
    base = re.sub(r"\n  also: rust@0\.1[^\n]*", "", base)
    base = re.sub(r"\n# The UI[^\n]*\nui: ui\n?", "\n", base)
    manifest.write_text(base, encoding="utf-8")

    results: list[tuple[str, bool, str]] = []

    def expect(what: str, ok: bool, detail: str = "") -> None:
        results.append((what, ok, detail))
        print(("OK  " if ok else "NO  ") + what + (f" | {detail[:300]}" if detail and not ok else ""), flush=True)

    def licensed(wheel: Path) -> tuple[str, list[str]]:
        """The wheel's License-Expression and License-File lines (D42)."""
        with zipfile.ZipFile(wheel) as z:
            meta = z.read(next(n for n in z.namelist() if n.endswith(".dist-info/METADATA"))).decode("utf-8")
        spdx = re.search(r"^License-Expression: (.*)$", meta, re.M)
        return (spdx[1] if spdx else ""), re.findall(r"^License-File: (.*)$", meta, re.M)

    files = ["LICENSE", "LICENSE-0BSD"]
    for wheel, spdx in [(toolchain, "Apache-2.0"), (next(wheels.glob("sic_pack_typescript-0.2.0-*.whl")), "Apache-2.0 AND 0BSD"),
                        (next(wheels.glob("sic_pack_postgres-*.whl")), "Apache-2.0")]:
        got = licensed(wheel)
        expect(f"{wheel.name.split('-')[0]} declares {spdx} with its two license files", got == (spdx, files), str(got))
    got = licensed(next(wheels.glob("acme_sic_typescript-*.whl")))
    expect("a third-party pack declares no license of SicLang", got == ("", []), str(got))

    r = sic("check", str(project))
    expect("sic check on the new project", r.returncode == 0 and "0 errors" in r.stdout, r.stdout + r.stderr)
    r = sic("test", str(project))
    expect("sic test: the examples pass", r.returncode == 0 and " 0 failed" in r.stdout, r.stdout + r.stderr)
    r = sic("build", str(project), "typescript")
    built = re.search(r"\(sha256:\w+\)", r.stdout)
    expect("sic build typescript, fetching the packs", r.returncode == 0 and built is not None, r.stdout + r.stderr)
    lock = (project / "sic.lock" / "packs.txt").read_text(encoding="utf-8") if (project / "sic.lock" / "packs.txt").exists() else ""
    expect("the lock pins typescript 0.2.0 and postgres 0.1.0 with their hashes",
           "sic-pack-typescript==0.2.0" in lock and "sic-pack-postgres==0.1.0" in lock and lock.count("--hash=sha256:") >= 2,
           lock)
    cached = sorted(p.name for p in sic_cache.glob("*/*") if p.is_dir() and not p.name.endswith(".dist-info"))
    expect("the cache has typescript and postgres, not rust", cached == ["postgres", "typescript"], str(cached))

    checkout = subprocess.run(["uv", "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with",
                               "cel-python", "python", str(ROOT / "tools/sic.py"), "build", str(project), "typescript"],
                              capture_output=True, text=True)
    same = re.search(r"\(sha256:\w+\)", checkout.stdout)
    expect("the build is the one a checkout makes", built is not None and same is not None and built[0] == same[0],
           f"{built and built[0]} vs {same and same[0]}")

    shutil.rmtree(project / ".sic")
    r = sic("build", str(project), "typescript", extra={"UV_OFFLINE": "1"})
    expect("offline, from the cache", r.returncode == 0 and built is not None and built[0] in r.stdout, r.stdout + r.stderr)

    lockfile = project / "sic.lock" / "packs.txt"
    good = lockfile.read_text(encoding="utf-8")
    digest = re.search(r"--hash=sha256:([0-9a-f]+)", good)[1]
    lockfile.write_text(good.replace(digest, ("0" if digest[0] != "0" else "1") + digest[1:], 1), encoding="utf-8")
    shutil.rmtree(sic_cache)
    r = sic("build", str(project), "typescript")
    expect("a lock with a wrong hash stops the build", r.returncode != 0 and "hash" in (r.stdout + r.stderr).lower(),
           r.stdout + r.stderr)
    lockfile.write_text(good, encoding="utf-8")

    manifest.write_text(base.replace("typescript@0.2", "typescript@0.1"), encoding="utf-8")
    r = sic("build", str(project), "typescript")
    # the pack at 0.1 is loaded, and finds the logic of the lockfile written for 0.2
    expect("typescript@0.1 locks again, at 0.1",
           "sic-pack-typescript==0.1.0" in lockfile.read_text(encoding="utf-8") and "the project builds with typescript@0.1" in r.stdout,
           r.stdout + r.stderr)

    (project / "packs").mkdir()
    for name in ("typescript", "postgres"):
        shutil.copytree(ROOT / "targets" / name, project / "packs" / name, ignore=shutil.ignore_patterns("__pycache__"))
    manifest.write_text(base + "\npacks:\n  typescript: packs/typescript\n", encoding="utf-8")
    shutil.rmtree(sic_cache, ignore_errors=True)
    r = sic("build", str(project), "typescript", extra={"UV_OFFLINE": "1"})
    expect("a pack of the project only, nothing fetched",
           r.returncode == 0 and built is not None and built[0] in r.stdout and not sic_cache.exists(), r.stdout + r.stderr)
    shutil.rmtree(project / "packs")

    manifest.write_text(base + "\npacks:\n  typescript: acme-sic-typescript\n", encoding="utf-8")
    r = sic("build", str(project), "typescript")
    expect("a third-party pack, by its distribution", r.returncode == 0 and "acme-sic-typescript==0.2.0" in lockfile.read_text(encoding="utf-8"),
           r.stdout + r.stderr)

    manifest.write_text(base.replace("toolchain: sic@0.1.0", "toolchain: sic@0.2.0"), encoding="utf-8")
    r = sic("check", str(project))
    expect("another sic: the manifest says which to install", r.returncode != 0 and "uv tool install siclang==0.2" in r.stderr,
           r.stdout + r.stderr)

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
