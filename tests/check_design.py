"""sic design without a model (docs/screens.md): the AI changes ui/ in place, and sic
design gives the work a beginning and an end.

On a copy of examples/shopping-list, the test plays the AI:

  1. a label changed: the request opens the work (the UI kept aside, the brief written
     with the request in it); --accept is refused before a --check; --check passes; a
     file changed after the check makes --accept refuse again; put back, --accept keeps
     the change and closes the work;
  2. a change the gate catches (a fixed quantity sent instead of the field's): --check
     fails, --accept is refused, --discard puts the UI back byte for byte;
  3. a generated file changed by hand (ui/openapi.json): --check fails.

The screens are served, as in sic test --screens, by the example's own backend
(project.yaml, backend:): its TypeScript code, built in each scratch copy and run
through its first driver.

Usage: python3 tests/check_design.py   (needs uv, node, npm and Chromium for Playwright)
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
SIC = [UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python", "--with", "gherkin-official", "python",
       str(ROOT / "tools" / "sic.py"), "design"]
LIST = Path("ui/src/screens/ShoppingList.tsx")
REQUEST = 'The "Remove" button should say "Delete".'


def design(project: Path, *args: str) -> tuple[int, str]:
    r = subprocess.run(SIC + [str(project), *args], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def ui(project: Path) -> dict[str, bytes]:
    folder = project / "ui"
    return {str(f.relative_to(folder)): f.read_bytes() for f in sorted(folder.rglob("*"))
            if f.is_file() and "node_modules" not in f.relative_to(folder).parts}


def main() -> int:
    tmp = Path(tempfile.mkdtemp())
    project = tmp / "shopping-list"
    shutil.copytree(ROOT / "examples" / "shopping-list", project, ignore=shutil.ignore_patterns("node_modules", ".sic"))
    modules = ROOT / "examples" / "shopping-list" / "ui" / "node_modules"
    if modules.exists():
        # the install sic design runs links the modules and, as another npm does, rewrites
        # the lockfile: a change of sic's, not one of the work (it goes back as it was)
        (project / "ui" / "install.mjs").write_text(
            'import fs from "node:fs";\n'
            f'fs.symlinkSync({json.dumps(str(modules.resolve()))}, "node_modules");\n'
            'fs.appendFileSync("package-lock.json", "\\n");\n', encoding="utf-8")
        yaml = project / "ui" / "screens.yaml"
        yaml.write_text(yaml.read_text(encoding="utf-8").replace(
            "install: npm install --no-audit --no-fund --silent", "install: node install.mjs"), encoding="utf-8")
    work = project / ".sic" / "design"
    screen = project / LIST
    results: list[tuple[str, list[str]]] = []

    # 1. a label changed, accepted
    problems = []
    code, out = design(project, REQUEST)
    if code != 0 or not (work / "brief.md").exists() or REQUEST not in (work / "brief.md").read_text(encoding="utf-8"):
        problems.append(f"the request did not open the work with its brief (exit {code})\n{out}")
    brief = (work / "brief.md").read_text(encoding="utf-8") if (work / "brief.md").exists() else ""
    prompt = brief.split("# The request")[0]
    if any(lib in prompt for lib in ("shadcn", "openapi", "package-lock", "React")) \
            or "ui/openapi.json, ui/src/openapi.d.ts" not in brief:
        problems.append("the brief names a stack, or not the map's generated files")
    code, out = design(project, REQUEST)
    if code != 1 or "already open" not in out:
        problems.append(f"a second request while one is open: exit {code}\n{out}")
    original = screen.read_text(encoding="utf-8")
    changed = original.replace('data-sic-op="RemoveItem">Remove</Button>', 'data-sic-op="RemoveItem">Delete</Button>')
    screen.write_text(changed, encoding="utf-8")
    code, out = design(project, "--accept")
    if code != 1 or "has not passed" not in out:
        problems.append(f"--accept before --check: exit {code}\n{out}")
    code, out = design(project, "--check")
    if code != 0 or "passed: src/screens/ShoppingList.tsx" not in out:
        problems.append(f"--check on the new label: exit {code}\n{out[-3000:]}")
    screen.write_text(changed + "\n", encoding="utf-8")
    code, out = design(project, "--accept")
    if code != 1 or "has not passed" not in out:
        problems.append(f"--accept after a change since the check: exit {code}\n{out}")
    screen.write_text(changed, encoding="utf-8")
    code, out = design(project, "--accept")
    if code != 0 or work.exists() or screen.read_text(encoding="utf-8") != changed:
        problems.append(f"--accept after the check: exit {code}, the work {'open' if work.exists() else 'closed'}\n{out}")
    results.append(("a label changed: checked, then accepted", problems))

    # 2. a change the gate catches, discarded
    problems = []
    before = ui(project)
    design(project, "A fixed quantity")
    text = screen.read_text(encoding="utf-8")
    old = 'quantity: quantity === "" ? null : Number(quantity)'
    assert old in text, "check_design: the screen changed"
    screen.write_text(text.replace(old, "quantity: 1", 1), encoding="utf-8")
    code, out = design(project, "--check")
    if code != 1 or "failed: src/screens/ShoppingList.tsx" not in out or "the data after the screen differ" not in out:
        problems.append(f"--check did not catch the fixed quantity: exit {code}\n{out[-3000:]}")
    code, out = design(project, "--accept")
    if code != 1:
        problems.append(f"--accept after a failed check: exit {code}\n{out}")
    code, out = design(project, "--discard")
    if code != 0 or work.exists() or ui(project) != before:
        problems.append(f"--discard did not put the UI back: exit {code}\n{out}")
    results.append(("a change the gate catches: refused, then discarded", problems))

    # 3. a generated file changed by hand
    problems = []
    design(project, "Change the contract")
    api = project / "ui" / "openapi.json"
    api.write_text(api.read_text(encoding="utf-8").replace('"openapi"', '"openapi" ', 1), encoding="utf-8")
    code, out = design(project, "--check")
    if code != 1 or "openapi.json is generated" not in out:
        problems.append(f"--check on a generated file: exit {code}\n{out[-3000:]}")
    design(project, "--discard")
    results.append(("a generated file changed by hand: refused", problems))

    bad = 0
    for name, problems in results:
        bad += bool(problems)
        print(f"{'FAIL' if problems else 'OK  '} {name}" + "".join("\n  " + p for p in problems))
    shutil.rmtree(tmp)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
