"""Ids are opaque (docs/driver.md): a backend numbers its records as it likes.

The interpreter takes its ids from one counter for every entity. Here the backend is the
reference driver numbering each entity on its own, from 103 in steps of 100 (a User and
an Item may both be 103), and an unlinkable entity's records at random
(tests/ids_driver.py): other ways of numbering, which the contract allows. sic verify on
the shopping list must still pass: it pairs the interpreter's records with the backend's
and compares in the interpreter's ids. And it must still notice a real difference: the
same store giving a created record a reference to the wrong record fails the gate. Both
again behind tests/text_ids_driver.py, with ids like "t103". Last, an unlinkable entity
(D40): with random ids it passes, its answers compared as sets; with ids in the order of
creation (the plain reference driver) it fails.

Usage: python3 tests/check_ids.py   (needs uv)
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reference_backend as B  # noqa: E402

B.under_uv(__file__)

PY = sys.executable
HERE = Path(__file__).resolve().parent
FAST = ["--sessions", "2", "--steps", "200", "--shrink-seconds", "30"]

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


def ids(mode: str) -> list[str]:
    return [PY, str(HERE / "ids_driver.py"), str(B.TOOLS), mode]


def text(project: Path, cmd: list[str]) -> list[str]:
    return [PY, str(HERE / "text_ids_driver.py"), str(project), str(B.TOOLS), *cmd]


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="sic-ids-"))
    project = B.copy("shopping-list", tmp / "shopping-list")
    bad = 0

    def verify(drivers: dict[str, list[str]], where: Path = project):
        B.use(where, drivers)
        r = B.sic("verify", where, *FAST)
        return r.returncode, r.stdout + r.stderr

    def expect(what: str, ok: bool, out: str) -> None:
        nonlocal bad
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {what}" + ("" if ok else f"\n{out[-3000:]}"), flush=True)

    code, out = verify({"per-entity": ids("per-entity")})
    expect("a store numbering each entity on its own (103, 203...) passes sic verify",
           code == 0 and "OK   per-entity: random sessions" in out, out)
    code, out = verify({"wrong": ids("wrong")})
    expect("the same store pointing an Item to the wrong list fails it",
           code != 0 and "FAIL wrong: random sessions" in out, out)
    code, out = verify({"text": text(project, ids("per-entity"))})
    expect('a driver with text ids ("t103") passes sic verify', code == 0 and "OK   text: random sessions" in out, out)
    code, out = verify({"text-wrong": text(project, ids("wrong"))})
    expect("with text ids, an Item pointing to the wrong list still fails it",
           code != 0 and "FAIL text-wrong: random sessions" in out, out)

    whispers = B.copy("shopping-list", tmp / "whispers")
    (whispers / "spec" / "whispers.md").write_text(WHISPERS, encoding="utf-8")
    code, out = verify({"random": ids("per-entity")}, whispers)
    expect("an unlinkable entity with random ids passes sic verify, its answers compared as sets",
           code == 0 and "OK   random: random sessions" in out, out)
    code, out = verify({"linked": B.reference()}, whispers)
    expect("a store giving the unlinkable entity ids in the order of creation fails it",
           code != 0 and "which is unlinkable, follow the order" in out, out)

    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
