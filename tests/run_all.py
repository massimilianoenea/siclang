"""Run SicLang's checks: the tests/check_*.py scripts and sic test / sic verify on the
examples. One line per check with its exit code and time; the output of a failing check
is printed whole at the end. Exits 1 if any check fails.

The checks need uv, Node.js, a Rust toolchain and, for the database cases, Postgres at
SIC_DATABASE_URL (without it some checks start one with Docker, others skip Postgres).

Usage: python3 tests/run_all.py [--only NAME ...] [--group N/M] [--keep DIR]
  --only   run only these checks (check_targets, examples, ...)
  --group  run the N-th of M groups of about the same length (for CI)
  --keep   write each check's output to DIR/<name>.txt
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
PY = [UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python",
      "--with", "psycopg[binary]", "python"]

# Minutes each takes in CI (4 cores), to split them into groups of about the same length.
CHECKS = {
    "check_screens_gate": 8, "check_targets": 5.6, "check_autofix": 3.8, "check_design": 3.6,
    "examples": 3.3, "check_native": 2.5, "check_upgrade": 2.4, "check_ids": 2, "check_telemetry": 1.9,
    "check_schedules": 1.5, "check_maps": 0.9, "check_drizzle": 0.5, "check_mutations": 0.5,
    "check_concurrency": 0.4, "check_migrations": 0.4, "check_distribution": 0.1, "check_pack": 0.1,
    "check_api_schema": 0.1, "check_sql": 0.1, "check_docs": 0.1, "check_screens": 0.1,
    "check_variance": 1.8, "check_backend": 0.4, "check_edges": 0.4,
}


def groups(n: int) -> list[list[str]]:
    """The checks in n groups, the longest first into the lightest group."""
    out: list[list[str]] = [[] for _ in range(n)]
    load = [0.0] * n
    for name, minutes in sorted(CHECKS.items(), key=lambda kv: -kv[1]):
        i = load.index(min(load))
        out[i].append(name)
        load[i] += minutes
    return out


def commands(name: str) -> list[tuple[str, list[str]]]:
    if name != "examples":
        return [(name, PY + [str(ROOT / "tests" / f"{name}.py")])]
    return [(f"sic {c} {ex.name}", PY + [str(ROOT / "tools" / "sic.py"), c, str(ex)])
            for ex in sorted((ROOT / "examples").iterdir()) if (ex / "project.yaml").exists()
            for c in ("test", "verify")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--group")
    ap.add_argument("--keep")
    a = ap.parse_args()
    names = list(CHECKS)
    if a.group:
        n, m = (int(x) for x in a.group.split("/"))
        names = groups(m)[n - 1]
    if a.only:
        unknown = [x for x in a.only if x not in CHECKS]
        if unknown:
            print(f"unknown checks: {', '.join(unknown)}; the checks are {', '.join(CHECKS)}")
            return 2
        names = [x for x in names if x in a.only]
    keep = Path(a.keep) if a.keep else None
    if keep:
        keep.mkdir(parents=True, exist_ok=True)
    failed: list[tuple[str, str]] = []
    for name in names:
        for label, cmd in commands(name):
            start = time.time()
            r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
            out = r.stdout + r.stderr
            if keep:
                (keep / f"{label.replace(' ', '-')}.txt").write_text(out, encoding="utf-8")
            print(f"{'OK  ' if r.returncode == 0 else 'FAIL'} {label} ({time.time() - start:.0f}s)", flush=True)
            if r.returncode:
                failed.append((label, out))
    for label, out in failed:
        print(f"\n===== {label} =====\n{out[-20000:]}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
