"""The exit criterion of phase 4: an error in production becomes a reproducible case,
attributed to whoever must fix it, and a fix of the backend is checked against it,
without touching the spec.

The backends are the examples' own code (project.yaml, backend:): on a copy of each, a
program of the project's plays production, its service with the project's incidents
hook (incidents.ts, incidents.py: one file each in INCIDENTS_DIR), driven line by line
as sic drives a driver. Its code is broken on purpose, a request fails with internal,
and the service hands the incident to the hook. Then `sic fix` on the incident, and the
test plays the AI that writes the code again before `sic fix --check`.

The shopping list (TypeScript): a family with a list of four items asks for the route
(ShoppingRoute, which calls the logic OrderForShopping). The incident keeps only the
records the call read and those they point to: the family, its list and its items, not
another family with its own list.

  1. guarantee: ordering.ts walks the aisles backwards, breaking the guarantee
     aisles_ascending. sic fix says LOGIC with the guarantee; written again correctly,
     --check says FIXED;
  2. wrong answer: the same, written again with the same bug: the incident still fails,
     NOT FIXED;
  3. other cases: the same, written again with a bug the incident cannot see (even
     aisles walked by ascending shelf): the incident passes, the logic's cases through
     the driver's `logic` request do not, NOT FIXED;
  4. crash: ordering.ts throws: the error names the logic, sic fix says LOGIC ... failed;
     written again, FIXED;
  5. backend: app.ts throws before the step that calls the logic: the interpreter
     answers, the backend does not, sic fix says BACKEND; fixed, FIXED.

The meeting rooms (Python), the example "a request becomes a booking once confirmed":

  6. backend: app.py fails while confirming: BACKEND; fixed, FIXED.

In every case the spec is not changed, and the reproduction is written in
.sic/fix/<incident>/reproduction.yaml.

Usage: python3 tests/check_autofix.py   (needs uv, node and npm)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
PYTHON = [UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python", "--with", "gherkin-official", "python"]
LOGIC = "OrderForShopping"
ORDERING = "native/typescript/ordering.ts"
APP_TS = "native/typescript/app.ts"
APP_PY = "native/python/app.py"

# The shopping list's production, as a program of the project's: its service with its
# incidents hook, driven by lines (docs/driver.md) so the test can play the requests.
PRODUCTION_TS = """import { writeSync } from "node:fs";
import { createInterface } from "node:readline";
import { Service, Spec } from "./runtime.ts";
import type { Answer } from "./runtime.ts";
import { app } from "./app.ts";
import { openStore } from "./stores.ts";
import { report } from "./incidents.ts";

const spec = Spec.load();
const service = new Service(spec, app, openStore(spec, "memory"), { target: "shopping-list/typescript", report });
const out = Number(process.env.SIC_DRIVER_OUT ?? 1);
const send = (v: unknown) => writeSync(out, JSON.stringify(v) + "\\n");
const wire = (a: Answer) => (a.ok ? { ok: a.value } : { error: a.error, detail: a.detail, at: a.at });
send({ ready: "sic-driver@0.1", target: "production" });
for await (const line of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
  if (!line.trim()) continue;
  const r = JSON.parse(line);
  if ("seed" in r) send(wire(await service.seed(r.seed, r.values, r.state, r.now)));
  else send(wire(await service.call(r.call, r.input, { user: r.user, now: r.now })));
}
service.close();
process.exit(0);
"""

# The records the incident of the route keeps, by their name.
KEPT = {"User": ["anna@example.com"], "Household": ["Home"], "ShoppingList": ["Groceries"],
        "Item": ["bread", "milk", "pasta", "salt"]}

BACKWARDS = ("if (la.aisle !== lb.aisle) return la.aisle - lb.aisle;",
             "if (la.aisle !== lb.aisle) return lb.aisle - la.aisle;")
# even aisles by ascending shelf too: the incident's list has one item in its even aisle
SERPENTINE = ("return la.aisle % 2 === 1 ? la.shelf - lb.shelf : lb.shelf - la.shelf;",
              "return la.shelf - lb.shelf;")
CRASH = ("  return [...input.items].sort(compareForShopping);",
         '  if (input.items.length > 1) throw new Error("injected by check_autofix");\n'
         "  return [...input.items].sort(compareForShopping);")
ROUTE = ('    ShoppingRoute: (tx, i) => tx.logic("OrderForShopping", { items: toBuy(tx, i.list) }),',
         "    ShoppingRoute: (tx, i) => {\n"
         "      const items = toBuy(tx, i.list);\n"
         '      if (items.length > 1) throw new Error("injected by check_autofix");\n'
         '      return tx.logic("OrderForShopping", { items });\n'
         "    },")
CONFIRM = ('    tx.step("let", name="clash")\n',
           '    tx.step("let", name="clash")\n'
           '    if booking["attendees"]:\n'
           '        raise RuntimeError("injected by check_autofix")\n')
CONFIRMED = "a request becomes a booking once confirmed, and is logged"

# Run inside uv's environment, where the tools import: the project's production with
# INCIDENTS_DIR, the data, the request that fails; prints the answer and the incidents.
INCIDENT = r'''
import json, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(sys.argv[1], "tools"))
import validate_spec, sic_ir, sic_backend, sic_verify as V

project, which, incidents = Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
ir = sic_ir.lower(validate_spec.analyse(project))
backend = sic_backend.read(project)
env = sic_backend.environment(sic_backend.write_ir(ir, project / sic_backend.IR_FILE))
env["INCIDENTS_DIR"] = str(incidents)
if backend.build:
    why = sic_backend.build(project, backend.build, env)
    if why:
        print(json.dumps({"problem": f"build: {why}"})); sys.exit(0)
cmd = ["node", "native/typescript/production.ts"] if which == "shopping" else backend.drivers["memory"]
# a program of the project's, not sic's driver: no SIC_DRIVER, its hook keeps the incident
production = V.Target("production", cmd, project, env, ours=False)
if which == "shopping":
    def seed(entity, values):
        answer = production.send(V.Step("seed", {"seed": entity, "values": values}))
        assert "ok" in answer, (entity, answer)
        return answer["ok"]
    anna = seed("User", {"email": "anna@example.com"})
    bruno = seed("User", {"email": "bruno@example.com"})
    home = seed("Household", {"name": "Home", "members": [anna]})
    # another family: the call does not read it, the incident must not keep it
    hardware = seed("ShoppingList", {"name": "Hardware", "household": seed("Household", {"name": "Other home", "members": [bruno]})})
    seed("Item", {"list": hardware, "name": "nails", "location": {"aisle": 1, "shelf": 1}})
    groceries = seed("ShoppingList", {"name": "Groceries", "household": home})
    for name, location in (("bread", {"aisle": 1, "shelf": 5}), ("milk", {"aisle": 2, "shelf": 1}),
                           ("pasta", {"aisle": 1, "shelf": 2}), ("salt", None)):
        seed("Item", {"list": groceries, "name": name, **({"location": location} if location else {})})
    answer = production.send(V.Step("call", {"call": "ShoppingRoute", "input": {"list": groceries}, "user": anna,
                                             "now": "2026-05-01T10:00:00Z"}))
else:
    # an example of the spec, its records written by the production, in its ids
    ex = next(e for e in ir["examples"] if e["name"] == sys.argv[5])
    _, names = V.given(ir, ex)
    ids = V.Ids(ir)
    steps = V.example_steps(ir, ex)
    for g, step in zip(ex["given"], steps):
        got = production.send(ids.step(step))
        assert "ok" in got, (g["as"], got)
        me = names[g["as"]]
        ids.srv.setdefault(me.entity, {})[me.id] = got["ok"]
        ids.ref.setdefault(me.entity, {})[got["ok"]] = me.id
    answer = production.send(ids.step(steps[-1]))
production.stop()
found = sorted(incidents.glob("*.json")) if incidents.exists() else []
print(json.dumps({"answer": answer, "incidents": [str(f) for f in found]}))
'''


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def change(project: Path, rel: str, old: str, new: str) -> None:
    f = project / rel
    text = f.read_text(encoding="utf-8")
    assert old in text, f"check_autofix: {rel} changed: no {old!r}"
    f.write_text(text.replace(old, new, 1), encoding="utf-8")


# (name, example, the file broken, the bug, what the AI writes instead: the bug undone
# (None), or another one; what sic fix says first; what --check says)
SCENARIOS = [
    ("guarantee", "shopping-list", ORDERING, BACKWARDS, None,
     f"LOGIC {LOGIC} broke its guarantee aisles_ascending", "FIXED"),
    ("wrong answer", "shopping-list", ORDERING, BACKWARDS, BACKWARDS,
     f"LOGIC {LOGIC} broke its guarantee aisles_ascending", "NOT FIXED: the incident still fails"),
    ("other cases", "shopping-list", ORDERING, BACKWARDS, SERPENTINE,
     f"LOGIC {LOGIC} broke its guarantee aisles_ascending", "breaks its guarantees on other cases"),
    ("crash", "shopping-list", ORDERING, CRASH, None, f"LOGIC {LOGIC} failed", "FIXED"),
    ("backend", "shopping-list", APP_TS, ROUTE, None, "BACKEND", "FIXED"),
    ("backend", "meeting-rooms", APP_PY, CONFIRM, None, "BACKEND", "FIXED"),
]


def scenario(tmp: Path, name: str, example: str, rel: str, bug: tuple[str, str], rewrite: tuple[str, str] | None,
             first: str, then: str) -> tuple[list[str], list[str]]:
    """(problems of one scenario, empty when it went as it should; what sic fix said)."""
    project = tmp / f"{example}-{name.replace(' ', '-')}"
    shutil.copytree(ROOT / "examples" / example, project, ignore=shutil.ignore_patterns(".sic", "node_modules"))
    original = (project / rel).read_text(encoding="utf-8")
    change(project, rel, *bug)
    shopping = example == "shopping-list"
    if shopping:
        (project / "native" / "typescript" / "production.ts").write_text(PRODUCTION_TS, encoding="utf-8")
    spec = {f.name: f.read_text(encoding="utf-8") for f in (project / "spec").glob("*.md")}
    script = tmp / "incident.py"
    code, out = run(PYTHON + [str(script), str(ROOT), str(project), "shopping" if shopping else "rooms",
                              str(project / "incidents"), CONFIRMED])
    # the last line of JSON: uv may write what it installed after it, on a fresh machine
    try:
        got = json.loads(next(line for line in reversed(out.strip().splitlines()) if line.startswith("{")))
    except (ValueError, StopIteration):
        return [f"the production program did not run:\n{out[-3000:]}"], []
    if "problem" in got:
        return [got["problem"]], []
    if got["answer"].get("error") != "internal" or len(got["incidents"]) != 1:
        return [f"the request answered {got['answer']} with incidents {got['incidents']}"], []
    incident = Path(got["incidents"][0])
    problems = []
    if shopping:
        data = json.loads(incident.read_text(encoding="utf-8"))["data"]
        kept = {e: sorted(r.get("email") or r.get("name") for r in rows) for e, rows in data.items() if rows}
        if kept != KEPT:
            problems.append(f"the incident keeps {kept}, not {KEPT}")
    sic = PYTHON + [str(ROOT / "tools" / "sic.py"), "fix", str(project), str(incident)]
    code, out = run(sic + ["--shrink-seconds", "60"])
    if code != 1 or first not in out:
        problems.append(f"sic fix did not say {first} (exit {code})")
    # the AI writes the code again, then checks it
    (project / rel).write_text(original, encoding="utf-8")
    if rewrite is not None:
        change(project, rel, *rewrite)
    code, more = run(sic + ["--check", "--cases", "12"])
    out += more
    if then == "FIXED":
        if code != 0 or "FIXED" not in more or "NOT FIXED" in more:
            problems.append(f"sic fix --check did not say FIXED (exit {code})")
    elif code != 1 or then not in more:
        problems.append(f"sic fix --check did not say {then!r} (exit {code})")
    if {f.name: f.read_text(encoding="utf-8") for f in (project / "spec").glob("*.md")} != spec:
        problems.append("the spec changed")
    if not (project / ".sic" / "fix" / incident.stem / "reproduction.yaml").exists():
        problems.append("no reproduction.yaml")
    if problems:
        problems.append("sic fix said:\n" + "\n".join("      " + line for line in out.strip().splitlines()[-40:]))
    said = [line.strip() for line in out.strip().splitlines()
            if line.split(" ", 1)[0] in ("reproduced:", "LOGIC", "BACKEND", "SPEC", "FIXED:", "NOT")]
    return problems, said


def main() -> int:
    tmp = Path(tempfile.mkdtemp())
    (tmp / "incident.py").write_text(INCIDENT, encoding="utf-8")
    with ThreadPoolExecutor(int(os.environ.get("SIC_FIX_WORKERS", 3))) as pool:
        results = list(pool.map(lambda s: scenario(tmp, *s), SCENARIOS))
    bad = 0
    for s, (problems, said) in zip(SCENARIOS, results):
        bad += bool(problems)
        print(f"{'FAIL' if problems else 'OK  '} {s[1]}: {s[0]}" + "".join("\n  " + p for p in problems))
        if not problems:
            print("".join(f"       {line}\n" for line in said), end="")
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
