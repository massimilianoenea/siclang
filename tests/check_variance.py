"""How SicLang relates one type to another (variance), and that it does not change between
releases: the rules are in docs/syntax.md, "How types relate".

Two groups of cases, both on a copy of the shopping list with a module of its own:

1. STATIC: one operation per case, through the compiler (in process, as `sic check`). Each
   case says the relation it tries (a value of type A where B is expected) and the verdict:
   accepted, or rejected with its code. A changed verdict fails the gate.
2. AGREED: the accepted relations whose meaning depends on the value (a Text into an
   ItemName, a Decimal into an Integer field, a list into a set, an ItemName into a Text):
   their examples say what happens. `sic test` checks that the interpreter does it, and
   `sic verify` sends the examples and random sessions through the driver's wire, with
   the reference interpreter as the backend (tests/reference_backend.py), so the values
   keep their meaning as seeds, inputs and answers. A backend's runtime meets these
   relations through its project's own examples and `sic verify`.

Usage: python3 tests/check_variance.py [--static]   (needs uv)
  --static  only the compiler's verdicts
"""
from __future__ import annotations

import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reference_backend as B  # noqa: E402

B.under_uv(__file__)
sys.path.insert(0, str(B.TOOLS))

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
    ("enum_to_text", "Unit where Text goes", put("text", "input.u"), None, "ok"),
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
    ("enum_in_texts", "Unit in list<Text>", need("input.u in input.ts_list"), None, "ok"),
    ("bool_to_text", "Boolean where Text goes", put("text", "input.b"), None, "E0210"),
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

# Accepted relations whose meaning depends on the value: every backend does what the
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
  unit: Unit?
  labels: list<Label>
  people: many<User>
  names: list<Text>?
  units: list<Unit>?
  counts: list<Integer>?
---
event: Noted
fields:
  amount: { type: Integer, min: 1 }
---
event: Counted
fields:
  quantity: Quantity
---
rule: same_name
params:
  a: ItemName
  b: ItemName
expr: a == b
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
operation: Divide
input: { note: Note, d: Decimal, e: Decimal }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { ratio: input.d / input.e }
---
operation: Remainder
input: { note: Note, d: Decimal, e: Decimal }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { ratio: input.d % input.e }
---
operation: DoubleCount
input: { note: Note, d: Decimal }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { count: input.d * 2 }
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
query: LongLabel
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
operation: SetCount
input: { note: Note, d: Decimal }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { count: input.d }
---
operation: SetRatio
input: { note: Note, i: Integer }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { ratio: input.i }
---
operation: SetUnit
input: { note: Note, t: Text }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { unit: input.t }
---
operation: UnitAsText
input: { note: Note, u: Unit }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { text: input.u }
---
query: IsUnit
input: { u: Unit, t: Text }
output: Boolean
allow: anyone
steps:
  - return: input.u == input.t
---
query: UnitAmong
input: { u: Unit, ts: list<Text> }
output: Boolean
allow: anyone
steps:
  - return: input.u in input.ts
---
operation: SetCounts
input: { note: Note, ds: list<Decimal> }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { counts: input.ds }
---
operation: SetUnits
input: { note: Note, ts: list<Text> }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { units: input.ts }
---
operation: UnitNames
input: { note: Note, us: list<Unit> }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { names: input.us }
---
operation: Pick
input: { note: Note, item: Item, b: Boolean, t: Text }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { text: 'input.b ? input.t : input.item.name' }
---
operation: Both
input: { note: Note, item: Item, t: Text }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { names: '[input.item.name, input.t]' }
---
operation: AllNames
input: { note: Note, items: list<Item> }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { names: 'input.items.map(x, x.name)' }
---
operation: Mix
input: { note: Note, b: Boolean, i: Integer, d: Decimal }
allow: is_member(input.note.list.household)
steps:
  - update: input.note
    set: { ratio: 'input.b ? input.i : input.d' }
---
query: Alike
input: { a: Text, b: Text }
output: Boolean
allow: anyone
steps:
  - return: same_name(input.a, input.b)
---
query: NameIs
input: { item: Item, t: Text }
output: Boolean
allow: is_member(input.item.list.household)
steps:
  - return: input.item.name == input.t
---
query: AsQuantity
input: { i: Integer }
output: Quantity
allow: anyone
steps:
  - return: input.i
---
query: AsLabel
input: { t: Text }
output: Label
allow: anyone
steps:
  - return: input.t
---
query: AsUnit
input: { t: Text }
output: Unit
allow: anyone
steps:
  - return: input.t
---
operation: Note0
input: { i: Integer }
allow: anyone
steps:
  - emit: Noted
    with: { amount: input.i }
---
operation: Count0
input: { i: Integer }
allow: anyone
steps:
  - emit: Counted
    with: { quantity: input.i }
```

```gherkin sic
Feature: Variance

  @fixture
  Scenario: a_note
    Given the fixture home_list
    And this Note exists:
      | as   | list      | text  | labels | people |
      | note | groceries | hello | [ab]   | []     |
```

```gherkin sic
Feature: Variance

  Scenario: a text goes into a label within its length
    Given the fixture a_note
    And I am anna
    When I call SetLabel with { note: note, t: abc }
    Then note.label == "abc"

  Scenario: a text beyond the length of a label is refused
    Given the fixture a_note
    And I am anna
    When I call SetLabel with { note: note, t: abcdefghijklmnop }
    Then it fails with invalid_input

  Scenario: an item name copied into a plain text is compared as plain text
    Given the fixture a_note
    And this Item exists:
      | as   | list      | name |
      | milk | groceries | Milk |
    And I am anna
    When I call CopyName with { note: note, item: milk }
    Then note.text == "Milk" && note.text != "MILK"

  Scenario: a plain text is compared with its case
    Given the fixture home_list
    And this Note exists:
      | as   | list      | text | labels | people |
      | note | groceries | Milk | [ab]   | []     |
    And I am anna
    When I call NotesWithText with { list: groceries, t: MILK }
    Then output == []

  Scenario: an item name returned as a text
    Given the fixture home_list
    And this Item exists:
      | as   | list      | name |
      | milk | groceries | Milk |
    And I am anna
    When I call NameOf with { item: milk }
    Then output == "Milk"

  Scenario: a text that is not an email is refused
    Given the fixture a_note
    And I am anna
    When I call SetMail with { note: note, t: nope }
    Then it fails with invalid_input

  Scenario: an integer plus a decimal is a decimal
    Given the fixture a_note
    And I am anna
    When I call AddMixed with { note: note, i: 1, d: 0.5 }
    Then note.ratio == 1.5

  Scenario: an integer equals the same decimal
    When I call SameNumber with { i: 1, d: 1.0 }
    Then output == true

  Scenario: an integer divided by an integer stays an integer
    Given the fixture a_note
    And I am anna
    When I call Halve with { note: note, i: 7 }
    Then note.count == 3

  Scenario: whole decimals divided keep the fraction
    Given the fixture a_note
    And I am anna
    When I call Divide with { note: note, d: 5, e: 2 }
    Then note.ratio == 2.5

  Scenario: the remainder of decimals takes the sign of the dividend
    Given the fixture a_note
    And I am anna
    When I call Remainder with { note: note, d: -7.5, e: 2 }
    Then note.ratio == -1.5

  Scenario: a computed whole decimal goes into an integer
    Given the fixture a_note
    And I am anna
    When I call DoubleCount with { note: note, d: 2.5 }
    Then note.count == 5

  Scenario: texts into labels, one too long, are refused
    Given the fixture a_note
    And I am anna
    When I call SetLabels with { note: note, ts: [ab, abcdefghijklmnop] }
    Then it fails with invalid_input

  Scenario: a list with a repetition into a set keeps one
    Given the fixture a_note
    And I am anna
    When I call Twice with { note: note }
    Then note.people.size() == 1

  Scenario: values of an enumeration are ordered as texts
    When I call Before with { u: pieces, v: kg }
    Then output == false

  Scenario: the argument of a rule is not checked against the parameter's constraints
    When I call LongLabel with { t: abcdefghijklmnop }
    Then output == true

  Scenario: null into an optional field empties it
    Given the fixture home_list
    And this Note exists:
      | as   | list      | text  | label | labels | people |
      | note | groceries | hello | abc   | [ab]   | []     |
    And I am anna
    When I call NullLabel with { note: note }
    Then !has(note.label)

  Scenario: a whole decimal goes into an integer
    Given the fixture a_note
    And I am anna
    When I call SetCount with { note: note, d: 2 }
    Then note.count == 2

  Scenario: a decimal with a fraction does not go into an integer
    Given the fixture a_note
    And I am anna
    When I call SetCount with { note: note, d: 2.5 }
    Then it fails with invalid_input

  Scenario: an integer goes into a decimal
    Given the fixture a_note
    And I am anna
    When I call SetRatio with { note: note, i: 3 }
    Then note.ratio == 3

  Scenario: a text that is a value goes into an enumeration
    Given the fixture a_note
    And I am anna
    When I call SetUnit with { note: note, t: kg }
    Then note.unit == "kg"

  Scenario: a text that is not a value does not go into an enumeration
    Given the fixture a_note
    And I am anna
    When I call SetUnit with { note: note, t: liters }
    Then it fails with invalid_input

  Scenario: a value of an enumeration goes into a text
    Given the fixture a_note
    And I am anna
    When I call UnitAsText with { note: note, u: kg }
    Then note.text == "kg"

  Scenario: a value of an enumeration equals its text
    When I call IsUnit with { u: kg, t: kg }
    Then output == true

  Scenario: a value of an enumeration is found among texts
    When I call UnitAmong with { u: kg, ts: [pieces, kg] }
    Then output == true

  Scenario: whole decimals go into a list of integers
    Given the fixture a_note
    And I am anna
    When I call SetCounts with { note: note, ds: [1, 2] }
    Then has(note.counts) && note.counts == [1, 2]

  Scenario: a decimal with a fraction does not go into a list of integers
    Given the fixture a_note
    And I am anna
    When I call SetCounts with { note: note, ds: [1, 1.5] }
    Then it fails with invalid_input

  Scenario: texts that are values go into a list of an enumeration
    Given the fixture a_note
    And I am anna
    When I call SetUnits with { note: note, ts: [kg, pieces] }
    Then has(note.units) && note.units == ["kg", "pieces"]

  Scenario: a text that is not a value does not go into a list of an enumeration
    Given the fixture a_note
    And I am anna
    When I call SetUnits with { note: note, ts: [kg, liters] }
    Then it fails with invalid_input

  Scenario: values of an enumeration go into a list of texts
    Given the fixture a_note
    And I am anna
    When I call UnitNames with { note: note, us: [kg] }
    Then has(note.names) && note.names == ["kg"]

  Scenario: an item name and a text in the branches of a choice
    Given the fixture a_note
    And this Item exists:
      | as   | list      | name |
      | milk | groceries | Milk |
    And I am anna
    When I call Pick with { note: note, item: milk, b: false, t: other }
    Then note.text == "Milk" && note.text != "MILK"

  Scenario: an item name and a text in one list
    Given the fixture a_note
    And this Item exists:
      | as   | list      | name |
      | milk | groceries | Milk |
    And I am anna
    When I call Both with { note: note, item: milk, t: other }
    Then has(note.names) && note.names == ["Milk", "other"]

  Scenario: the names of items as a list of texts
    Given the fixture a_note
    And this Item exists:
      | as   | list      | name |
      | milk | groceries | Milk |
    And I am anna
    When I call AllNames with { note: note, items: [milk] }
    Then has(note.names) && note.names == ["Milk"] && note.names != ["MILK"]

  Scenario: an integer and a decimal in the branches of a choice
    Given the fixture a_note
    And I am anna
    When I call Mix with { note: note, b: true, i: 2, d: 0.5 }
    Then note.ratio == 2

  Scenario: texts passed to item names are compared without case
    When I call Alike with { a: Milk, b: MILK }
    Then output == true

  Scenario: an item name compared with a text ignores case
    Given the fixture home_list
    And this Item exists:
      | as   | list      | name |
      | milk | groceries | Milk |
    And I am anna
    When I call NameIs with { item: milk, t: MILK }
    Then output == true

  Scenario: an integer returned as a quantity
    When I call AsQuantity with { i: 2 }
    Then output == 2

  Scenario: an integer below the min of the output is the specification's fault
    When I call AsQuantity with { i: 0 }
    Then it fails with invalid_output

  Scenario: a text beyond the length of the output is the specification's fault
    When I call AsLabel with { t: abcdefghijklmnop }
    Then it fails with invalid_output

  Scenario: a text returned as a value of an enumeration
    When I call AsUnit with { t: kg }
    Then output == "kg"

  Scenario: a text that is not a value of the output is the specification's fault
    When I call AsUnit with { t: liters }
    Then it fails with invalid_output

  Scenario: an event field below its min is the specification's fault
    When I call Note0 with { i: 0 }
    Then it fails with invalid_output

  Scenario: an event field below the min of its type is the specification's fault
    When I call Count0 with { i: 0 }
    Then it fails with invalid_output

  Scenario: an empty list of labels in test data
    Given the fixture home_list
    And this Note exists:
      | as   | list      | text  | labels | people |
      | note | groceries | hello | []     | []     |
    And I am anna
    When I call SetLabel with { note: note, t: abc }
    Then note.label == "abc" && note.labels.size() == 0
```
"""

def copy_project(tmp: Path, name: str) -> Path:
    return B.copy("shopping-list", tmp / name)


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
    r = B.sic("test", project)
    expect("sic test: the interpreter does what the examples say", r.returncode == 0 and " 0 failed" in r.stdout,
           r.stdout + r.stderr)
    r = B.sic("verify", project, "--sessions", "1", "--steps", "150")
    out = r.stdout + r.stderr
    expect("sic verify through the driver's wire: the accepted relations keep their meaning",
           r.returncode == 0 and "FAIL" not in out and "OK   memory: the spec's examples" in out, out)
    print("\n".join("     " + line[5:] for line in out.splitlines() if line.startswith("OK   ")), flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
