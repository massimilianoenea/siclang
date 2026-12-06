"""Build the distributions of SicLang into a folder: the toolchain (siclang, from
pyproject.toml) and one wheel for each version of each official pack (sic-pack-<name>),
as they would go to the index (docs/distribution.md). A tool of this repository, not of
the toolchain: a third-party pack is an ordinary Python distribution, built its own way.

A pack's versions live side by side in its folder (VERSIONS in its generate.py); each one
is released as a distribution of its own, <version>.<patch>, so that a manifest naming
typescript@0.2 gets sic-pack-typescript 0.2.x. The wheel holds the pack's folder under
its name (typescript/generate.py, typescript/runtime/...) and depends on the packs it
imports (postgres, for its neutral layer of reads).

Usage: uv run --no-project python tools/dist.py <folder> [--pack NAME]... [--no-toolchain]
"""
from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATCH = 0  # the patch release of every pack version built here
HATCHLING = "hatchling==1.29.0"

# name: (what it is, the packs it imports)
PACKS = {
    "typescript": ("the TypeScript target pack: a service, Drizzle, node:test", ["postgres"]),
    "rust": ("the Rust target pack: a service, SQL on Postgres, cargo test", ["postgres"]),
    "postgres": ("the database pack: the neutral layer of reads and its SQL", []),
}


def versions(name: str) -> list[str]:
    """The versions a pack's folder serves."""
    folder = ROOT / "targets" / name
    if (folder / "generate.py").exists():
        sys.path[:0] = [str(ROOT / "targets" / "driver")]
        spec = importlib.util.spec_from_file_location(f"dist_{name}", folder / "generate.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return list(mod.VERSIONS)
    spec = importlib.util.spec_from_file_location(f"dist_{name}", folder / "plan.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return [mod.PACK.split("@", 1)[1]]


def release(version: str) -> str:
    return f"{version}.{PATCH}"


def build_pack(name: str, version: str, out: Path, *, distribution: str | None = None,
               folder: Path | None = None) -> Path:
    """One wheel: the pack's folder under its name, at one of its versions."""
    what, deps = PACKS.get(name, (f"the {name} pack", []))
    dist = distribution or f"sic-pack-{name}"
    requires = ", ".join(f'"sic-pack-{d}=={versions(d)[-1]}.*"' for d in deps)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        shutil.copytree(folder or ROOT / "targets" / name, stage / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "node_modules", "target"))
        # An official pack is Apache-2.0, and the runtime files it copies into a build are
        # 0BSD (LICENSE-0BSD); a third-party pack says its own license, its own way.
        license = ""
        if name in PACKS and folder is None and distribution is None:
            for f in ("LICENSE", "LICENSE-0BSD"):
                shutil.copy2(ROOT / f, stage / f)
            spdx = "Apache-2.0 AND 0BSD" if (stage / name / "runtime").is_dir() else "Apache-2.0"
            license = f'license = "{spdx}"\nlicense-files = ["LICENSE", "LICENSE-0BSD"]\n'
        (stage / "pyproject.toml").write_text(f'''[build-system]
requires = ["{HATCHLING}"]
build-backend = "hatchling.build"

[project]
name = "{dist}"
version = "{release(version)}"
description = "SicLang {name}@{version}: {what}"
requires-python = ">=3.11"
dependencies = [{requires}]
{license}classifiers = ["Operating System :: MacOS", "Operating System :: POSIX :: Linux"]

[tool.hatch.build.targets.wheel]
only-include = ["{name}"]
''', encoding="utf-8")
        r = subprocess.run(["uv", "build", "--wheel", "-o", str(out), str(stage)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            raise SystemExit(f"{dist} {release(version)}: the build fails\n{r.stdout}{r.stderr}")
    return out / f"{dist.replace('-', '_')}-{release(version)}-py3-none-any.whl"


def build_toolchain(out: Path) -> Path:
    r = subprocess.run(["uv", "build", "--wheel", "-o", str(out), str(ROOT)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit(f"siclang: the build fails\n{r.stdout}{r.stderr}")
    return next(out.glob("siclang-*.whl"))


def main() -> int:
    p = argparse.ArgumentParser(prog="dist.py")
    p.add_argument("out", type=Path, help="the folder for the wheels")
    p.add_argument("--pack", action="append", choices=sorted(PACKS), help="only these packs (default: all)")
    p.add_argument("--no-toolchain", action="store_true", help="only the packs")
    o = p.parse_args()
    o.out.mkdir(parents=True, exist_ok=True)
    if not o.no_toolchain:
        print(build_toolchain(o.out).name)
    for name in o.pack or sorted(PACKS):
        for v in versions(name):
            print(build_pack(name, v, o.out).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
