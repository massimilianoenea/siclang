"""Calls at the same time: the service of each target runs them together, each
in its own serializable transaction, and the answers and the data are as if they had run
one after the other.

In examples/shopping-list, a program of the project's (native/) seeds a household with a
list, then makes CALLS calls of AddItem of the same product at the same time, through
the service: TypeScript as promises, Rust from as many threads. AddItem reads the item
to buy and adds to its quantity, or creates it: two calls that overlap read the same
quantity. Each call answers ok or retry (the database gave it up for another); the
program runs a call that answers retry again, as a project's transport might. At the end
there must be one item to buy, with quantity CALLS: no update lost, no item twice.

Then, on memory, the project's dispatch: the reactions of a call wait in the
program's queue instead of running before the answer, one job per transaction. In Rust
the caller's context reaches the project's integration in the reaction run later, and
stop_within gives control back once the calls are done.

On memory, and on Postgres when SIC_DATABASE_URL is set.

Usage: python3 tests/check_concurrency.py   (needs uv, node, npm and a Rust toolchain)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
SIC = [UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python",
       "python", str(ROOT / "tools" / "sic.py")]
CALLS = 24
# a call that answers retry runs again, up to this many times
TRIES = 100

CONCURRENT_TS = """import { App } from "./app.ts";
import { createService } from "./calls.ts";
import * as D from "./drizzle.ts";
import * as S from "./schema.ts";
import * as M from "./model.ts";

const url = process.env.SIC_DATABASE_URL;
const calls = Number(process.env.CALLS);
const tries = Number(process.env.TRIES);
const store = url ? await D.DrizzleStore.scratch(url, S, S.tables, M.references) : undefined;
const service = createService(new App(store), {});
const seed = async (entity: string, values: Record<string, unknown>) => {
  const a = await service.seed(entity, values);
  if (!a.ok) throw new Error(`${a.error}: ${a.detail}`);
  return a.value as number;
};
const user = await seed("User", { email: "anna@example.com" });
const household = await seed("Household", { name: "Home", members: [user] });
const list = await seed("ShoppingList", { name: "Groceries", household });
const answers: Record<string, number> = {};
let retries = 0;
const add = async () => {
  for (let i = 0; i < tries; i++) {
    const a = await service.call("AddItem", { list, name: "milk" }, { user });
    if (a.ok || a.error !== "retry") {
      const key = a.ok ? "ok" : `${a.error}: ${a.detail}`;
      answers[key] = (answers[key] ?? 0) + 1;
      return;
    }
    retries++;
  }
  answers["retry"] = (answers["retry"] ?? 0) + 1;
};
await Promise.all(Array.from({ length: calls }, add));
const data = await service.dump();
await service.close();

// the project's dispatch: the reactions wait in a queue of its own
const jobs: (() => Promise<void>)[] = [];
const queued = createService(new App(), { dispatch: (run) => jobs.push(run) });
const seeded = async (entity: string, values: Record<string, unknown>) => {
  const a = await queued.seed(entity, values);
  if (!a.ok) throw new Error(`${a.error}: ${a.detail}`);
  return a.value as number;
};
const u = await seeded("User", { email: "anna@example.com" });
const h = await seeded("Household", { name: "Home", members: [u] });
const l = await seeded("ShoppingList", { name: "Groceries", household: h });
const dispatched: number[] = [];
for (let i = 0; i < 2; i++) {
  const a = await queued.call("AddItem", { list: l, name: "bread" }, { user: u });
  if (!a.ok) throw new Error(`${a.error}: ${a.detail}`);
  dispatched.push(jobs.length);
}
for (const job of jobs.splice(0)) await job();
await queued.close();
console.log(JSON.stringify({ answers, retries, items: data["Item"], dispatched }));
"""

CONCURRENT_RS = """use shopping_list::*;
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::sync::Mutex;

fn start() -> Result<service::Service, String> {
    #[cfg(feature = "postgres")]
    if let Ok(url) = std::env::var("SIC_DATABASE_URL") {
        return calls::start(service::Options::default(), Scratch::new(&url).map_err(|e| e.to_string())?, Integrations::unbound());
    }
    calls::start(service::Options::default(), Memory::default(), Integrations::unbound())
}

struct Seen(std::sync::Arc<Mutex<Vec<Vec<(String, String)>>>>);

impl ProductLocator for Seen {
    fn locate(&self, _name: CiText) -> Result<Option<ShelfLocation>, String> {
        self.0.lock().unwrap().push(observe::context());
        Ok(None)
    }
}

fn main() {
    let calls: usize = std::env::var("CALLS").ok().and_then(|n| n.parse().ok()).unwrap_or(1);
    let tries: usize = std::env::var("TRIES").ok().and_then(|n| n.parse().ok()).unwrap_or(1);
    let service = start().expect("the service");
    let seed = |entity: &str, values: Value| service.seed(entity, values, Value::Null, None).expect("seeded").as_i64().expect("an id");
    let user = seed("User", json!({ "email": "anna@example.com" }));
    let household = seed("Household", json!({ "name": "Home", "members": [user] }));
    let list = seed("ShoppingList", json!({ "name": "Groceries", "household": household }));
    let answers: Mutex<BTreeMap<String, usize>> = Mutex::new(BTreeMap::new());
    let retries = Mutex::new(0usize);
    std::thread::scope(|s| {
        for _ in 0..calls {
            s.spawn(|| {
                let who = service::Who { user: Some(service::Identity::Id(user)), ..Default::default() };
                let mut key = "retry".to_string();
                for _ in 0..tries {
                    match service.call("AddItem", json!({ "list": list, "name": "milk" }), who.clone()) {
                        Err(f) if f.error == "retry" => *retries.lock().unwrap() += 1,
                        Ok(_) => { key = "ok".into(); break; }
                        Err(f) => { key = format!("{}: {}", f.error, f.detail); break; }
                    }
                }
                *answers.lock().unwrap().entry(key).or_default() += 1;
            });
        }
    });
    let data = service.dump().expect("the dump");
    service.stop();

    // the project's dispatch: the reactions wait in a queue of its own
    type Job = Box<dyn FnOnce() + Send>;
    let jobs: std::sync::Arc<Mutex<Vec<Job>>> = Default::default();
    let queue = jobs.clone();
    let options = service::Options { dispatch: Some(Box::new(move |job| queue.lock().unwrap().push(job))), ..Default::default() };
    // the project's integration notes the caller's context it runs in
    let seen: std::sync::Arc<Mutex<Vec<Vec<(String, String)>>>> = Default::default();
    let locator = Seen(seen.clone());
    let queued = calls::start(options, Memory::default(), Integrations { product_locator: Box::new(locator) }).expect("the service");
    let seed = |entity: &str, values: Value| queued.seed(entity, values, Value::Null, None).expect("seeded").as_i64().expect("an id");
    let u = seed("User", json!({ "email": "anna@example.com" }));
    let h = seed("Household", json!({ "name": "Home", "members": [u] }));
    let l = seed("ShoppingList", json!({ "name": "Groceries", "household": h }));
    let mut dispatched = Vec::new();
    for _ in 0..2 {
        let who = service::Who { user: Some(service::Identity::Id(u)), context: vec![("traceparent".into(), "t1".into())],
                                 ..Default::default() };
        queued.call("AddItem", json!({ "list": l, "name": "bread" }), who).expect("AddItem");
        dispatched.push(jobs.lock().unwrap().len());
    }
    let waiting: Vec<Job> = std::mem::take(&mut *jobs.lock().unwrap());
    for job in waiting {
        job();
    }
    let stopped = queued.stop_within(Some(std::time::Duration::from_secs(5)));
    let contexts: Vec<Vec<(String, String)>> = seen.lock().unwrap().clone();
    let out = json!({ "answers": answers.into_inner().unwrap(), "retries": retries.into_inner().unwrap(), "items": data["Item"],
                      "dispatched": dispatched, "contexts": contexts, "stopped": stopped });
    println!("{out}");
}
"""
CONCURRENT_BIN = """
[[bin]]
name = "concurrent"
path = "src/bin/concurrent.rs"
"""

# Run inside uv's environment, where the tools import.
CHECK = r'''
import json, os, subprocess, sys
from pathlib import Path
sys.path.insert(0, os.path.join(sys.argv[1], "tools"))
import validate_spec, sic_ir, sic_verify as V
from sic_lock import toolchain_env

project, target = Path(sys.argv[2]), sys.argv[3]
ir = sic_ir.lower(validate_spec.analyse(project))
env = toolchain_env()
for k in ("CARGO_TARGET_DIR", "SIC_NODE_MODULES", "SIC_DATABASE_URL", "CALLS", "TRIES"):
    if os.environ.get(k):
        env[k] = os.environ[k]
b = V.Build(project, ir, target, env)
why = b.compile()
if why:
    print(json.dumps({"problem": f"build: {why}"})); sys.exit(0)
if target == "rust":
    r = b.sh(["cargo", "build", "--quiet", *b.mod.features(b), "--bin", "concurrent"])
    if r.returncode:
        print(json.dumps({"problem": f"cargo build: {r.stderr[-2000:]}"})); sys.exit(0)
    cmd = [str(b.mod.target_dir(b) / "debug" / "concurrent")]
else:
    cmd = ["node", "concurrent.ts"]
outs = []
for store in ("memory", "postgres"):
    run_env = dict(env)
    if store == "memory":
        run_env.pop("SIC_DATABASE_URL", None)
    elif not env.get("SIC_DATABASE_URL"):
        continue
    r = subprocess.run(cmd, cwd=b.dir, env=run_env, capture_output=True, text=True, timeout=600)
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        out = {"problem": (r.stdout + r.stderr)[-2000:]}
    outs.append({"store": store, **out})
print(json.dumps(outs))
'''


def main() -> int:
    tmp = Path(tempfile.mkdtemp())
    project = tmp / "shopping-list"
    shutil.copytree(ROOT / "examples" / "shopping-list", project, ignore=shutil.ignore_patterns(".sic"))
    script = tmp / "check.py"
    script.write_text(CHECK, encoding="utf-8")
    ts = project / "native" / "typescript"
    ts.mkdir(parents=True, exist_ok=True)
    (ts / "concurrent.ts").write_text(CONCURRENT_TS, encoding="utf-8")
    rs = project / "native" / "rust"
    (rs / "src" / "bin").mkdir(parents=True, exist_ok=True)
    (rs / "src" / "bin" / "concurrent.rs").write_text(CONCURRENT_RS, encoding="utf-8")
    cargo = rs / "Cargo.toml"
    cargo.write_text((cargo.read_text(encoding="utf-8") if cargo.exists() else "") + CONCURRENT_BIN, encoding="utf-8")
    if not os.environ.get("SIC_DATABASE_URL"):
        print("SKIP postgres: no SIC_DATABASE_URL, the calls run on memory only")
    bad = 0
    env = {**os.environ, "CALLS": str(CALLS), "TRIES": str(TRIES)}
    for target in ("typescript", "rust"):
        r = subprocess.run(SIC[:-2] + [str(script), str(ROOT), str(project), target],
                           capture_output=True, text=True, env=env)
        try:
            outs = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            print(f"FAIL {target}: the check did not run\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
            bad += 1
            continue
        if isinstance(outs, dict):
            print(f"FAIL {target}: {outs['problem']}")
            bad += 1
            continue
        for out in outs:
            label = f"{target}/{out['store']}"
            if "problem" in out:
                print(f"FAIL {label}: {out['problem']}")
                bad += 1
                continue
            problems = []
            if out["answers"] != {"ok": CALLS}:
                problems.append(f"the calls answered {out['answers']}, not ok {CALLS} times")
            to_buy = [i for i in out["items"] or [] if i.get("name") == "milk" and i.get("state") == "to_buy"]
            if len(to_buy) != 1 or to_buy[0].get("quantity") != CALLS:
                problems.append(f"the items to buy are {to_buy}, not one milk with quantity {CALLS}")
            if out["store"] == "memory" and out.get("dispatched") != [1, 1]:
                problems.append(f"with the project's dispatch, the reactions waiting after each call were "
                                f"{out.get('dispatched')}, not [1, 1] (one ItemAdded, then an update)")
            if target == "rust" and out["store"] == "memory":
                if out.get("contexts") != [[["traceparent", "t1"]]]:
                    problems.append(f"the integration in the reaction run later saw the contexts {out.get('contexts')}, "
                                    "not the caller's [[traceparent, t1]]")
                if out.get("stopped") is not True:
                    problems.append("stop_within did not answer true once the calls were done")
            bad += bool(problems)
            print(f"{'FAIL' if problems else 'OK  '} {label}: {CALLS} calls of AddItem at the same time, "
                  f"as if one after the other ({out['retries']} answered retry and ran again)"
                  + (":\n  " + "\n  ".join(problems) if problems else ""))
    shutil.rmtree(tmp)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
