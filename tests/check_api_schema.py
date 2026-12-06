"""The calls in JSON Schema (D41) say what the driver does.

For both examples, `sic build` writes .sic/build/sic-api.schema.json; it must be a valid
JSON Schema (draft 2020-12). Then random sessions of sic verify run on the reference
interpreter behind the driver contract, and every request and answer is checked against
it: an input the call accepts fits <Name>Input, what it answers fits <Name>Output, and an
error is one of <Name>Error. An input the schema accepts is not refused as invalid_input
for its shape (the operation's own rules may still refuse it).

Usage: python3 tests/check_api_schema.py   (needs uv)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")

CHECK = r'''
import json, random, sys
from pathlib import Path
root, project = Path(sys.argv[1]), Path(sys.argv[2])
sys.path[:0] = [str(root / "tools"), str(root / "targets" / "driver")]
import jsonschema, validate_spec, sic_ir, sic_verify as V

ir = sic_ir.lower(validate_spec.analyse(project))
doc = json.loads((project / ".sic" / "build" / "sic-api.schema.json").read_text(encoding="utf-8"))
jsonschema.Draft202012Validator.check_schema(doc)
fmt = jsonschema.FormatChecker()

def fits(name, value):
    v = jsonschema.Draft202012Validator({**doc, "$ref": f"#/$defs/{name}"}, format_checker=fmt)
    return [e.message for e in v.iter_errors(value)][:2]

problems, calls, answers = [], 0, 0
for seed in range(3):
    ref = V.Reference(ir)
    gen = V.Requests(ir, random.Random(seed), ref)
    world, left = gen.world(), 150
    while True:
        step = next(world, None)
        if step is None:
            if left == 0:
                break
            left -= 1
            step = gen.next()
        answer = ref.send(step)
        if step.kind != "call" or not isinstance(step.msg, dict):
            continue
        name, calls = step.name, calls + 1
        shape = fits(f"{name}Input", step.msg.get("input") or {})
        if "ok" in answer:
            answers += 1
            if shape:
                problems.append(f"{name}: the call took an input its schema refuses ({shape}): {step.line}")
            if f"{name}Output" in doc["$defs"]:
                bad = fits(f"{name}Output", answer["ok"])
                if bad:
                    problems.append(f"{name}: the answer does not fit {name}Output ({bad}): {json.dumps(answer['ok'])[:300]}")
        else:
            if answer["error"] not in doc["$defs"][f"{name}Error"]["enum"]:
                problems.append(f"{name}: answered {answer['error']}, not one of {name}Error")
print(json.dumps({"calls": calls, "answers": answers, "problems": problems[:10]}))
'''


def main() -> int:
    import json

    tmp = Path(tempfile.mkdtemp(prefix="sic-api-"))
    script = tmp / "check.py"
    script.write_text(CHECK, encoding="utf-8")
    uv = [UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python",
          "--with", "rfc3339-validator", "python"]
    bad = 0
    for name in ("shopping-list", "meeting-rooms"):
        project = tmp / name
        shutil.copytree(ROOT / "examples" / name, project, ignore=shutil.ignore_patterns(".sic", "node_modules"))
        r = subprocess.run(uv + [str(ROOT / "tools" / "sic.py"), "build", str(project), "typescript"],
                           capture_output=True, text=True)
        if r.returncode:
            print(f"FAIL {name}: sic build\n{r.stdout[-1500:]}{r.stderr[-1500:]}")
            bad += 1
            continue
        r = subprocess.run(uv + [str(script), str(ROOT), str(project)], capture_output=True, text=True)
        try:
            out = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            print(f"FAIL {name}: the check did not run\n{r.stdout[-1500:]}{r.stderr[-1500:]}")
            bad += 1
            continue
        ok = not out["problems"] and out["answers"] > 0
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {name}: {out['calls']} calls of random sessions, {out['answers']} answered, "
              f"each fits sic-api.schema.json" + ("" if ok else ":\n  " + "\n  ".join(out["problems"])))
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
