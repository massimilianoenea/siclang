# Shopping lists

Each household can have several lists ("Weekly groceries", "Saturday party"). Every
member sees and changes every list of the household.

```yaml sic
module: Lists
uses: [Households]
```

## Items and locations

The name of an item does not tell upper and lower case apart: "Milk" and "milk" are
the same item. The location in the store is optional: an external service finds it
(see [Shopping order](ordering.md)).

```yaml sic
type: ItemName
base: Text
length: 1..80
trim: true
case: insensitive
---
type: Quantity
base: Integer
min: 1
---
type: ShelfLocation
fields:
  aisle: { type: Integer, min: 1 }
  shelf: { type: Integer, min: 1 }
```

## The lists

```yaml sic
entity: ShoppingList
fields:
  name: { type: Text, length: 1..60 }
  household: Household
---
crud: ShoppingList
actions: [create, read, update, delete]
allow: is_member(record.household)
```

The home screen shows the lists of the households you belong to, by name, twenty at
a time.

```yaml sic
query: MyLists
output: page<ShoppingList>
page: 20
allow: authenticated
steps:
  - return:
      all: ShoppingList
      where: is_member(shopping_list.household)
      order_by: [shopping_list.name]
```

Deleting a list deletes its items too.

```yaml sic
entity: Item
fields:
  list: { type: ShoppingList, on_delete: cascade }
  name: ItemName
  quantity: { type: Quantity, default: 1 }
  location: ShelfLocation?
  bought_at: Timestamp?
states:
  values: [to_buy, bought]
  initial: to_buy
  transitions:
    buy:
      from: to_buy
      to: bought
      set: { bought_at: now }
    unbuy:
      from: bought
      to: to_buy
      clear: [bought_at]
unique:
  - fields: [list, name]
    where: item.state == "to_buy"
```

The same list never has two items to buy with the same name. An item already
bought, instead, can come back: if I buy milk today, I can put it back on the list
tomorrow.

## Adding an item

If the item is already on the list to buy, its quantity goes up instead of a
duplicate being created.

```yaml sic
event: ItemAdded
fields:
  item: Item
---
operation: AddItem
input:
  list: ShoppingList
  name: ItemName
  quantity: { type: Quantity, default: 1 }
output: Item
allow: is_member(input.list.household)
steps:
  - let: existing
    one: Item
    where: >-
      item.list == input.list
      && item.name == input.name
      && item.state == "to_buy"
  - if: existing != null
    then:
      - update: existing
        set:
          quantity: existing.quantity + input.quantity
      - return: existing
    else:
      - create: Item
        as: added
        set:
          list: input.list
          name: input.name
          quantity: input.quantity
      - emit: ItemAdded
        with: { item: added }
      - return: added
```

## Checking off and removing

If you uncheck an item that has meanwhile come back on the list, the two become
one: their quantities add up, as when you add an item that is already there.

```yaml sic
operation: MarkBought
input:
  item: Item
allow: is_member(input.item.list.household)
steps:
  - apply: buy
    to: input.item
---
operation: UnmarkBought
input:
  item: Item
output: Item
allow: is_member(input.item.list.household)
steps:
  - let: again
    one: Item
    where: >-
      item.list == input.item.list
      && item.name == input.item.name
      && item.state == "to_buy"
      && item != input.item
  - if: again != null
    then:
      - update: again
        set:
          quantity: again.quantity + input.item.quantity
      - delete: input.item
      - return: again
    else:
      - apply: unbuy
        to: input.item
      - return: input.item
---
operation: RemoveItem
input:
  item: Item
allow: is_member(input.item.list.household)
steps:
  - delete: input.item
```

## What is left to buy

```yaml sic
query: ItemsToBuy
input:
  list: ShoppingList
output: list<Item>
allow: is_member(input.list.household)
steps:
  - return:
      all: Item
      where: item.list == input.list && item.state == "to_buy"
      order_by: [item.name]
```

## Automatic cleanup

Bought items stay visible for a week, so you can check what was picked up. Then
they disappear.

```yaml sic
schedule: ArchiveBought
every: day
at: "03:00"
steps:
  - delete:
      all: Item
      where: >-
        item.state == "bought"
        && has(item.bought_at)
        && item.bought_at < now - days(7)
```

## Examples

```gherkin sic
Feature: Lists

  @fixture
  Scenario: home_list
    Given this User exists:
      | as   | email            |
      | anna | anna@example.com |
    And this Household exists:
      | as   | name | members |
      | home | Home | [anna]  |
    And this ShoppingList exists:
      | as        | name      | household |
      | groceries | Groceries | home      |

  Scenario: adding an item already on the list increases its quantity
    Given the fixture home_list
    And this Item exists:
      | as   | list      | name | quantity |
      | milk | groceries | milk | 1        |
    And I am anna
    When I call AddItem with { list: groceries, name: Milk, quantity: 2 }
    Then milk.quantity == 3
    And there is 1 Item where item.list == groceries

  Scenario: only members can add items
    Given the fixture home_list
    And this User exists:
      | as  | email           |
      | eve | eve@example.com |
    And I am eve
    When I call AddItem with { list: groceries, name: bread }
    Then it fails with forbidden

  Scenario: an item cannot be bought twice
    Given the fixture home_list
    And this Item exists:
      | as    | list      | name  | state  | bought_at            |
      | bread | groceries | bread | bought | 2026-12-01T10:00:00Z |
    And I am anna
    When I call MarkBought with { item: bread }
    Then it fails with invalid_transition

  Scenario: unmarking an item already back on the list merges the two
    Given the fixture home_list
    And these Item exist:
      | as       | list      | name | quantity | state  | bought_at            |
      | old_milk | groceries | milk | 2        | bought | 2026-12-01T10:00:00Z |
      | new_milk | groceries | Milk | 1        |        |                      |
    And I am anna
    When I call UnmarkBought with { item: old_milk }
    Then new_milk.quantity == 3
    And there is 1 Item where item.list == groceries

  Scenario: bought items disappear after a week
    Given the fixture home_list
    And these Item exist:
      | as    | list      | name  | state  | bought_at            |
      | bread | groceries | bread | bought | 2026-12-01T10:00:00Z |
      | eggs  | groceries | eggs  | bought | 2026-12-08T10:00:00Z |
    And it is 2026-12-09T03:00:00Z
    When the schedule ArchiveBought runs
    Then no Item exists where item.name == "bread"
    And an Item exists where item.name == "eggs"

  Scenario: my lists are those of my households, by name
    Given the fixture home_list
    And this ShoppingList exists:
      | as    | name  | household |
      | party | Party | home      |
    And this User exists:
      | as  | email           |
      | eve | eve@example.com |
    And this Household exists:
      | as    | name         | members |
      | other | "Other home" | [eve]   |
    And this ShoppingList exists:
      | as     | name              | household |
      | hidden | "Other groceries" | other     |
    And I am anna
    When I call MyLists
    Then output.items == [groceries, party]
    And output.next == null

  Scenario: a page ends where the next one starts
    Given the fixture home_list
    And these ShoppingList exist:
      | as      | name    | household |
      | party   | Party   | home      |
      | weekend | Weekend | home      |
    And I am anna
    When I call MyLists with { after: groceries, limit: 1 }
    Then output.items == [party]
    And output.next == party
```

Removing an item deletes it from the list; what is left to buy is in name order,
without what has already been picked up.

```gherkin sic
Feature: Lists

  Scenario: a removed item leaves the list
    Given the fixture home_list
    And this Item exists:
      | as   | list      | name |
      | eggs | groceries | eggs |
    And I am anna
    When I call RemoveItem with { item: eggs }
    Then there are 0 Item where item.list == groceries

  Scenario: to buy, by name, without what is already bought
    Given the fixture home_list
    And these Item exist:
      | as     | list      | name   | state  | bought_at            |
      | rice   | groceries | rice   |        |                      |
      | apples | groceries | apples |        |                      |
      | tea    | groceries | tea    | bought | 2026-12-01T10:00:00Z |
    And I am anna
    When I call ItemsToBuy with { list: groceries }
    Then output == [apples, rice]
```
