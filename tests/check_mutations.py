"""Break the shopping-list example one mistake at a time and check that SicLang
notices each one.

The first group must be reported by `sic.py check` with the expected code. The
second group passes the checks but changes behaviour: `sic.py test` must fail
with the expected text, so the examples really run on the reference interpreter.

Usage: python3 tests/check_mutations.py   (needs uv)
"""
import shutil, subprocess, sys, tempfile, os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
M = [
 ("lists.md", "list: { type: ShoppingList, on_delete: cascade }", "list: ShoppingList", "E0207"),
 ("lists.md", "      && item.state == \"to_buy\"\n  - if", "  - if", "E0215"),
 ("lists.md", "if: existing != null", "if: true", "E0221"),
 ("ordering.md", "consecutive(output).all(p, has(p.a.location) || !has(p.b.location))", "consecutive(output).all(p, p.a.location.aisle > 0)", "E0221"),
 ("lists.md", "length: 1..80\ntrim: true\ncase: insensitive", "length: 1..80\ntrim: true", "E0231"),
 ("lists.md", "item.state == \"bought\"", "item.state == \"boughtt\"", "E0241"),
 ("lists.md", "apply: buy", "apply: purchase", "E0241"),
 ("households.md", "require: user != null", "require: true", "E0221"),
 ("lists.md", "it fails with invalid_transition", "it fails with already_bought", "E0251"),
 ("lists.md", "quantity: existing.quantity + input.quantity", "quantity: input.name", "E0210"),
 ("lists.md", "          list: input.list\n          name: input.name\n", "          list: input.list\n", "E0208"),
 ("households.md", "expr: me in household.members", "expr: me in household.member", "E0103"),
 ("lists.md", "| Groceries | home      |", "| Groceries | house     |", "E0104"),
 ("lists.md", "clear: [bought_at]", "clear: [name]", "E0209"),
 ("ordering.md", "same_elements(output", "same_elementz(output", "E0105"),
 ("ordering.md", "location: ProductLocator.locate(event.item.name)", "quantity: 2", "W0108"),
 ("ordering.md", "uses: [Lists, Households]", "uses: [Lists]", "E0102"),
 # a block left open: another opens inside it, or the file ends first
 ("lists.md", "        && item.bought_at < now - days(7)\n```\n", "        && item.bought_at < now - days(7)\n", "E0009"),
 # an instant has at most three digits of milliseconds
 ("lists.md", "And it is 2026-12-09T03:00:00Z", "And it is 2026-12-09T03:00:00.0001Z", "E0004"),
 # a map written in an expression takes the type its context expects (D48)
 ("ordering.md", "location: ProductLocator.locate(event.item.name)", 'location: { aisle: 1, shelf: event.item.name }', "E0210"),
 ("ordering.md", "location: ProductLocator.locate(event.item.name)", 'location: { aisle: 1, shelf: 2, row: 3 }', "E0103"),
 ("ordering.md", "location: ProductLocator.locate(event.item.name)", 'location: { aisle: 1 }', "E0208"),
 ("ordering.md", "location: ProductLocator.locate(event.item.name)", 'quantity: \'{"aisle": 1, "shelf": 2}.aisle\'', "E0210"),
 ("lists.md", "    as: added\n", "    as: existing\n", "E0107"),
 ("lists.md", "where: item.list == input.list && item.state == \"to_buy\"\n      order_by", "where: item.list == input.lists && item.state == \"to_buy\"\n      order_by", "E0103"),
 ("lists.md", "steps:\n  - delete: input.item", "steps:\n  - delete: input.item\n  - return: me.name", "E0103"),
 ("lists.md", "  - return:\n      all: Item", "  - update: input.list\n    set: { name: input.list.name }\n  - return:\n      all: Item", "E0261"),
 ("lists.md", "        set:\n          quantity: existing.quantity + input.quantity", "        set:\n          state: bought", "E0242"),
 ("lists.md", "output: page<ShoppingList>", "output: page<ItemName>", "E0262"),
 ("lists.md", "output: page<ShoppingList>\npage: 20", "output: list<ShoppingList>\npage: 20", "E0262"),
 ("lists.md", "      order_by: [shopping_list.name]\n", "", "E0263"),
 ("lists.md", "every: day\nat: \"03:00\"", "every: 2 hours\nat: \"03:00\"", "E0271"),
 ("lists.md", "at: \"03:00\"", "at: \"24:00\"", "E0271"),
 ("lists.md", "page: 20\nallow: authenticated", "page: 20\ninput:\n  after: Text\nallow: authenticated", "E0107"),
 ("households.md", "    And I am anna\n    When I call CreateHousehold", "    When I call CreateHousehold", "E0104"),
 ("ordering.md", "OrderForShopping(to_buy)", "OrderForShopping(to_buy, 1)", "E0106"),
 ("ordering.md", "  tie_break: >-\n    consecutive(output).all(p,\n      p.a.location != p.b.location || p.a.name <= p.b.name)\n", "", "E0412"),
 ("ordering.md", "      || p.a.location.aisle != p.b.location.aisle\n", "", "E0413"),
 ("households.md", "require: user != null", "require: user != null && user.email.matches(\"@example.com$\")", "E0105"),
 ("households.md", "require: user != null", "require: user != null && user.email.endsWith(7)", "E0210"),
 ("lists.md", "item.bought_at < now - days(7)", "date(item.bought_at) < date(\"2026-02-30\")", "E0210"),
 ("households.md", "  members: many<User>\n", "  members: many<User>\nme: members\n", "E0217"),
 ("households.md", "steps:\n  - create: Household\n    as: household\n    set:\n      name: input.name\n      members: [me]",
  "steps:\n  - create: User\n    as: friend\n    set: { email: input.name }\n  - create: Household\n    as: household\n    set:\n      name: input.name\n      members: [me]", "E0216"),
 ("lists.md", "item.bought_at < now - days(7)", "item.bought_at < item.quantity", "E0210"),
 ("households.md", "with { name: Home }", "with { name: Home, Smith }", "E0001"),
 ("households.md", "I call InviteMember with { household: home, email: nobody@example.com }", "I call CreateHousehold with { name: Other }", "W0111"),
 # examples and fixtures are Gherkin (D61): not in a yaml block, and only the steps there are
 ("households.md", "```gherkin sic\nFeature: Households\n", "```yaml sic\nexample: in YAML\nwhen: { call: CreateHousehold, with: { name: x } }\nthen: { error: forbidden }\n```\n\n```gherkin sic\nFeature: Households\n", "E0007"),
 ("households.md", "    When I call CreateHousehold", "    When I make CreateHousehold", "E0008"),
 ("lists.md", "  @fixture\n  Scenario: home_list\n", "  @fixture\n  Scenario: home_list\n    Given I am anna\n", "E0008"),
 ("lists.md", "  Scenario: an item cannot be bought twice\n", "  Scenario Outline: an item cannot be bought twice\n", "E0008"),
 # `like`: an example copies another (E0112)
 ("lists.md", "  Scenario: an item cannot be bought twice\n", "  Scenario: copy\n    Given the scenario \"no such example\"\n\n" + "  Scenario: an item cannot be bought twice\n", "E0112"),
 ("lists.md", "  Scenario: an item cannot be bought twice\n", "  Scenario: one\n    Given the scenario \"two\"\n\n  Scenario: two\n    Given the scenario \"one\"\n\n" + "  Scenario: an item cannot be bought twice\n", "E0112"),
 ("lists.md", "  Scenario: an item cannot be bought twice\n", "  Scenario: copy\n    Given I am anna\n    When I call AddItem with { list: groceries, name: x }\n    And it is called with { quantity: 5 }\n    Then it fails with forbidden\n\n" + "  Scenario: an item cannot be bought twice\n", "E0112"),
]
# Behaviour changes: (file, old, new, text expected in a FAIL of `sic.py test`).
B = [
 ("lists.md", "quantity: existing.quantity + input.quantity", "quantity: existing.quantity", "expect milk.quantity == 3 is false"),
 ("lists.md", "if: existing != null", "if: existing != null && false", "failed with conflict"),
 ("lists.md", "now - days(7)", "now - days(9)", "none Item is false"),
 ("lists.md", "  - apply: buy\n", "  - apply: unbuy\n", "expected error invalid_transition, but it succeeded"),
 # milliseconds count: bought a millisecond after the week's edge, the bread stays
 ("lists.md", "2026-12-01T10:00:00Z |\n      | eggs ", "2026-12-02T03:00:00.001Z |\n      | eggs ", "none Item is false"),
 # an instant written as text is that instant
 ("lists.md", "    Then no Item exists where item.name == \"bread\"\n", "    Then no Item exists where item.bought_at == \"2026-12-08T10:00:00Z\"\n", "none Item is false"),
 ("households.md", "members: [me]", "members: []", "expect same_elements(output.members, [anna]) is false"),
 ("households.md", "require: \"!(user in input.household.members)\"", "require: \"!(user in input.household.members) || true\"", "expected error already_member, but it succeeded"),
 ("ordering.md", "|| p.a.location.aisle <= p.b.location.aisle)", "|| p.a.location.aisle >= p.b.location.aisle)", "expect output == [pasta, bread, salt, milk, candles] is false"),
 ("ordering.md", "? p.a.location.shelf <= p.b.location.shelf\n          : p.a.location.shelf >= p.b.location.shelf", "? p.a.location.shelf >= p.b.location.shelf\n          : p.a.location.shelf <= p.b.location.shelf", "is false"),
 # a `like` example runs with the other's call and its own `with`, and fails on its own
 ("lists.md", "  Scenario: an item cannot be bought twice\n", "  Scenario: adding five more\n    Given the scenario \"adding an item already on the list increases its quantity\"\n    When it is called with { quantity: 5 }\n    Then milk.quantity == 7\n\n" + "  Scenario: an item cannot be bought twice\n", "expect milk.quantity == 7 is false"),
]
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
run = lambda cmd, d: subprocess.run([UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python", "--with", "gherkin-official", "python", str(ROOT/"tools/sic.py"), cmd, d], capture_output=True, text=True).stdout


def mutated(f, old, new):
    tmp = Path(tempfile.mkdtemp())
    shutil.copytree(ROOT/"examples/shopping-list/spec", tmp/"spec")
    # a project is its manifest and its spec (E0270 without project.yaml); not its UI
    manifest = (ROOT/"examples/shopping-list/project.yaml").read_text(encoding="utf-8")
    assert "\nui: ui\n" in manifest
    (tmp/"project.yaml").write_text(manifest.replace("\nui: ui\n", "\n"), encoding="utf-8")
    p = tmp/"spec"/f
    s = p.read_text(encoding="utf-8")
    assert old in s, (f, old)
    p.write_text(s.replace(old, new, 1), encoding="utf-8")
    return tmp


def main() -> int:
    bad = 0
    for f, old, new, code in M:
        tmp = mutated(f, old, new)
        out = run("check", str(tmp))
        lines = [l for l in out.splitlines() if ": error: " in l or ": warning: " in l]
        hit = any(code in l for l in lines)
        bad += not hit
        shutil.rmtree(tmp)
        print(("OK  " if hit else "MISS"), code, "|", " || ".join(l.split(": ", 1)[1] for l in lines) or "(nothing)")
    for f, old, new, text in B:
        tmp = mutated(f, old, new)
        clean = not any(": error: " in l for l in run("check", str(tmp)).splitlines())
        out = run("test", str(tmp))
        fails = [l.strip() for l in out.splitlines() if l.startswith("     ")]
        hit = clean and any(text in l for l in fails)
        bad += not hit
        shutil.rmtree(tmp)
        print(("OK  " if hit else "MISS"), "test", "|", (" || ".join(fails) or "(all examples pass)") + ("" if clean else " [check failed]"))
    print("missed:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
