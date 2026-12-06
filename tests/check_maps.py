"""A map written in an expression is a value of the type with fields its context expects
(D48), and every target builds it the same way.

On a copy of the shopping list, a module of its own places an item by hand: PlaceItem
writes `location: { aisle: input.aisle, shelf: input.shelf }`, a map in YAML, and ItemsAt
compares the location with `{"aisle": ..., "shelf": ...}`, a map in CEL. The examples say
what each gives, and a shelf 0 is `invalid_input` at the line of the map, as any value
out of its `min`. sic test runs them on the interpreter; sic verify runs them, and random
sessions, on TypeScript and Rust (memory; Postgres too when SIC_DATABASE_URL is set).

Usage: python3 tests/check_maps.py   (needs uv, node and npm, cargo)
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

PLACING = """# Posizioni scritte a mano

```yaml sic
module: Placing
uses: [Lists, Households]
```

```yaml sic
operation: PlaceItem
input:
  item: Item
  aisle: Integer
  shelf: Integer
output: Item
allow: is_member(input.item.list.household)
steps:
  - update: input.item
    set:
      location: { aisle: input.aisle, shelf: input.shelf }
  - return: input.item
---
query: ItemsAt
input:
  list: ShoppingList
  aisle: Integer
  shelf: Integer
output: list<Item>
allow: is_member(input.list.household)
steps:
  - return:
      all: Item
      where: >-
        item.list == input.list
        && item.location == {"aisle": input.aisle, "shelf": input.shelf}
      order_by: [item.name]
---
example: an item placed by hand is where it was placed
given:
  - fixture: home_list
  - create: Item
    as: milk
    set: { list: groceries, name: milk }
actor: anna
when:
  call: PlaceItem
  with: { item: milk, aisle: 2, shelf: 3 }
then:
  - expect: has(milk.location) && milk.location.aisle == 2 && milk.location.shelf == 3
---
example: a shelf that does not exist is refused
given:
  - fixture: home_list
  - create: Item
    as: milk
    set: { list: groceries, name: milk }
actor: anna
when:
  call: PlaceItem
  with: { item: milk, aisle: 2, shelf: 0 }
then:
  error: invalid_input
---
example: the items at a place are those placed there
given:
  - fixture: home_list
  - create: Item
    as: bread
    set: { list: groceries, name: bread, location: { aisle: 1, shelf: 4 } }
  - create: Item
    as: salt
    set: { list: groceries, name: salt, location: { aisle: 1, shelf: 5 } }
actor: anna
when:
  call: ItemsAt
  with: { list: groceries, aisle: 1, shelf: 4 }
then:
  - expect: output == [bread]
```
"""


def sic(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with",
                           "cel-python", "--with", "psycopg[binary]", "python", str(ROOT / "tools" / "sic.py"), *args],
                          capture_output=True, text=True)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="sic-maps-"))
    project = tmp / "shopping-list"
    shutil.copytree(ROOT / "examples" / "shopping-list", project,
                    ignore=shutil.ignore_patterns(".sic", "node_modules", "ui"))
    manifest = project / "project.yaml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace("\nui: ui\n", "\n"), encoding="utf-8")
    (project / "spec" / "placing.md").write_text(PLACING, encoding="utf-8")
    bad = 0

    def expect(what: str, ok: bool, out: str) -> None:
        nonlocal bad
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {what}" + ("" if ok else f"\n{out[-3000:]}"), flush=True)

    r = sic("check", str(project))
    expect("sic check: the maps have the type their place expects", r.returncode == 0 and "\n0 errors" in "\n" + r.stdout,
           r.stdout + r.stderr)
    r = sic("test", str(project))
    expect("sic test: the interpreter builds and compares them", r.returncode == 0 and " 0 failed" in r.stdout,
           r.stdout + r.stderr)
    for target in ("typescript", "rust"):
        r = sic("verify", str(project), "--target", target, "--sessions", "2", "--steps", "200")
        out = r.stdout + r.stderr
        expect(f"sic verify on {target}: the examples and random sessions agree with the interpreter",
               r.returncode == 0 and "FAIL" not in out, out)
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
