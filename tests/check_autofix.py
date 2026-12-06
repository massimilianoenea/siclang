"""The exit criterion of phase 4: an error in production becomes a reproducible case, and
a bug of the generated code is fixed by itself, without touching the spec.

On a copy of examples/shopping-list, for each target, a program of the project's plays
production: the service with the project's incidents hook (native/typescript/incidents.ts
of the example, and the meeting rooms' src/incidents.rs, both writing to INCIDENTS_DIR),
driven line by line as sic drives it. A family with a list of four items asks for the
route (ShoppingRoute, which calls the free logic OrderForShopping) and gets internal,
which the service hands to the hook as an incident. The incident keeps only the records
the call read and those they point to: the family, its list and its items, not another
family with its own list. Then
`sic fix` on the incident, and the test plays the AI that writes the fragment again
before `sic fix --check`:

  1. guarantee: the lockfile's fragment walks the aisles backwards, breaking the
     guarantee aisles_ascending (locked as if its gate had missed it). sic fix
     reproduces it and says LOGIC with the guarantee; the fragment written again
     correctly, --check says FIXED, and the lockfile is as it was before the bug;
  2. wrong answer: the same, but the fragment is written again with the same bug: the
     gate rejects it (the incident is one of its cases) and it stays a draft;
  3. crash: the fragment throws (TypeScript) or panics (Rust): the error names the logic,
     and sic fix says LOGIC; written again, it is fixed as in 1;
  4. pack: the target pack itself is wrong (a fault injected by its generator, in a copy
     of the tools): sic fix says PACK, writes the reproduction for its maintainers and
     changes nothing.

In every case the spec is not changed, and the reproduction is written in
.sic/fix/<incident>/reproduction.yaml. With SIC_DATABASE_URL, case 1 runs again with the
service on Postgres, where the reads go through the database: the incident keeps the
same records, and sic fix replays it on memory as before.

Usage: python3 tests/check_autofix.py   (needs uv, node, npm and a Rust toolchain)
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# one cargo target dir per checkout: every build names its binary "driver"
ROOT_KEY = hashlib.sha256(str(ROOT).encode()).hexdigest()[:8]
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
PYTHON = [UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python", "python"]
RUST = next(iter(sorted((Path.home() / ".rustup" / "toolchains").glob("stable-*/bin"))), Path.home() / ".cargo" / "bin")
ENV = {**os.environ, "PATH": f"{RUST}:{os.environ['PATH']}",
       "CARGO_TARGET_DIR": os.environ.get("CARGO_TARGET_DIR") or str(Path(tempfile.gettempdir()) / f"sic-cargo-target-{ROOT_KEY}")}
EXAMPLE = ROOT / "examples" / "shopping-list"
LOGIC = "OrderForShopping"
EXT = {"typescript": "ts", "rust": "rs"}

def stamp(text: str) -> str:
    """The fragment locked as it is, as if its gate had passed: its header's body hash
    (tools/sic_lock.py, body_hash) made to match."""
    import hashlib
    import re

    body = "\n".join(line for line in text.splitlines() if "sic-lock" not in line and "@generated" not in line)
    digest = hashlib.sha256((body.strip() + "\n").encode()).hexdigest()[:16]
    return re.sub(r"body=\w+", f"body={digest}", text, count=1)


# The project's production, as a program of its own: the service with its incidents hook,
# driven by lines on stdin (targets/driver/contract.py) so the test can play the requests.
PRODUCTION_TS = """import { drive } from "./drive.ts";
import { createService } from "./calls.ts";
import * as A from "./app.ts";
import * as D from "./drizzle.ts";
import * as S from "./schema.ts";
import * as M from "./model.ts";
import { report } from "./incidents.ts";

const url = process.env.SIC_DATABASE_URL;
const store = url ? await D.DrizzleStore.scratch(url, S, S.tables, M.references) : undefined;
await drive(createService(new A.App(store), { report }), "production");
"""
PRODUCTION_RS = """use shopping_list::*;

fn start() -> Result<service::Service, String> {
    let options = service::Options { report: Some(Box::new(incidents::report)), ..Default::default() };
    #[cfg(feature = "postgres")]
    if let Ok(url) = std::env::var("SIC_DATABASE_URL") {
        return calls::start(options, Scratch::new(&url).map_err(|e| e.to_string())?, Integrations::unbound());
    }
    calls::start(options, Memory::default(), Integrations::unbound())
}

fn main() {
    service::drive(start().expect("the service"), "production", None);
}
"""
PRODUCTION_BIN = """[[bin]]
name = "production"
path = "src/bin/production.rs"
"""


def unlocked(text: str) -> str:
    """What the AI writes: the fragment without its header."""
    return "\n".join(line for line in text.splitlines() if "sic-lock" not in line and "@generated" not in line).strip() + "\n"


# The records the incident keeps, by their name: what the route read and what they point to.
KEPT = {"User": ["anna@example.com"], "Household": ["Home"], "ShoppingList": ["Groceries"],
        "Item": ["bread", "milk", "pasta", "salt"]}

# The bugs of the fragment: (the text, what it becomes).
BACKWARDS = {
    "typescript": ("if (la.aisle !== lb.aisle) return la.aisle - lb.aisle;",
                   "if (la.aisle !== lb.aisle) return lb.aisle - la.aisle;"),
    "rust": ("(Some(la), Some(lb)) => la\n            .aisle\n            .cmp(&lb.aisle)",
             "(Some(la), Some(lb)) => lb\n            .aisle\n            .cmp(&la.aisle)"),
}
CRASH = {
    "typescript": ("  items.sort(compareForShopping);",
                   '  if (items.length > 1) throw new Error("injected by check_autofix");\n  items.sort(compareForShopping);'),
    "rust": ("    entries.sort_by(", '    if entries.len() > 1 {\n        panic!("injected by check_autofix");\n    }\n    entries.sort_by('),
}
# The bug of the pack: its generator puts a fault before the step that calls the logic.
PACK_FAULT = '''

_sic_generate = generate


def generate(ir, fragments, native=frozenset()):  # injected by check_autofix: a bug of the pack
    files = _sic_generate(ir, fragments, native=native)
    app, call, fault = (("app.ts", "OrderForShopping(ctx, to_buy)", 'if (to_buy.length > 1) throw new Error("injected by check_autofix");')
                        if "app.ts" in files else
                        ("src/app.rs", "order_for_shopping(app, ctx, to_buy", 'if to_buy.len() > 1 { panic!("injected by check_autofix"); }'))
    lines = files[app].split("\\n")
    i = next(i for i, l in enumerate(lines) if call in l)
    lines.insert(i, lines[i][:len(lines[i]) - len(lines[i].lstrip())] + fault)
    files[app] = "\\n".join(lines)
    return files
'''

# Run inside uv's environment, where the tools import: the project's production program
# with INCIDENTS_DIR, the data, the call that fails; prints the incident's path.
INCIDENT = r'''
import json, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(sys.argv[1], "tools"))
import validate_spec, sic_ir, sic_verify as V
from sic_lock import toolchain_env

project, target, incidents, store = Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]), sys.argv[5]
ir = sic_ir.lower(validate_spec.analyse(project))
env = toolchain_env()
for k in ("CARGO_TARGET_DIR", "SIC_NODE_MODULES"):
    if os.environ.get(k):
        env[k] = os.environ[k]
env["INCIDENTS_DIR"] = str(incidents)
b = V.Build(project, ir, target, env)
b.dir = project / ".sic" / "production" / target
why = b.compile()
if why:
    print(json.dumps({"problem": f"build: {why}"})); sys.exit(0)
if target == "rust":
    r = b.sh(["cargo", "build", "--quiet", *b.mod.features(b), "--bin", "production"])
    if r.returncode:
        print(json.dumps({"problem": f"cargo build: {r.stderr[-2000:]}"})); sys.exit(0)
    cmd, cwd = [str(b.mod.target_dir(b) / "debug" / "production")], None
else:
    cmd, cwd = ["node", "production.ts"], b.dir
production = V.Target("production", cmd, cwd, env, os.environ.get("SIC_DATABASE_URL") if store == "postgres" else None,
                      ours=False)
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
production.stop()
found = sorted(incidents.glob("*.json")) if incidents.exists() else []
print(json.dumps({"answer": answer, "incidents": [str(f) for f in found]}))
'''


def run(cmd, env=ENV, cwd=None):
    r = subprocess.run(cmd, env=env, cwd=cwd, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def scenario(root: Path, target: str, name: str, bug: tuple[str, str] | None, rewrite: str | None,
             tmp: Path, node_modules: Path | None, store: str = "memory") -> tuple[list[str], list[str]]:
    """(problems of one scenario, empty when it went as it should; what sic fix said)."""
    project = tmp / name / store / target / "shopping-list"
    shutil.copytree(EXAMPLE, project, ignore=shutil.ignore_patterns(".sic"))
    lock = project / "sic.lock" / target / f"{LOGIC}.{EXT[target]}"
    original = lock.read_text(encoding="utf-8")
    if bug:
        assert bug[0] in original, f"check_autofix: the fragment of {target} changed: no {bug[0]!r}"
        lock.write_text(stamp(original.replace(bug[0], bug[1], 1)), encoding="utf-8")
    broken = lock.read_text(encoding="utf-8")
    # the project's production program; its incidents hook in Rust: the meeting rooms' one
    (project / "native" / "typescript" / "production.ts").write_text(PRODUCTION_TS, encoding="utf-8")
    (project / "native" / "rust" / "src" / "bin").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "examples" / "meeting-rooms" / "native" / "rust" / "src" / "incidents.rs",
                project / "native" / "rust" / "src" / "incidents.rs")
    (project / "native" / "rust" / "src" / "bin" / "production.rs").write_text(PRODUCTION_RS, encoding="utf-8")
    (project / "native" / "rust" / "Cargo.toml").write_text(PRODUCTION_BIN, encoding="utf-8")
    spec = {f.name: f.read_text(encoding="utf-8") for f in (project / "spec").glob("*.md")}
    env = {**ENV}
    if node_modules:
        env["SIC_NODE_MODULES"] = str(node_modules)
    script = tmp / "incident.py"
    script.write_text(INCIDENT, encoding="utf-8")
    code, out = run(PYTHON + [str(script), str(root), str(project), target, str(project / "incidents"), store], env)
    # the last line of JSON: uv may write what it installed after it, on a fresh machine
    try:
        got = json.loads(next(line for line in reversed(out.strip().splitlines()) if line.startswith("{")))
    except (ValueError, StopIteration):
        return [f"the production program did not run:\n{out[-3000:]}"], []
    if "problem" in got:
        return [got["problem"]], []
    if got["answer"].get("error") != "internal" or len(got["incidents"]) != 1:
        return [f"the route answered {got['answer']} with incidents {got['incidents']}"], []
    incident = Path(got["incidents"][0])
    data = json.loads(incident.read_text(encoding="utf-8"))["data"]
    kept = {e: sorted(r.get("email") or r.get("name") for r in rows) for e, rows in data.items() if rows}
    problems = [] if kept == KEPT else [f"the incident keeps {kept}, not {KEPT}"]
    code, out = run(PYTHON + [str(root / "tools" / "sic.py"), "fix", str(project), str(incident),
                              "--cases", "12", "--shrink-seconds", "60"], env)
    if rewrite is not None:  # the AI writes the fragment again, then checks it
        if code != 1 or f"LOGIC {LOGIC}" not in out:
            problems.append(f"sic fix did not say LOGIC (exit {code})")
        lock.write_text(rewrite, encoding="utf-8")
        code, more = run(PYTHON + [str(root / "tools" / "sic.py"), "fix", str(project), str(incident), "--check",
                                   "--cases", "12"], env)
        out += more
    now = lock.read_text(encoding="utf-8")
    if {f.name: f.read_text(encoding="utf-8") for f in (project / "spec").glob("*.md")} != spec:
        problems.append("the spec changed")
    if not (project / ".sic" / "fix" / incident.stem / "reproduction.yaml").exists():
        problems.append("no reproduction.yaml")
    if name in ("guarantee", "crash"):
        expect = "broke its guarantee aisles_ascending" if name == "guarantee" else "failed"
        if code != 0 or "FIXED" not in out or f"LOGIC {LOGIC} {expect}" not in out:
            problems.append(f"sic fix did not fix it (exit {code})")
        if now != original:
            problems.append("the lockfile is not the correct fragment")
    elif name == "wrong answer":
        if code != 1 or "NOT FIXED" not in out:
            problems.append(f"sic fix --check did not refuse the wrong fragment (exit {code})")
        if now != rewrite:
            problems.append("the wrong fragment was locked")
    else:
        if code != 1 or "PACK" not in out:
            problems.append(f"sic fix did not say PACK (exit {code})")
        if now != original:
            problems.append("the lockfile changed")
    if problems:
        problems.append("sic fix said:\n" + "\n".join("      " + line for line in out.strip().splitlines()[-40:]))
    said = [line.strip() for line in out.strip().splitlines()
            if line.split(" ", 1)[0] in ("reproduced:", "LOGIC", "PACK", "FIXED", "NOT")]
    return problems, said


def main() -> int:
    tmp = Path(tempfile.mkdtemp())
    # a copy of the tools whose packs have a bug, for the pack scenario
    packs = tmp / "packs"
    for part in ("tools", "targets", "docs"):
        shutil.copytree(ROOT / part, packs / part, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
    for target in EXT:
        g = packs / "targets" / target / "generate.py"
        g.write_text(g.read_text(encoding="utf-8") + PACK_FAULT, encoding="utf-8")
    node_modules = EXAMPLE / ".sic" / "build" / "typescript" / "node_modules"
    node_modules = Path(os.environ["SIC_NODE_MODULES"]) if os.environ.get("SIC_NODE_MODULES") else (
        node_modules if node_modules.exists() else None)
    bad = 0
    for target in EXT:
        original = (EXAMPLE / "sic.lock" / target / f"{LOGIC}.{EXT[target]}").read_text(encoding="utf-8")
        right = unlocked(original)
        wrong = unlocked(original.replace(*BACKWARDS[target]))
        for name, root, bug, rewrite, store in (
            ("guarantee", ROOT, BACKWARDS[target], right, "memory"),
            ("wrong answer", ROOT, BACKWARDS[target], wrong, "memory"),
            ("crash", ROOT, CRASH[target], right, "memory"),
            ("pack", packs, None, None, "memory"),
            *([("guarantee", ROOT, BACKWARDS[target], right, "postgres")] if os.environ.get("SIC_DATABASE_URL") else []),
        ):
            problems, said = scenario(root, target, name, bug, rewrite, tmp, node_modules, store)
            bad += bool(problems)
            label = name if store == "memory" else f"{name} (production on {store})"
            print(f"{'FAIL' if problems else 'OK  '} {target}: {label}" + ("".join("\n  " + p for p in problems)))
            if not problems:
                print("".join(f"       {line}\n" for line in said), end="")
    shutil.rmtree(tmp)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
