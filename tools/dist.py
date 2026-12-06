"""Build the distribution of SicLang into a folder: the toolchain, siclang, from
pyproject.toml, as it would go to the index (docs/distribution.md). A tool of this
repository, not of the toolchain.

Usage: uv run --no-project python tools/dist.py <folder>
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def build_toolchain(out: Path) -> Path:
    r = subprocess.run(["uv", "build", "--wheel", "-o", str(out), str(ROOT)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit(f"siclang: the build fails\n{r.stdout}{r.stderr}")
    return next(out.glob("siclang-*.whl"))


def main() -> int:
    p = argparse.ArgumentParser(prog="dist.py")
    p.add_argument("out", type=Path, help="the folder for the wheel")
    o = p.parse_args()
    o.out.mkdir(parents=True, exist_ok=True)
    print(build_toolchain(o.out).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
