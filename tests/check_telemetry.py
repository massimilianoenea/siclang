"""The exit criterion of phase 3: an error in production traces back to the spec.

An error of the spec's rules carries its rule, and sic verify checks it in the answers.
This checks the other errors, the unexpected ones: in each target of
examples/meeting-rooms a fault is injected into the generated code, inside the first step
of RequestBooking, and the call that reaches it must show the spec

  1. to the project's observer (the hook `observe` of docs/observability.md): here a
     program of the project's (native/) gives the service an observer that writes each
     unit to a file, as a tracing library would make a span of it. The unit is named as
     in the spec, with its spec line, and it ends with internal and the step's line;
  2. through `sic explain`, from what the program prints: the stack trace of the
     exception, which the project's report logs from the incident (TypeScript), or the
     place of the panic (Rust), read with the build's sic.map.json.

Usage: python3 tests/check_telemetry.py   (needs uv, node, npm and a Rust toolchain)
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
OPERATION = "RequestBooking"

# The project's program: the service with an observer that writes each unit to SPANS,
# then the call. What the AI would write with the tracing library the project picked.
OBSERVED_TS = """import { appendFileSync } from "node:fs";
import { App } from "./app.ts";
import { createService } from "./calls.ts";
import { failure } from "./observe.ts";
import type { Observe } from "./observe.ts";

const file = process.env.SPANS ?? "spans.jsonl";
const observe: Observe = async (unit, run) => {
  const write = (end: Record<string, unknown>) =>
    appendFileSync(file, JSON.stringify({ name: unit.name, kind: unit.kind, at: unit.at, user: unit.user, ...end }) + "\\n");
  try {
    const value = await run();
    write({});
    return value;
  } catch (e) {
    const f = failure(e);
    write({ error: f.code, error_at: f.at });
    throw e;
  }
};
// the project's log: the generated code writes none, the incident has the stack trace
const report = (incident: { error: string }) => {
  console.error(incident.error);
  appendFileSync(file + ".incidents", JSON.stringify(incident) + "\\n");
};
const service = createService(new App(), { observe, report });
const seed = async (entity: string, values: Record<string, unknown>) => {
  const a = await service.seed(entity, values);
  if (!a.ok) throw new Error(a.detail);
  return a.value as number;
};
const user = await seed("User", { email: "anna@example.com" });
const room = await seed("Room", { name: "Sala", floor: "ground", capacity: 4, price_per_hour: 1 });
const answer = await service.call("RequestBooking", {
  room, title: "Riunione", starts_at: "2026-06-01T10:00:00Z", ends_at: "2026-06-01T11:00:00Z", attendees: [],
}, { user, now: Date.parse("2026-05-01T10:00:00Z") });
console.log(JSON.stringify(answer.ok ? { ok: answer.value } : { error: answer.error }));
await service.close();
"""
OBSERVED_RS = """use meeting_rooms::*;
use serde_json::json;
use std::io::Write;

fn main() {
    let file = std::env::var("SPANS").unwrap_or_else(|_| "spans.jsonl".into());
    let observe: observe::Observe = Box::new(move |o: &observe::Observed| {
        let (name, kind, at, user, file) = (o.unit.name, o.unit.kind, o.unit.at, o.user, file.clone());
        Box::new(move |e: Option<&runtime::SpecError>| {
            let mut line = json!({ "name": name, "kind": kind, "at": at, "user": user });
            if let Some(e) = e {
                line["error"] = json!(e.code);
                line["error_at"] = json!(e.at);
            }
            let mut f = std::fs::OpenOptions::new().create(true).append(true).open(&file).expect("the spans file");
            let _ = writeln!(f, "{line}");
        })
    });
    let incidents = format!("{}.incidents", std::env::var("SPANS").unwrap_or_else(|_| "spans.jsonl".into()));
    let report: service::Report = Box::new(move |incident: serde_json::Value| {
        let mut f = std::fs::OpenOptions::new().create(true).append(true).open(&incidents).expect("the incidents file");
        let _ = writeln!(f, "{incident}");
    });
    let options = service::Options { observe: Some(observe), report: Some(report), ..Default::default() };
    let service = calls::start(options, Memory::default(), Integrations::unbound()).expect("the service");
    let seed = |entity: &str, values: serde_json::Value| {
        service.seed(entity, values, serde_json::Value::Null, None).expect("seeded").as_i64().expect("an id")
    };
    let user = seed("User", json!({ "email": "anna@example.com" }));
    let room = seed("Room", json!({ "name": "Sala", "floor": "ground", "capacity": 4, "price_per_hour": 1 }));
    let now = service::parse_time("2026-05-01T10:00:00Z", "now").ok();
    let who = service::Who { user: Some(service::Identity::Id(user)), now, context: Vec::new() };
    let input = json!({ "room": room, "title": "Riunione", "starts_at": "2026-06-01T10:00:00Z",
                        "ends_at": "2026-06-01T11:00:00Z", "attendees": [] });
    let answer = match service.call("RequestBooking", input, who) {
        Ok(v) => json!({ "ok": v }),
        Err(f) => json!({ "error": f.error }),
    };
    println!("{answer}");
    service.stop();
}
"""
OBSERVED_BIN = """
[[bin]]
name = "observed"
path = "src/bin/observed.rs"
"""

# Run inside uv's environment, where the tools import.
CHECK = r'''
import json, os, re, subprocess, sys
from pathlib import Path
sys.path.insert(0, os.path.join(sys.argv[1], "tools"))
import validate_spec, sic_ir, sic_map, sic_verify as V
from sic_lock import toolchain_env

project, target, operation = Path(sys.argv[2]), sys.argv[3], sys.argv[4]
ir = sic_ir.lower(validate_spec.analyse(project))
env = toolchain_env()
for k in ("CARGO_TARGET_DIR", "SIC_NODE_MODULES"):
    if os.environ.get(k):
        env[k] = os.environ[k]
b = V.Build(project, ir, target, env)
why = b.compile()
if why:
    print(json.dumps({"problem": f"build: {why}"})); sys.exit(0)

# the fault, right after the first step's marker of the operation
app = b.dir / ("app.ts" if target == "typescript" else "src/app.rs")
lines = app.read_text(encoding="utf-8").splitlines()
start = next(i for i, l in enumerate(lines)
             if l.startswith(f"export async function {operation}Then") or l.startswith(f"fn {V.snake(operation)}_steps("))
mark = re.compile(r'^(\s*)(?:ctx\.step = |crate::observe::step\()"(spec/[^"]+)"')
i, m = next((i, mark.match(l)) for i, l in enumerate(lines) if i > start and mark.match(l))
fault = 'throw new Error("injected by check_telemetry");' if target == "typescript" else 'panic!("injected by check_telemetry");'
lines.insert(i + 1, m.group(1) + fault)
app.write_text("\n".join(lines) + "\n", encoding="utf-8")
if target == "rust":
    r = b.sh(["cargo", "build", "--quiet", "--bin", "observed"])
    if r.returncode:
        print(json.dumps({"problem": f"cargo build: {r.stderr[-2000:]}"})); sys.exit(0)
    cmd, cwd = [str(b.mod.target_dir(b) / "debug" / "observed")], None
else:
    cmd, cwd = ["node", "observed.ts"], b.dir
step = m.group(2)

spans_file = Path(os.environ["SPANS"])
r = subprocess.run(cmd, cwd=cwd, env={**env, "SPANS": str(spans_file)}, capture_output=True, text=True, timeout=300)
try:
    answer = json.loads(r.stdout.strip().splitlines()[-1])
except (ValueError, IndexError):
    answer = {"problem": r.stdout[-500:]}
spans = [json.loads(l) for l in spans_file.read_text(encoding="utf-8").splitlines()] if spans_file.exists() else []
incidents_file = Path(str(spans_file) + ".incidents")
incidents = [json.loads(l) for l in incidents_file.read_text(encoding="utf-8").splitlines()] if incidents_file.exists() else []
smap = json.loads((b.dir / sic_map.MAP).read_text(encoding="utf-8"))
explained = sic_map.explain(project, smap, r.stderr)
at = ir["operations"][operation]["at"]
print(json.dumps({"step": step, "at": at, "answer": answer, "spans": spans, "incidents": incidents, "explained": explained,
                  "stderr": r.stderr[-1500:]}))
'''


UNLINKABLE = "entity: Booking\n"  # RequestBooking creates one: in the second pass, an unlinkable one (D40)


def main() -> int:
    bad = run(unlinkable=False)
    bad += run(unlinkable=True)
    return 1 if bad else 0


def run(unlinkable: bool) -> int:
    tmp = Path(tempfile.mkdtemp())
    project = tmp / "meeting-rooms"
    shutil.copytree(ROOT / "examples" / "meeting-rooms", project, ignore=shutil.ignore_patterns(".sic"))
    if unlinkable:
        spec = project / "spec" / "bookings.md"
        text = spec.read_text(encoding="utf-8")
        assert UNLINKABLE in text
        spec.write_text(text.replace(UNLINKABLE, UNLINKABLE + "unlinkable: true\n", 1), encoding="utf-8")
    script = tmp / "check.py"
    script.write_text(CHECK, encoding="utf-8")
    # the project's program, with its observer
    ts = project / "native" / "typescript"
    ts.mkdir(parents=True, exist_ok=True)
    (ts / "observed.ts").write_text(OBSERVED_TS, encoding="utf-8")
    rs = project / "native" / "rust"
    (rs / "src" / "bin" / "observed.rs").write_text(OBSERVED_RS, encoding="utf-8")
    (rs / "Cargo.toml").write_text((rs / "Cargo.toml").read_text(encoding="utf-8") + OBSERVED_BIN, encoding="utf-8")
    bad = 0
    for target in ("typescript", "rust"):
        spans = tmp / f"spans-{target}.jsonl"
        r = subprocess.run(SIC[:-2] + [str(script), str(ROOT), str(project), target, OPERATION],
                           capture_output=True, text=True, env={**os.environ, "SPANS": str(spans)})
        try:
            out = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            print(f"FAIL {target}: the check did not run\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
            bad += 1
            continue
        if "problem" in out:
            print(f"FAIL {target}: {out['problem']}")
            bad += 1
            continue
        step = out["step"]
        problems = []
        if out["answer"].get("error") != "internal":
            problems.append(f"the call answered {out['answer']}, not internal")
        unit = next((sp for sp in out["spans"] if sp["name"] == OPERATION), None)
        if unit is None or unit.get("at") != out["at"] or unit.get("kind") != "operation":
            problems.append(f"the observer saw no unit {OPERATION} of kind operation at {out['at']}: {out['spans']}")
        elif unit.get("error") != "internal" or unit.get("error_at") != step:
            problems.append(f"the unit {OPERATION} did not end with internal at {step}: {unit}")
        if not any(f"-> {step}" in line for line in out["explained"]):
            problems.append(f"sic explain does not reach {step} from the program's output: {out['explained']}\n{out['stderr']}")
        incident = next((x for x in out["incidents"] if x.get("request", {}).get("name") == OPERATION), None)
        if incident is None:
            problems.append(f"no incident of {OPERATION} reached the project's report: {out['incidents']}")
        elif unlinkable:
            # D40: neither the observer nor the incident learns who created the booking
            if unit is not None and unit.get("user") is not None:
                problems.append(f"the observer was told the user of {OPERATION}, which creates unlinkable records: {unit}")
            if incident["request"].get("user") is not None or incident.get("data") not in ({}, None):
                problems.append(f"the incident of {OPERATION} names its caller or holds the records: "
                                f"user {incident['request'].get('user')}, data {incident.get('data')}")
        else:
            if unit is not None and unit.get("user") is None:
                problems.append(f"the observer was not told the user of {OPERATION}: {unit}")
            if incident["request"].get("user") is None:
                problems.append(f"the incident of {OPERATION} does not name its caller: {incident['request']}")
        bad += bool(problems)
        if unlinkable:
            print(f"{'FAIL' if problems else 'OK  '} {target}: with Booking unlinkable, the observer and the "
                  f"incident of {OPERATION} do not learn its caller" + (":\n  " + "\n  ".join(problems) if problems else ""))
            continue
        how = "the exception's stack trace" if target == "typescript" else "the panic"
        print(f"{'FAIL' if problems else 'OK  '} {target}: a fault in {OPERATION} traces back to {step}"
              + (f" (the project's observer, and sic explain from {how}):" if not problems else ":\n  " + "\n  ".join(problems)))
        if not problems:
            print("\n".join("    " + line for line in out["explained"][:4]))
    shutil.rmtree(tmp)
    return bad


if __name__ == "__main__":
    sys.exit(main())
