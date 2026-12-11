"""A map written in an expression is a value of the type with fields its context expects
(D48).

On a copy of the shopping list, a module of its own places an item by hand: PlaceItem
writes `location: { aisle: input.aisle, shelf: input.shelf }`, a map in YAML, and ItemsAt
compares the location with `{"aisle": ..., "shelf": ...}`, a map in CEL. The examples say
what each gives, and a shelf 0 is `invalid_input` at the line of the map, as any value
out of its `min`. sic check types the maps; sic test runs the examples on the
interpreter; sic verify sends them, and random sessions, through the driver's wire, with
the reference interpreter as the backend (tests/reference_backend.py): the maps as
seeds, inputs and answers. A backend's own code is checked by its project's verify.

Usage: python3 tests/check_maps.py   (needs uv)
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reference_backend as B  # noqa: E402

B.under_uv(__file__)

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
```

```gherkin sic
Feature: Placing

  Scenario: an item placed by hand is where it was placed
    Given the fixture home_list
    And this Item exists:
      | as   | list      | name |
      | milk | groceries | milk |
    And I am anna
    When I call PlaceItem with { item: milk, aisle: 2, shelf: 3 }
    Then has(milk.location) && milk.location.aisle == 2 && milk.location.shelf == 3

  Scenario: a shelf that does not exist is refused
    Given the fixture home_list
    And this Item exists:
      | as   | list      | name |
      | milk | groceries | milk |
    And I am anna
    When I call PlaceItem with { item: milk, aisle: 2, shelf: 0 }
    Then it fails with invalid_input

  Scenario: the items at a place are those placed there
    Given the fixture home_list
    And these Item exist:
      | as    | list      | name  | location               |
      | bread | groceries | bread | { aisle: 1, shelf: 4 } |
      | salt  | groceries | salt  | { aisle: 1, shelf: 5 } |
    And I am anna
    When I call ItemsAt with { list: groceries, aisle: 1, shelf: 4 }
    Then output == [bread]
```
"""


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="sic-maps-"))
    project = B.copy("shopping-list", tmp / "shopping-list")
    (project / "spec" / "placing.md").write_text(PLACING, encoding="utf-8")
    bad = 0

    def expect(what: str, ok: bool, out: str) -> None:
        nonlocal bad
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {what}" + ("" if ok else f"\n{out[-3000:]}"), flush=True)

    r = B.sic("check", project)
    expect("sic check: the maps have the type their place expects", r.returncode == 0 and "\n0 errors" in "\n" + r.stdout,
           r.stdout + r.stderr)
    r = B.sic("test", project)
    expect("sic test: the interpreter builds and compares them", r.returncode == 0 and " 0 failed" in r.stdout,
           r.stdout + r.stderr)
    r = B.sic("verify", project, "--sessions", "2", "--steps", "200")
    out = r.stdout + r.stderr
    expect("sic verify through the driver's wire: the examples and random sessions agree with the interpreter",
           r.returncode == 0 and "FAIL" not in out and "OK   memory: the spec's examples" in out, out)
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
