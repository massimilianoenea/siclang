"""sic verify --mutants (tools/sic_mutants.py): how good the gate is on a specification.

On the small project of tests/backend, with a fixed seed and no backend declared (the
measure needs none: the mutants stand behind the reference interpreter):

  - the mutants are the same each time, and the report the same with one process or
    several;
  - the report says what each phase catches and the gate as a whole, and lists the
    mutants no phase catches with their spec lines;
  - mutants the examples must catch are caught (a permission loosened, a check dropped,
    the line of an error);
  - a constraint written once is one mutant, not one per copy crud makes of it (on
    meeting-rooms' Room);
  - a mutant of an IR the operators know is applied to a copy: the IR is left as it was.

Usage: python3 tests/check_gate_mutants.py   (needs uv)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")

if "--inner" not in sys.argv:
    sys.exit(subprocess.run([UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with",
                             "cel-python", "--with", "gherkin-official", "python", __file__, "--inner"]).returncode)

sys.path.insert(0, str(TOOLS))
import sic_mutants  # noqa: E402

PY = sys.executable
FAST = ["--seed", "0"]  # the default gate: about a second on this project


def sic(*args: str) -> tuple[int, str]:
    r = subprocess.run([PY, str(TOOLS / "sic.py"), *args], capture_output=True, text=True, encoding="utf-8",
                       timeout=600)
    return r.returncode, r.stdout + r.stderr


def main() -> int:
    bad = []

    def check(ok: bool, what: str):
        print(f"{'ok  ' if ok else 'FAIL'} {what}")
        if not ok:
            bad.append(what)

    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "notes"
        shutil.copytree(ROOT / "tests" / "backend" / "spec", p / "spec")
        (p / "project.yaml").write_text("name: notes\nlanguage: 0.1\ntimezone: Europe/Rome\ntoolchain: sic@0.1.0\n",
                                        encoding="utf-8")
        code1, one = sic("verify", str(p), "--mutants", "--jobs", "1", *FAST)
        code2, many = sic("verify", str(p), "--mutants", "--jobs", "3", *FAST)
        check(code1 == 0 and code2 == 0, f"it runs with no backend declared (exit {code1}, {code2})")
        check(one == many, "the report is the same with one process or three")
        print(one)

        head = re.match(r"(\d+) mutants of the specification", one)
        n = int(head.group(1)) if head else 0
        check(n > 20, f"the mutants are counted ({n})")
        for title in ("the spec's examples", "the language's semantics", "random sessions"):
            check(re.search(rf"  {re.escape(title)} +catch \d+/{n} \(\d+%\)", one) is not None,
                  f"the report says what {title} catch")
        gate = re.search(rf"  the gate +catches (\d+)/{n} \(\d+%\)", one)
        check(gate is not None, "the report says what the gate catches")
        alive = re.findall(r"^  (spec/\S+:\d+)  (.+)$", one, re.M)
        check(gate is not None and int(gate.group(1)) + len(alive) == n,
              "the mutants listed are those the gate does not catch, each with its line")
        check(re.search(r"^  by operator: .*allow \d+/\d+", one, re.M) is not None, "the report counts by operator")

        _, out = sic("ir", str(p), "-o", str(p / "ir.json"))
        ir = json.loads((p / "ir.json").read_text(encoding="utf-8"))
        before = json.dumps(ir, sort_keys=True)
        ms = sic_mutants.mutants(ir)
        check([m.what for m in ms] == [m.what for m in sic_mutants.mutants(ir)], "the mutants are the same each time")
        caught = {m.what for m in ms} - {what for _, what in alive}
        for what in ("ArchiveNote: allowed to anyone authenticated, not only `owns(input.note)`",
                     "RenameNote: the step `input.note.state == \"open\"` (archived_note) dropped"):
            check(what in {m.what for m in ms} and what in caught, f"caught: {what}")
        lines = [m for m in ms if m.operator == "line"]
        check(bool(lines) and all(m.what not in {w for _, w in alive} for m in lines),
              "a wrong line in an error's answer is caught")
        # crud's inputs copy the field's constraints, with the field's line (meeting-rooms' Room)
        _, out = sic("ir", str(ROOT / "examples" / "meeting-rooms"), "-o", str(Path(tmp) / "rooms.json"))
        rooms = json.loads((Path(tmp) / "rooms.json").read_text(encoding="utf-8"))
        copies = [m for m in sic_mutants.mutants(rooms) if m.operator == "bound" and m.at == "spec/rooms.md:28"
                  and "max" in m.what]
        check(len(copies) == 1 and len(copies[0].edits) == 3,
              f"a constraint written once is one mutant, changed in every copy ({[len(m.edits) for m in copies]})")
        for m in ms:
            sic_mutants.apply(ir, m)
        check(json.dumps(ir, sort_keys=True) == before, "the mutants change copies: the IR is left as it was")

    print(f"\n{len(bad)} failing" if bad else "\nall passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
