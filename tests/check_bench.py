"""The benchmark's hidden tests are right: for every project of tools/bench/projects, its
reference implementation passes all of its acceptance tests (accept.py, every step), and
every seed of the quick measure (seeds/<arm>-<N>) passes the tests of its first N steps.

The benchmark itself calls a model and runs by hand (tools/bench/run.py); this only checks
the tests it would grade with. Standard library only.

Usage: python3 tests/check_bench.py
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "tools" / "bench" / "projects"


def main() -> int:
    bad = []
    for project in sorted(p for p in PROJECTS.iterdir() if (p / "accept.py").exists()):
        steps = len(list((project / "steps").glob("*.md")))
        with tempfile.TemporaryDirectory() as tmp:
            for f in (project / "reference").iterdir():
                shutil.copy(f, tmp)
            (Path(tmp) / "start.sh").chmod(0o755)
            r = subprocess.run([sys.executable, str(project / "accept.py"), tmp, str(steps)], capture_output=True,
                               text=True, encoding="utf-8", timeout=300)
        last = (r.stdout.strip().splitlines() or ["(no output)"])[-1]
        ok = r.returncode == 0
        print(f"{'ok  ' if ok else 'FAIL'} {project.name}: the reference passes its {steps} steps ({last})")
        if not ok:
            print(r.stdout[-2000:] + r.stderr[-2000:])
            bad.append(project.name)
        for seed in sorted((project / "seeds").iterdir()) if (project / "seeds").exists() else []:
            n = seed.name.rsplit("-", 1)[1]
            with tempfile.TemporaryDirectory() as tmp:
                shutil.copytree(seed, tmp, dirs_exist_ok=True)
                (Path(tmp) / "start.sh").chmod(0o755)
                r = subprocess.run([sys.executable, str(project / "accept.py"), tmp, n], capture_output=True,
                                   text=True, encoding="utf-8", timeout=300)
            last = (r.stdout.strip().splitlines() or ["(no output)"])[-1]
            print(f"{'ok  ' if r.returncode == 0 else 'FAIL'} {project.name}: the seed {seed.name} passes its {n} steps ({last})")
            if r.returncode:
                print(r.stdout[-2000:] + r.stderr[-2000:])
                bad.append(f"{project.name}/{seed.name}")
    print(f"\n{len(bad)} failing" if bad else "\nall passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
