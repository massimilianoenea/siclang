"""The benchmark's report: the runs of run.py put together, per step and in total, for
each arm, with the spread across runs.

    python3 tools/bench/report.py <out> [--project library] [--model sonnet] [--runs 1,2,3] [--json data.json]

Prints Markdown tables: per step, the median and the range (min–max) of cost, tokens
(output, and input including the cache), wall time and turns; the tests passed at the end
of each step; and the totals of each run, with the defects left: the hidden tests failing at
the end of each step, summed over the steps (the measure of D57). --json writes the raw numbers per run and step.
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path


def tokens(h: dict) -> tuple[int, int]:
    u = h.get("usage") or {}
    read = (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + \
        (u.get("cache_creation_input_tokens") or 0)
    return read, u.get("output_tokens") or 0


def load(out: Path, runs: list[str] | None, project: str = "library", model: str | None = None) -> list[dict]:
    rows = []
    for f in sorted(out.glob("*-*/step-*.json")):
        if f.name.endswith("-tests.json"):
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if runs and d["run"] not in runs or d.get("project", "library") != project or model and d.get("model") != model:
            continue
        h = d["harness"]
        read, written = tokens(h)
        rows.append({"project": project, "model": d.get("model"), "arm": d["arm"], "run": d["run"], "step": d["step"], "cost": h.get("total_cost_usd") or 0,
                     "input": read, "output": written, "seconds": d["wall_seconds"], "turns": h.get("num_turns") or 0,
                     "passed": d["tests"]["passed"], "total": d["tests"]["total"], "ok": h.get("subtype") == "success"})
    return rows


def spread(xs: list[float], fmt: str) -> str:
    if not xs:
        return "–"
    med = statistics.median(xs)
    return fmt.format(med) + (f" ({fmt.format(min(xs))}–{fmt.format(max(xs))})" if len(xs) > 1 else "")


def main(argv: list[str]) -> int:
    out = Path(argv[1])
    runs = argv[argv.index("--runs") + 1].split(",") if "--runs" in argv else None
    opt = lambda k, default=None: argv[argv.index(k) + 1] if k in argv else default  # noqa: E731
    rows = load(out, runs, opt("--project", "library"), opt("--model"))
    arms = sorted({r["arm"] for r in rows}, key=lambda a: a != "siclang")
    steps = sorted({r["step"] for r in rows})
    print("| Step | Arm | Runs | Cost (USD) | Output tokens | Input tokens (k) | Time (s) | Turns | Tests passed |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for s in steps:
        for a in arms:
            rs = [r for r in rows if r["arm"] == a and r["step"] == s]
            if not rs:
                continue
            tests = ", ".join(f"{r['passed']}/{r['total']}" for r in rs)
            print(f"| {s} | {a} | {len(rs)} | {spread([r['cost'] for r in rs], '{:.2f}')} | "
                  f"{spread([r['output'] for r in rs], '{:,.0f}')} | {spread([r['input'] / 1000 for r in rs], '{:,.0f}')} | "
                  f"{spread([r['seconds'] for r in rs], '{:.0f}')} | {spread([r['turns'] for r in rs], '{:.0f}')} | {tests} |")
    print("\n| Arm | Runs | Cost (USD) | Output tokens | Input tokens (k) | Time (min) | Turns | Tests at the end | Defects left |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for a in arms:
        names = sorted({r["run"] for r in rows if r["arm"] == a})
        tot = []
        for n in names:
            rs = [r for r in rows if r["arm"] == a and r["run"] == n]
            last = max(rs, key=lambda r: r["step"])
            tot.append({"cost": sum(r["cost"] for r in rs), "output": sum(r["output"] for r in rs),
                        "input": sum(r["input"] for r in rs) / 1000, "minutes": sum(r["seconds"] for r in rs) / 60,
                        "turns": sum(r["turns"] for r in rs), "tests": f"{last['passed']}/{last['total']}",
                        "defects": sum(r["total"] - r["passed"] for r in rs)})
        print(f"| {a} | {len(tot)} | {spread([t['cost'] for t in tot], '{:.2f}')} | "
              f"{spread([t['output'] for t in tot], '{:,.0f}')} | {spread([t['input'] for t in tot], '{:,.0f}')} | "
              f"{spread([t['minutes'] for t in tot], '{:.1f}')} | {spread([t['turns'] for t in tot], '{:.0f}')} | "
              f"{', '.join(t['tests'] for t in tot)} | {spread([t['defects'] for t in tot], '{:.0f}')} "
              f"[{', '.join(str(t['defects']) for t in tot)}] |")
    failed = [r for r in rows if not r["ok"]]
    if failed:
        print("\nSessions that did not end with success: " + ", ".join(f"{r['arm']}-{r['run']} step {r['step']}"
                                                                         for r in failed))
    if "--json" in argv:
        Path(argv[argv.index("--json") + 1]).write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
