"""The benchmark: the same application built and changed by an agent with SicLang and
without, step by step, measured. A repository tool: sic never calls a model.

    python3 tools/bench/run.py --arm siclang|plain --run NAME [--project library] [--steps 1-6]
                               [--seed siclang-4] [--model sonnet] [--budget-usd 8] [--out bench-runs]

A project is a folder of projects/: its brief.md, its steps/ and its hidden accept.py (a
reference/ implementation passes them). Each run is a fresh workspace
(<out>/<project>-<arm>-<run>/work, or <arm>-<run> for library) with the brief in CLAUDE.md
(the project's brief.md, common.md and the arm's own part; the siclang arm also gets its
skill). Each
step is one headless Claude Code session (`claude -p`, a new session per step, as a change
asked on another day), with the step's request as its prompt. After each step the hidden
acceptance tests (accept.py) run against ./start.sh, for every step so far. Each step
writes <arm>-<run>/step-N.json: the harness's own usage report (tokens, cost, time, turns)
and the tests' results. report.py puts the runs together.

The sessions run with permissions bypassed, in their workspace, with only the project's
settings (no user settings, plugins or MCP servers): run it only on a machine where that is
acceptable. --budget-usd caps each session (the harness's --max-budget-usd). Run the runs one
after another: the agents start and stop servers, and in parallel one can stop another's
session. --seed NAME is the quick measure: the workspace starts from projects/<project>/seeds/NAME
(<arm>-<N>: the project as an agent left it after step N, with the brief and skill of today),
and only the steps after N run (one by default), so a change to the skill or to sic is tried
on one change request in minutes; the full rounds confirm it. BENCH_TRACE=<file> appends each session, step after step, as stream-json, to see
where tokens go (each session starts with a "system" "init" line).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SICLANG = HERE.parents[1]


def workspace(project: Path, arm: str, root: Path, seed: str | None = None) -> Path:
    work = root / "work"
    work.mkdir(parents=True)
    if seed:
        shutil.copytree(project / "seeds" / seed, work, dirs_exist_ok=True)
    brief = (project / "brief.md").read_text(encoding="utf-8") + "\n"
    brief += (HERE / "common.md").read_text(encoding="utf-8")
    brief += (HERE / f"arm-{arm}.md").read_text(encoding="utf-8").replace("{SICLANG}", str(SICLANG))
    (work / "CLAUDE.md").write_text(brief, encoding="utf-8")
    if arm == "siclang":
        shutil.copytree(SICLANG / "skills" / "siclang", work / ".claude" / "skills" / "siclang")
    subprocess.run(["git", "init", "-q"], cwd=work, check=True)
    subprocess.run(["git", "-c", "user.name=bench", "-c", "user.email=bench@example.com", "add", "-A"], cwd=work,
                   check=True)
    subprocess.run(["git", "-c", "user.name=bench", "-c", "user.email=bench@example.com", "commit", "-qm", "brief"],
                   cwd=work, check=True)
    return work


def session(work: Path, prompt: str, model: str, budget: float, timeout: float) -> dict:
    trace = os.environ.get("BENCH_TRACE")  # a file: every session appended as stream-json, to see where tokens go
    cmd = ["claude", "-p", prompt, "--model", model, "--output-format", "stream-json" if trace else "json",
           *(["--verbose"] if trace else []), "--max-budget-usd", str(budget),
           "--setting-sources", "project", "--strict-mcp-config", "--mcp-config", '{"mcpServers": {}}',
           "--permission-mode", "bypassPermissions", "--no-session-persistence"]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        out, err, code = r.stdout, r.stderr, r.returncode
    except subprocess.TimeoutExpired as e:
        out, err, code = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), "timeout", -1
    wall = time.time() - t0
    if trace:
        with open(trace, "a", encoding="utf-8") as f:  # every step, not only the last
            f.write(out if out.endswith("\n") else out + "\n")
        out = next((line for line in reversed(out.splitlines()) if '"type":"result"' in line.replace(" ", "")), "")
    try:
        report = json.loads(out)
    except ValueError:
        report = {"raw": out[-2000:]}
    return {"exit": code, "wall_seconds": round(wall, 1), "stderr": err[-2000:], "harness": report}


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--arm", choices=["siclang", "plain"], required=True)
    p.add_argument("--run", required=True, help="a name for this run (1, 2, trial...)")
    p.add_argument("--project", default="library", help="a folder of tools/bench/projects")
    p.add_argument("--steps", default=None, help="first-last (all by default)")
    p.add_argument("--seed", default=None, help="start from projects/<project>/seeds/<arm>-<N>; runs step N+1 by default")
    p.add_argument("--model", default="sonnet")
    p.add_argument("--budget-usd", type=float, default=8.0)
    p.add_argument("--timeout-minutes", type=float, default=60)
    p.add_argument("--out", type=Path, default=Path("bench-runs"))
    o = p.parse_args(argv[1:])
    project = HERE / "projects" / o.project
    steps = sorted((project / "steps").glob("*.md"))
    seeded = int(o.seed.rsplit("-", 1)[1]) if o.seed else 0
    spec = o.steps or (str(seeded + 1) if o.seed else f"1-{len(steps)}")
    first, last = (int(x) for x in spec.split("-")) if "-" in spec else (int(spec),) * 2
    root = o.out.resolve() / (f"{o.arm}-{o.run}" if o.project == "library" else f"{o.project}-{o.arm}-{o.run}")
    if o.seed and not o.seed.startswith(o.arm + "-"):
        p.error(f"--seed {o.seed} is not a seed of the {o.arm} arm")
    if o.seed and first != seeded + 1:
        p.error(f"--seed {o.seed} starts at step {seeded + 1}")
    work = workspace(project, o.arm, root, o.seed) if first == 1 or o.seed else root / "work"
    for n in range(first, last + 1):
        step = steps[n - 1]
        print(f"{o.arm}-{o.run} step {n} ({step.stem})", flush=True)
        res = session(work, step.read_text(encoding="utf-8"), o.model, o.budget_usd, o.timeout_minutes * 60)
        start = work / "start.sh"
        if start.exists():
            start.chmod(start.stat().st_mode | 0o111)
        tests = subprocess.run([sys.executable, str(project / "accept.py"), str(work), str(n), "-o",
                                str(root / f"step-{n}-tests.json")], capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
        res["tests"] = json.loads((root / f"step-{n}-tests.json").read_text(encoding="utf-8"))
        res["step"], res["arm"], res["run"], res["model"], res["project"] = n, o.arm, o.run, o.model, o.project
        subprocess.run(["git", "add", "-A"], cwd=work)
        subprocess.run(["git", "-c", "user.name=bench", "-c", "user.email=bench@example.com", "commit", "-qm",
                        f"step {n}", "--allow-empty"], cwd=work)
        (root / f"step-{n}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
        h = res["harness"]
        print(f"  {res['wall_seconds']}s, cost {h.get('total_cost_usd')}, turns {h.get('num_turns')}, "
              f"tests {res['tests']['passed']}/{res['tests']['total']}", flush=True)
        print("  " + tests.stdout.strip().replace("\n", "\n  "), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
