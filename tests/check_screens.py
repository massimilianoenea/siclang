"""Break the map of the shopping-list UI (ui/screens.yaml) one mistake at a time and
check that sic check notices each one with the expected code (tools/sic_ui.py,
docs/screens.md). The map as it is must pass.

Usage: uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official \\
         python tests/check_screens.py
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import sic_ir  # noqa: E402
import sic_ui  # noqa: E402
import validate_spec  # noqa: E402

# (old text, new text, expected code); None as old text: the file itself
M = [
    (None, "", "E0600"),
    (None, "screens: [", "E0600"),
    ("contract: ui@0.1", "contract: ui@0.1\ncolors: blue", "E0601"),
    ("dev: npx vite --port {port} --strictPort --host 127.0.0.1\n", "", "E0601"),
    ("dev: npx vite --port {port}", "dev: npx vite --port 5000", "E0601"),
    ("contract: ui@0.1", "contract: ui@0.1\nurl: http://localhost:5000", "E0601"),
    ("    home: true", "    home: true\n    layout: wide", "E0601"),
    ("  ShoppingList:", "  shopping-list:", "E0601"),
    ("    offers: [AddItem, MarkBought, RemoveItem]", "    offers: AddItem", "E0601"),
    ("    path: /\n", "    path: home\n", "E0602"),
    ("    path: /lists/:list", "    path: /lists/:id", "E0602"),
    ("    params: {list: ShoppingList}", "    params: {list: ShoppingList, item: Item}", "E0602"),
    ("    path: /lists/:list", "    path: /", "E0602"),
    ("    params: {list: ShoppingList}", "    params: {list: Basket}", "E0603"),
    ("[AddItem, MarkBought, RemoveItem]", "[AddItem, BuyItem, RemoveItem]", "E0604"),
    ("[AddItem, MarkBought, RemoveItem]", "[AddItem, ItemsToBuy, RemoveItem]", "E0604"),
    ("[GetShoppingList, ItemsToBuy]", "[GetShoppingList, ItemsToGet]", "E0605"),
    ("[GetShoppingList, ItemsToBuy]", "[GetShoppingList, AddItem]", "E0605"),
    ("contract: ui@0.1", "contract: ui@9", "E0606"),
    ("[AddItem, MarkBought, RemoveItem]", "[{AddItem: {item: list}}, MarkBought, RemoveItem]", "E0607"),
    ("[AddItem, MarkBought, RemoveItem]", "[{AddItem: {list: basket}}, MarkBought, RemoveItem]", "E0607"),
    ("[AddItem, MarkBought, RemoveItem]", "[{AddItem: {list: name}}, MarkBought, RemoveItem]", "E0607"),
]
# Maps that must pass: what the param gives, said in offers (or that it gives nothing).
GOOD = [
    ("[AddItem, MarkBought, RemoveItem]", "[{AddItem: {list: list}}, MarkBought, RemoveItem]"),
    ("[AddItem, MarkBought, RemoveItem]", "[{AddItem: {list: none}}, MarkBought, RemoveItem]"),
]


def main() -> int:
    a = validate_spec.analyse(ROOT / "examples/shopping-list")
    ir = sic_ir.lower(a)
    work = Path(tempfile.mkdtemp()) / "shopping-list"
    shutil.copytree(ROOT / "examples/shopping-list", work, ignore=shutil.ignore_patterns("node_modules", ".sic", "src"))
    f = work / "ui" / "screens.yaml"
    original = f.read_text(encoding="utf-8")

    def found() -> list[tuple[str, str, str]]:
        ui, problems = sic_ui.load(work)
        return problems + (sic_ui.check(ir, ui) if ui else [])

    base = found()
    if base:
        print("the map as it is does not pass:\n" + sic_ui.problems_text(base))
        return 1
    missed = 0
    for old, new, code in M:
        if old is None:
            f.write_text(new, encoding="utf-8")
        else:
            assert old in original, old
            f.write_text(original.replace(old, new, 1), encoding="utf-8")
        got = found()
        hit = any(c == code for _, c, _ in got)
        missed += not hit
        print("OK  " if hit else "MISS", code, (old or "(the file)").strip()[:40], "->", "; ".join(m for _, _, m in got)[:150])
    for old, new in GOOD:
        f.write_text(original.replace(old, new, 1), encoding="utf-8")
        got = found()
        missed += bool(got)
        print("OK  " if not got else "MISS", "passes:", new, "->", "; ".join(m for _, _, m in got)[:150])
    f.write_text(original, encoding="utf-8")
    shutil.rmtree(work.parent)
    print(f"\n{len(M) + len(GOOD) - missed} of {len(M) + len(GOOD)} as expected")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
