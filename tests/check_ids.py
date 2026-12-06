"""Ids are opaque (docs/driver.md): a target numbers its records as it likes.

The interpreter takes its ids from one counter for every entity. On a copy of the tools,
the TypeScript pack's memory store is changed to number each entity on its own, from 103
in steps of 100 (a User and an Item may both be 103): another way of numbering, which the
contract allows. sic verify on the shopping list must still pass: it pairs the
interpreter's records with the target's and compares in the interpreter's ids. And it
must still notice a real difference: the same store giving a created record a reference
to the wrong record fails the gate.

Usage: python3 tests/check_ids.py   (needs uv, node and npm)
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
RUNTIME = Path("targets") / "typescript" / "runtime" / "runtime.ts"

# each entity its own counter: 103, 203, 303...
PER_ENTITY = [
    ("  private nextId = 1;\n", "  private nextId = 1;\n  private counters = new Map<string, number>();\n"),
    ("const saved = { tables: structuredClone(this.tables), nextId: this.nextId };",
     "const saved = { tables: structuredClone(this.tables), nextId: this.nextId, counters: new Map(this.counters) };"),
    ("      this.nextId = saved.nextId;\n", "      this.nextId = saved.nextId;\n      this.counters = saved.counters;\n"),
    ("    const id = this.unlinkable.has(entity) ? this.randomId(entity) : this.nextId++;\n",
     "    const n = (this.counters.get(entity) ?? 0) + 1;\n    this.counters.set(entity, n);\n"
     "    const id = this.unlinkable.has(entity) ? this.randomId(entity) : 100 * n + 3;\n"),
]
# a store that forgets unlinkable (D40): its ids follow the order of creation
LINKED = ("    const id = this.unlinkable.has(entity) ? this.randomId(entity) : this.nextId++;\n",
          "    const id = this.nextId++;\n")
# an unlinkable entity in the shopping list, for the last two cases
WHISPERS = """# Sussurri

```yaml sic
module: Whispers
```

```yaml sic
entity: Whisper
fields:
  body: Text
unlinkable: true
---
operation: Whisper
input:
  body: Text
output: Whisper
allow: authenticated
steps:
  - create: Whisper
    as: w
    set: { body: input.body }
  - return: w
---
query: Whispers
output: list<Whisper>
allow: authenticated
steps:
  - return:
      all: Whisper
```
"""
# and a bug: an Item written with the list of the record made before it
WRONG = ("    this.table(entity).set(id, structuredClone(values));\n",
         "    const v = structuredClone(values);\n"
         "    if (entity === \"Item\" && typeof v.list === \"number\" && v.list > 103) v.list -= 100;\n"
         "    this.table(entity).set(id, v);\n")


# the TypeScript pack starts its driver behind tests/text_ids_driver.py: ids like "t103"
TEXT_IDS = [(
    '    return ["node", "driver.ts"], b.dir',
    '    return [sys.executable, ' + repr(str(ROOT / "tests" / "text_ids_driver.py"))
    + ', str(b.project), TOOLS, "node", "driver.ts"], b.dir',
)]


def tools(tmp: Path, name: str, patches: list[tuple[str, str]], pack_patches: list[tuple[str, str]] = ()) -> Path:
    copy = tmp / name
    for part in ("tools", "targets", "docs"):
        shutil.copytree(ROOT / part, copy / part, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
    for f, changes in ((copy / RUNTIME, patches), (copy / "targets" / "typescript" / "generate.py", pack_patches)):
        text = f.read_text(encoding="utf-8")
        for old, new in changes:
            new = new.replace("TOOLS", repr(str(copy / "tools")))
            assert old in text, f"check_ids: {f.name} changed: no {old!r}"
            text = text.replace(old, new, 1)
        f.write_text(text, encoding="utf-8")
    return copy


def verify(copy: Path, project: Path) -> subprocess.CompletedProcess:
    cmd = [UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python",
           "python", str(copy / "tools" / "sic.py"), "verify", str(project), "--target", "typescript",
           "--sessions", "2", "--steps", "200", "--shrink-seconds", "30"]
    env = {k: v for k, v in os.environ.items() if k != "SIC_DATABASE_URL"}
    cached = ROOT / "examples" / "shopping-list" / ".sic" / "build" / "typescript" / "node_modules"
    if cached.exists():
        env["SIC_NODE_MODULES"] = str(cached)
    return subprocess.run(cmd, env=env, capture_output=True, text=True)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="sic-ids-"))
    project = tmp / "shopping-list"
    shutil.copytree(ROOT / "examples" / "shopping-list", project, ignore=shutil.ignore_patterns(".sic", "node_modules"))
    bad = 0

    r = verify(tools(tmp, "per-entity", PER_ENTITY), project)
    out = r.stdout + r.stderr
    ok = r.returncode == 0 and "OK   typescript/memory: random sessions" in out
    bad += not ok
    print(f"{'OK  ' if ok else 'FAIL'} a store numbering each entity on its own (103, 203...) passes sic verify"
          + ("" if ok else f"\n{out[-3000:]}"))

    r = verify(tools(tmp, "wrong", [*PER_ENTITY, WRONG]), project)
    out = r.stdout + r.stderr
    ok = r.returncode != 0 and "FAIL typescript/memory: random sessions" in out
    bad += not ok
    print(f"{'OK  ' if ok else 'FAIL'} the same store pointing an Item to the wrong list fails it"
          + ("" if ok else f"\n{out[-3000:]}"))

    r = verify(tools(tmp, "text", PER_ENTITY, TEXT_IDS), project)
    out = r.stdout + r.stderr
    ok = r.returncode == 0 and "OK   typescript/memory: random sessions" in out
    bad += not ok
    print(f"{'OK  ' if ok else 'FAIL'} a driver with text ids (\"t103\") passes sic verify"
          + ("" if ok else f"\n{out[-3000:]}"))

    r = verify(tools(tmp, "text-wrong", [*PER_ENTITY, WRONG], TEXT_IDS), project)
    out = r.stdout + r.stderr
    ok = r.returncode != 0 and "FAIL typescript/memory: random sessions" in out
    bad += not ok
    print(f"{'OK  ' if ok else 'FAIL'} with text ids, an Item pointing to the wrong list still fails it"
          + ("" if ok else f"\n{out[-3000:]}"))

    whispers = tmp / "whispers"
    shutil.copytree(ROOT / "examples" / "shopping-list", whispers, ignore=shutil.ignore_patterns(".sic", "node_modules"))
    (whispers / "spec" / "whispers.md").write_text(WHISPERS, encoding="utf-8")
    r = verify(tools(tmp, "random", []), whispers)
    out = r.stdout + r.stderr
    ok = r.returncode == 0 and "OK   typescript/memory: random sessions" in out
    bad += not ok
    print(f"{'OK  ' if ok else 'FAIL'} an unlinkable entity with random ids passes sic verify, its answers compared as sets"
          + ("" if ok else f"\n{out[-3000:]}"))

    r = verify(tools(tmp, "linked", [LINKED]), whispers)
    out = r.stdout + r.stderr
    ok = r.returncode != 0 and "which is unlinkable, follow the order" in out
    bad += not ok
    print(f"{'OK  ' if ok else 'FAIL'} a store giving the unlinkable entity ids in the order of creation fails it"
          + ("" if ok else f"\n{out[-3000:]}"))

    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
