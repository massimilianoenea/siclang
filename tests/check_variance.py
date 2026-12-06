"""How SicLang relates one type to another (variance), and that it does not change between
releases: the rules are in docs/syntax.md, "How types relate".

Three groups of cases, all on a copy of the shopping list with a module of its own:

1. STATIC: one operation per case, through the compiler (in process, as `sic check`). Each
   case says the relation it tries (a value of type A where B is expected) and the verdict:
   accepted, or rejected with its code. A changed verdict fails the gate.
2. AGREED: the accepted relations whose meaning depends on the value (a Text into an
   ItemName, a Decimal into an Integer field, a list into a set, an ItemName into a Text):
   their examples say what happens, and `sic test` and `sic verify` check that the
   interpreter, TypeScript and Rust do it the same way (Postgres too with SIC_DATABASE_URL).
3. KNOWN: accepted relations that a target does not do yet, each with its issue. The gate
   runs them and expects the target to fail as recorded; when one starts passing, the gate
   says so, and the case moves to AGREED.

Usage: python3 tests/check_variance.py [--static]   (needs uv, node and npm, cargo)
  --static  only the compiler's verdicts (seconds, no target built)
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
sys.path.insert(0, str(ROOT / "tools"))

PRELUDE = """# Variance

```yaml sic
module: Variance
uses: [Lists, Households]
```

```yaml sic
type: Label
base: Text
length: 1..10
---
type: Unit
values: [pieces, kg]
---
type: Color
values: [red, kg]
---
type: Spot
fields:
  aisle: { type: Integer, min: 1 }
  shelf: { type: Integer, min: 1 }
---
event: Noted
fields:
  amount: { type: Integer, min: 1 }
---
entity: Note
fields:
  list: { type: ShoppingList, on_delete: cascade }
  text: Text
  label: Label?
  count: Integer?
  qty: Quantity?
  ratio: Decimal?
  mail: Email?
  day: Date?
  at: Timestamp?
  unit: Unit?
  spot: Spot?
  item: { type: Item?, on_delete: clear }
  names: list<Text>
  labels: list<Label>
  counts: list<Integer>
  ratios: list<Decimal>
  items: list<Item>
  lists: list<ShoppingList>
  people: many<User>
  folks: list<User>
---
rule: long_label
params:
  l: Label
expr: l.size() > 3
```

```yaml sic
operation: Probe
input:
  list: ShoppingList
  item: Item
  t: Text
  i: Integer
  d: Decimal
  b: Boolean
  e: Email
  day: Date
  ts: Timestamp
  u: Unit
  c: Color
  maybe: Text?
  ts_list: list<Text>
  is_list: list<Integer>
  ds_list: list<Decimal>
  items: list<Item>
OUTPUT
allow: anyone
steps:
  - create: Note
    as: note
    set:
      list: input.list
      text: '"x"'
      names: []
      labels: []
      counts: []
      ratios: []
      items: []
      lists: []
      people: []
      folks: []
STEPS
```
"""


def put(field: str, value: str) -> str:
    return f"  - update: note\n    set: {{ {field}: {value} }}"


def need(cond: str) -> str:
    return f"  - require: {cond}\n    else: nope"


# (case, the relation it tries, steps, output or None, verdict: "ok" or the error code)
STATIC = [
    # Named types over a base type: transparent, the constraints are checked on the value.
    ("text_to_alias", "Text where Label (Text, length 1..10) goes", put("label", "input.t"), None, "ok"),
    ("alias_to_text", "ItemName where Text goes", put("text", "input.item.name"), None, "ok"),
    ("alias_to_other_alias", "ItemName where Label goes", put("label", "input.item.name"), None, "ok"),
    ("int_to_quantity", "Integer where Quantity (Integer, min 1) goes", put("qty", "input.i"), None, "ok"),
    ("quantity_to_int", "Quantity where Integer goes", put("count", "input.item.quantity"), None, "ok"),
    ("decimal_to_int", "Decimal where Integer goes", put("count", "input.d"), None, "ok"),
    ("int_to_decimal", "Integer where Decimal goes", put("ratio", "input.i"), None, "ok"),
    ("text_to_email", "Text where Email goes", put("mail", "input.t"), None, "ok"),
    ("email_to_text", "Email where Text goes", put("text", "input.e"), None, "ok"),
    ("date_to_timestamp", "Date where Timestamp goes", put("at", "input.day"), None, "E0210"),
    ("text_to_int", "Text where Integer goes", put("count", "input.t"), None, "E0210"),
    ("bool_to_int", "Boolean where Integer goes", put("count", "input.b"), None, "E0210"),
    # Optional values: T goes where T? goes, not the other way.
    ("opt_to_required", "Text? where Text goes", put("text", "input.maybe"), None, "E0221"),
    ("required_to_opt", "Text where Label? goes", put("label", "input.t"), None, "ok"),
    ("null_to_required", "null where Text goes", put("text", "'null'"), None, "E0210"),
    ("null_to_opt", "null where Label? goes", put("label", "'null'"), None, "ok"),
    ("cond_null_to_required", "c ? Text : null where Text goes", put("text", "'input.b ? input.t : null'"), None, "E0221"),
    ("cond_null_first_to_required", "c ? null : Text where Text goes", put("text", "'input.b ? null : input.t'"), None, "E0221"),
    # References to entities: by name.
    ("entity_wrong", "ShoppingList where Item? goes", put("item", "input.list"), None, "E0210"),
    ("entity_eq_other_entity", "Item == ShoppingList", need("input.item == input.list"), None, "E0210"),
    ("entity_eq_text", "Item == Text", need("input.item == input.t"), None, "E0210"),
    # Lists: covariant in their elements; a list goes where a set goes and back.
    ("list_alias_to_list_text", "list<ItemName> where list<Text> goes", put("names", "'[input.item.name]'"), None, "ok"),
    ("list_text_to_list_alias", "list<Text> where list<Label> goes", put("labels", "input.ts_list"), None, "ok"),
    ("list_entity_wrong", "list<Item> where list<ShoppingList> goes", put("lists", "input.items"), None, "E0210"),
    ("list_to_many", "list<User> where many<User> goes", put("people", "'[me, me]'"), None, "ok"),
    ("many_to_list", "many<User> where list<User> goes", put("folks", "input.list.household.members"), None, "ok"),
    ("list_int_to_list_dec", "list<Integer> where list<Decimal> goes", put("ratios", "input.is_list"), None, "ok"),
    ("list_dec_to_list_int", "list<Decimal> where list<Integer> goes", put("counts", "input.ds_list"), None, "ok"),
    ("list_text_to_list_int", "list<Text> where list<Integer> goes", put("counts", "input.ts_list"), None, "E0210"),
    ("list_mixed_literal", "[Integer, Text]", put("counts", "'[1, input.t]'"), None, "E0210"),
    # Types with fields: by name; a map takes the type its place expects (D48).
    ("struct_to_other_struct", "ShelfLocation where Spot goes (same fields)", put("spot", "input.item.location"), None, "E0210"),
    ("map_extra_field", "a map with a field Spot does not have", put("spot", "{ aisle: 1, shelf: 1, bin: 2 }"), None, "E0103"),
    ("map_missing_field", "a map without a field of Spot", put("spot", "{ aisle: 1 }"), None, "E0208"),
    ("map_wrong_value", "a map with a Text where Integer goes", put("spot", "{ aisle: input.t, shelf: 1 }"), None, "E0210"),
    ("map_to_scalar", "a map where Text goes", put("text", "{ aisle: 1 }"), None, "E0210"),
    # Enumerations and states.
    ("text_to_enum", "Text where Unit goes", put("unit", "input.t"), None, "ok"),
    ("bad_literal_to_enum", "a text that is not a Unit where Unit goes", put("unit", "'\"liters\"'"), None, "E0241"),
    ("enum_to_text", "Unit where Text goes", put("text", "input.u"), None, "E0210"),
    ("enum_to_other_enum", "Color where Unit goes", put("unit", "input.c"), None, "E0210"),
    ("state_to_enum", "Item.state where Unit goes", put("unit", "input.item.state"), None, "E0210"),
    ("enum_eq_other_enum", "Unit == Color", need("input.u == input.c"), None, "E0210"),
    ("enum_eq_text", "Unit == Text", need("input.u == input.t"), None, "ok"),
    ("enum_eq_bad_literal", "Unit == a text that is not a Unit", need('input.u == "liters"'), None, "E0241"),
    ("state_eq_bad_literal", "Item.state == a text that is not a state", need('input.item.state == "gone"'), None, "E0241"),
    ("enum_order", "Unit < Unit", need("input.u < input.u"), None, "ok"),
    # Operators.
    ("text_plus_int", "Text + Integer", put("text", "input.t + input.i"), None, "E0210"),
    ("int_plus_dec", "Integer + Decimal is Decimal", put("ratio", "input.i + input.d"), None, "ok"),
    ("date_plus_duration", "Date + Duration", put("day", "input.day + days(1)"), None, "E0210"),
    ("timestamp_plus_duration", "Timestamp + Duration", put("at", "input.ts + days(1)"), None, "ok"),
    ("int_eq_dec", "Integer == Decimal", need("input.i == input.d"), None, "ok"),
    ("text_eq_int", "Text == Integer", need("input.t == input.i"), None, "E0210"),
    ("date_eq_ts", "Date == Timestamp", need("input.day == input.ts"), None, "E0210"),
    ("text_lt_email", "Text < Email", need("input.t < input.e"), None, "ok"),
    ("in_mismatch", "Integer in list<Text>", need("input.i in input.ts_list"), None, "E0210"),
    ("in_alias", "ItemName in list<Text>", need("input.item.name in input.ts_list"), None, "ok"),
    ("not_on_int", "! Integer", need("'!input.i'"), None, "E0210"),
    ("require_int", "require on an Integer", need("input.i"), None, "E0210"),
    ("cond_branches_differ", "c ? Integer : Text", put("count", "'input.b ? input.i : input.t'"), None, "E0210"),
    ("cond_int_dec", "c ? Integer : Decimal is Decimal", put("ratio", "'input.b ? input.i : input.d'"), None, "ok"),
    # Macros.
    ("exists_non_bool", "exists(x, Integer)", need("'input.items.exists(x, x.quantity)'"), None, "E0210"),
    ("filter_non_bool", "filter(x, Text)", put("items", "'input.items.filter(x, x.name)'"), None, "E0210"),
    ("map_to_list_text", "map(x, ItemName) where list<Text> goes", put("names", "'input.items.map(x, x.name)'"), None, "ok"),
    ("map_to_list_int_wrong", "map(x, ItemName) where list<Integer> goes", put("counts", "'input.items.map(x, x.name)'"), None, "E0210"),
    ("filter_keeps_type", "filter on list<Item> where list<ShoppingList> goes", put("lists", "'input.items.filter(x, x.quantity > 1)'"), None, "E0210"),
    # Calls and events: arguments are assignments to the parameters.
    ("rule_arg_text_to_alias", "Text as a Label argument", need("long_label(input.t)"), None, "ok"),
    ("rule_arg_wrong", "Integer as a Label argument", need("long_label(input.i)"), None, "E0210"),
    ("emit_int_to_constrained", "Integer into an event field with min", "  - emit: Noted\n    with: { amount: input.i }", None, "ok"),
    ("emit_text_to_int", "Text into an Integer event field", "  - emit: Noted\n    with: { amount: input.t }", None, "E0210"),
    # Outputs: the returned value goes where the output type goes.
    ("return_text_as_alias", "return Text, output Label", "  - return: input.t", "Label", "ok"),
    ("return_alias_as_text", "return ItemName, output Text", "  - return: input.item.name", "Text", "ok"),
    ("return_opt_as_required", "return Item?, output Item",
     "  - let: found\n    one: Item\n    where: item.list == input.list && item.name == input.t && item.state == \"to_buy\"\n"
     "  - return: found", "Item", "E0221"),
    ("return_required_as_opt", "return Item, output Item?", "  - return: input.item", "Item?", "ok"),
    ("return_null_as_opt", "return null, output Item?", "  - return: 'null'", "Item?", "ok"),
    ("return_int_as_quantity", "return Integer, output Quantity", "  - return: input.i", "Quantity", "ok"),
    ("return_wrong_entity", "return Item, output ShoppingList", "  - return: input.item", "ShoppingList", "E0210"),
    ("return_list_alias_as_list_text", "return list<ItemName>, output list<Text>",
     "  - return: 'input.items.map(x, x.name)'", "list<Text>", "ok"),
    ("return_all_wrong", "return all Item, output list<ShoppingList>",
     "  - return:\n      all: Item\n      where: item.list == input.list", "list<ShoppingList>", "E0210"),
]

# Accepted relations whose meaning depends on the value: every target does what the
# examples say, as the interpreter does.
AGREED = """# Variance at runtime

```yaml sic
module: Variance
uses: [Lists, Households]
```

```yaml sic
type: Label
base: Text
length: 1..10
---
type: Unit
values: [pieces, kg]
---
entity: Note
fields:
  list: { type: ShoppingList, on_delete: cascade }
  text: Text
  label: Label?
  count: Integer?
  ratio: Decimal?
  mail: Email?
  labels: list<Label>
  people: many<User>
---
rule: long_label
params:
  l: Label
expr: l.size() > 3
---
operation: SetLabel
input: { note: Note, t: Text }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { label: input.t }
---
operation: CopyName
input: { note: Note, item: Item }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { text: input.item.name }
---
query: NotesWithText
input: { list: ShoppingList, t: Text }
output: list<Note>
allow: is_member(input.list.household)
steps:
  - return:
      all: Note
      where: note.list == input.list && note.text == input.t
---
query: NameOf
input: { item: Item }
output: Text
allow: is_member(input.item.list.household)
steps:
  - return: input.item.name
---
operation: SetMail
input: { note: Note, t: Text }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { mail: input.t }
---
operation: AddMixed
input: { note: Note, i: Integer, d: Decimal }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { ratio: input.i + input.d }
---
query: SameNumber
input: { i: Integer, d: Decimal }
output: Boolean
allow: anyone
steps:
  - return: input.i == input.d
---
operation: Halve
input: { note: Note, i: Integer }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { count: input.i / 2 }
---
operation: SetLabels
input: { note: Note, ts: list<Text> }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { labels: input.ts }
---
operation: Twice
input: { note: Note }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { people: '[me, me]' }
---
query: Before
input: { u: Unit, v: Unit }
output: Boolean
allow: anyone
steps:
  - return: input.u < input.v
---
query: IsLongLabel
input: { t: Text }
output: Boolean
allow: anyone
steps:
  - return: long_label(input.t)
---
operation: NullLabel
input: { note: Note }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { label: 'null' }
---
fixture: a_note
given:
  - fixture: home_list
  - create: Note
    as: note
    set: { list: groceries, text: hello, labels: [ab], people: [] }
```

```yaml sic
example: a text goes into a label within its length
given: [{ fixture: a_note }]
actor: anna
when: { call: SetLabel, with: { note: note, t: abc } }
then:
  - expect: note.label == "abc"
---
example: a text beyond the length of a label is refused
given: [{ fixture: a_note }]
actor: anna
when: { call: SetLabel, with: { note: note, t: abcdefghijklmnop } }
then:
  error: invalid_input
---
example: an item name copied into a plain text is compared as plain text
given:
  - fixture: a_note
  - create: Item
    as: milk
    set: { list: groceries, name: Milk }
actor: anna
when: { call: CopyName, with: { note: note, item: milk } }
then:
  - expect: note.text == "Milk" && note.text != "MILK"
---
example: a plain text is compared with its case
given:
  - fixture: home_list
  - create: Note
    as: note
    set: { list: groceries, text: Milk, labels: [ab], people: [] }
actor: anna
when: { call: NotesWithText, with: { list: groceries, t: MILK } }
then:
  - expect: output == []
---
example: an item name returned as a text
given:
  - fixture: home_list
  - create: Item
    as: milk
    set: { list: groceries, name: Milk }
actor: anna
when: { call: NameOf, with: { item: milk } }
then:
  - expect: output == "Milk"
---
example: a text that is not an email is refused
given: [{ fixture: a_note }]
actor: anna
when: { call: SetMail, with: { note: note, t: nope } }
then:
  error: invalid_input
---
example: an integer plus a decimal is a decimal
given: [{ fixture: a_note }]
actor: anna
when: { call: AddMixed, with: { note: note, i: 1, d: 0.5 } }
then:
  - expect: note.ratio == 1.5
---
example: an integer equals the same decimal
when: { call: SameNumber, with: { i: 1, d: 1.0 } }
then:
  - expect: output == true
---
example: an integer divided by an integer stays an integer
given: [{ fixture: a_note }]
actor: anna
when: { call: Halve, with: { note: note, i: 7 } }
then:
  - expect: note.count == 3
---
example: texts into labels, one too long, are refused
given: [{ fixture: a_note }]
actor: anna
when: { call: SetLabels, with: { note: note, ts: [ab, abcdefghijklmnop] } }
then:
  error: invalid_input
---
example: a list with a repetition into a set keeps one
given: [{ fixture: a_note }]
actor: anna
when: { call: Twice, with: { note: note } }
then:
  - expect: note.people.size() == 1
---
example: values of an enumeration are ordered as texts
when: { call: Before, with: { u: pieces, v: kg } }
then:
  - expect: output == false
---
example: the argument of a rule is not checked against the parameter's constraints
when: { call: IsLongLabel, with: { t: abcdefghijklmnop } }
then:
  - expect: output == true
---
example: null into an optional field empties it
given:
  - fixture: home_list
  - create: Note
    as: note
    set: { list: groceries, text: hello, label: abc, labels: [ab], people: [] }
actor: anna
when: { call: NullLabel, with: { note: note } }
then:
  - expect: "!has(note.label)"
```
"""

KNOWN_HEAD = """# Variance not yet agreed

```yaml sic
module: Variance
uses: [Lists, Households]
```

```yaml sic
type: Label
base: Text
length: 1..10
---
type: Unit
values: [pieces, kg]
---
entity: Note
fields:
  list: { type: ShoppingList, on_delete: cascade }
  text: Text
  count: Integer?
  unit: Unit?
  names: list<Text>
  labels: list<Label>
---
fixture: a_note
given:
  - fixture: home_list
  - create: Note
    as: note
    set: { list: groceries, text: hello, names: [x], labels: [ab] }
---
"""


def update(name: str, inputs: str, value: str, with_: str, then: str, given: str = "[{ fixture: a_note }]") -> str:
    return KNOWN_HEAD + f"""operation: {name}
input: {{ note: Note, {inputs} }}
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: {{ {value} }}
---
example: known
given: {given}
actor: anna
when: {{ call: {name}, with: {{ note: note, {with_} }} }}
then:
{then}
```
"""


def query(name: str, inputs: str, output: str, expr: str, with_: str, then: str, given: str = "") -> str:
    return KNOWN_HEAD + f"""query: {name}
input: {{ {inputs} }}
output: {output}
allow: anyone
steps:
  - return: '{expr}'
---
example: known
{given}when: {{ call: {name}, with: {{ {with_} }} }}
then:
{then}
```
"""


EMIT = KNOWN_HEAD + """event: Noted
fields:
  amount: { type: Integer, min: 1 }
---
operation: Note0
input: { i: Integer }
allow: anyone
steps:
  - emit: Noted
    with: { amount: input.i }
---
example: known
when: { call: Note0, with: { i: 0 } }
then:
  error: invalid_input
```
"""
MILK = "\n  - fixture: a_note\n  - create: Item\n    as: milk\n    set: { list: groceries, name: Milk }"
REFUSED = "  error: invalid_input"

# (case, issue, target, how it fails today: "build" or "examples", spec)
KNOWN = [
    ("decimal_to_int", 34, "rust", "build",
     update("SetCount", "d: Decimal", "count: input.d", "d: 2.5", REFUSED)),
    ("text_to_enum", 34, "rust", "build",
     update("SetUnit", "t: Text", "unit: input.t", "t: liters", REFUSED)),
    ("enum_eq_text", 34, "rust", "build",
     query("IsUnit", "u: Unit, t: Text", "Boolean", "input.u == input.t", "u: kg, t: kg", "  - expect: output == true")),
    ("output_below_min", 35, "typescript", "examples",
     query("AsQuantity", "i: Integer", "Quantity", "input.i", "i: 0", REFUSED)),
    ("output_below_min", 35, "rust", "examples",
     query("AsQuantity", "i: Integer", "Quantity", "input.i", "i: 0", REFUSED)),
    ("event_below_min", 35, "typescript", "examples", EMIT),
    ("event_below_min", 35, "rust", "examples", EMIT),
    ("empty_list_of_alias_in_given", 36, "rust", "build",
     update("Relabel", "t: Text", "text: input.t", "t: y", '  - expect: note.text == "y"',
            "\n  - fixture: home_list\n  - create: Note\n    as: note\n    set: { list: groceries, text: x, names: [x], labels: [] }")),
    ("ci_text_in_branches", 37, "rust", "build",
     update("Pick", "item: Item, b: Boolean, t: Text", "text: 'input.b ? input.t : input.item.name'",
            "item: milk, b: false, t: y", '  - expect: note.text == "Milk"', MILK)),
    ("ci_text_in_list_literal", 37, "rust", "build",
     update("Both", "item: Item, t: Text", "names: '[input.item.name, input.t]'",
            "item: milk, t: y", '  - expect: note.names == ["Milk", "y"]', MILK)),
    ("ci_text_list_from_map", 37, "rust", "build",
     update("Names", "items: list<Item>", "names: 'input.items.map(x, x.name)'",
            "items: [milk]", '  - expect: note.names == ["Milk"]', MILK)),
    ("ci_text_rule_argument", 37, "rust", "build",
     query("Alike", "a: Text, b: Text", "Boolean", "same_name(input.a, input.b)", "a: Milk, b: MILK",
           "  - expect: output == true").replace(
         "---\nquery: Alike", "---\nrule: same_name\nparams:\n  a: ItemName\n  b: ItemName\nexpr: a == b\n---\nquery: Alike")),
]


def sic(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with",
                           "cel-python", "--with", "psycopg[binary]", "python", str(ROOT / "tools" / "sic.py"), *args],
                          capture_output=True, text=True)


def copy_project(tmp: Path, name: str) -> Path:
    project = tmp / name
    shutil.copytree(ROOT / "examples" / "shopping-list", project,
                    ignore=shutil.ignore_patterns(".sic", "node_modules", "ui"))
    manifest = project / "project.yaml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace("\nui: ui\n", "\n"), encoding="utf-8")
    return project


def static(project: Path) -> int:
    import validate_spec

    bad = 0
    spec = project / "spec" / "variance.md"
    for case, relation, steps, output, verdict in STATIC:
        text = PRELUDE.replace("OUTPUT\n", f"output: {output}\n" if output else "").replace("STEPS\n", steps + "\n")
        spec.write_text(text, encoding="utf-8")
        errors = validate_spec.analyse(project).report.errors
        codes = sorted({m.group(1) for e in errors if (m := re.search(r"variance\.md:\d+: error: (E\d+)", e))})
        elsewhere = [e for e in errors if "variance.md" not in e]
        got = ",".join(codes) or "ok"
        ok = got == verdict and not elsewhere
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {relation}: {got}" +
              ("" if ok else f" (expected {verdict})\n     " + "\n     ".join(errors)), flush=True)
    spec.unlink()
    return bad


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="sic-variance-"))
    bad = static(copy_project(tmp, "static"))
    if "--static" in sys.argv[1:]:
        shutil.rmtree(tmp, ignore_errors=True)
        return 1 if bad else 0

    def expect(what: str, ok: bool, out: str) -> None:
        nonlocal bad
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {what}" + ("" if ok else f"\n{out[-3000:]}"), flush=True)

    project = copy_project(tmp, "agreed")
    (project / "spec" / "variance.md").write_text(AGREED, encoding="utf-8")
    r = sic("test", str(project))
    expect("sic test: the interpreter does what the examples say", r.returncode == 0 and " 0 failed" in r.stdout,
           r.stdout + r.stderr)
    for target in ("typescript", "rust"):
        r = sic("verify", str(project), "--target", target, "--sessions", "1", "--steps", "150")
        out = r.stdout + r.stderr
        expect(f"sic verify on {target}: the accepted relations mean the same as in the interpreter",
               r.returncode == 0 and "FAIL" not in out, out)
        print("\n".join("     " + line[5:] for line in out.splitlines() if line.startswith("OK   ")), flush=True)

    for i, (case, issue, target, how, spec) in enumerate(KNOWN):
        project = copy_project(tmp, f"known-{i}")
        (project / "spec" / "variance.md").write_text(spec, encoding="utf-8")
        r = sic("test", str(project))
        expect(f"known {case}: the interpreter does what the example says", r.returncode == 0 and " 0 failed" in r.stdout,
               r.stdout + r.stderr)
        r = sic("verify", str(project), "--target", target, "--sessions", "0")
        out = r.stdout + r.stderr
        failed = "FAIL" in out and ((how == "build" and "build" in out.split("FAIL", 1)[1][:40]) or
                                    (how == "examples" and "examples" in out.split("FAIL", 1)[1][:60]))
        if r.returncode == 0 and "FAIL" not in out:
            expect(f"known {case} (#{issue}) now passes on {target}: move it from KNOWN to AGREED", False, out)
        else:
            expect(f"known {case} (#{issue}): {target} still fails its {how}, as recorded", failed, out)
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
