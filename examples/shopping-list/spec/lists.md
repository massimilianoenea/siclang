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

```yaml sic
fixture: home_list
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Household
    as: home
    set: { name: Home, members: [anna] }
  - create: ShoppingList
    as: groceries
    set: { name: Groceries, household: home }
---
example: adding an item already on the list increases its quantity
given:
  - fixture: home_list
  - create: Item
    as: milk
    set: { list: groceries, name: milk, quantity: 1 }
actor: anna
when:
  call: AddItem
  with: { list: groceries, name: Milk, quantity: 2 }
then:
  - expect: milk.quantity == 3
  - count: Item
    where: item.list == groceries
    equals: 1
---
example: only members can add items
given:
  - fixture: home_list
  - create: User
    as: eve
    set: { email: eve@example.com }
actor: eve
when:
  call: AddItem
  with: { list: groceries, name: bread }
then:
  error: forbidden
---
example: an item cannot be bought twice
given:
  - fixture: home_list
  - create: Item
    as: bread
    set:
      list: groceries
      name: bread
      state: bought
      bought_at: "2026-12-01T10:00:00Z"
actor: anna
when:
  call: MarkBought
  with: { item: bread }
then:
  error: invalid_transition
---
example: unmarking an item already back on the list merges the two
given:
  - fixture: home_list
  - create: Item
    as: old_milk
    set:
      list: groceries
      name: milk
      quantity: 2
      state: bought
      bought_at: "2026-12-01T10:00:00Z"
  - create: Item
    as: new_milk
    set: { list: groceries, name: Milk, quantity: 1 }
actor: anna
when:
  call: UnmarkBought
  with: { item: old_milk }
then:
  - expect: new_milk.quantity == 3
  - count: Item
    where: item.list == groceries
    equals: 1
---
example: bought items disappear after a week
given:
  - fixture: home_list
  - create: Item
    as: bread
    set:
      list: groceries
      name: bread
      state: bought
      bought_at: "2026-12-01T10:00:00Z"
  - create: Item
    as: eggs
    set:
      list: groceries
      name: eggs
      state: bought
      bought_at: "2026-12-08T10:00:00Z"
now: "2026-12-09T03:00:00Z"
when:
  schedule: ArchiveBought
then:
  - none: Item
    where: item.name == "bread"
  - exists: Item
    where: item.name == "eggs"
---
example: my lists are those of my households, by name
given:
  - fixture: home_list
  - create: ShoppingList
    as: party
    set: { name: Party, household: home }
  - create: User
    as: eve
    set: { email: eve@example.com }
  - create: Household
    as: other
    set: { name: Other home, members: [eve] }
  - create: ShoppingList
    as: hidden
    set: { name: Other groceries, household: other }
actor: anna
when:
  call: MyLists
  with: {}
then:
  - expect: output.items == [groceries, party]
  - expect: output.next == null
---
example: a page ends where the next one starts
given:
  - fixture: home_list
  - create: ShoppingList
    as: party
    set: { name: Party, household: home }
  - create: ShoppingList
    as: weekend
    set: { name: Weekend, household: home }
actor: anna
when:
  call: MyLists
  with: { after: groceries, limit: 1 }
then:
  - expect: output.items == [party]
  - expect: output.next == party
```

Removing an item deletes it from the list; what is left to buy is in name order,
without what has already been picked up.

```yaml sic
example: a removed item leaves the list
given:
  - fixture: home_list
  - create: Item
    as: eggs
    set: { list: groceries, name: eggs }
actor: anna
when:
  call: RemoveItem
  with: { item: eggs }
then:
  - count: Item
    where: item.list == groceries
    equals: 0
---
example: to buy, by name, without what is already bought
given:
  - fixture: home_list
  - create: Item
    as: rice
    set: { list: groceries, name: rice }
  - create: Item
    as: apples
    set: { list: groceries, name: apples }
  - create: Item
    as: tea
    set: { list: groceries, name: tea, state: bought, bought_at: "2026-12-01T10:00:00Z" }
actor: anna
when:
  call: ItemsToBuy
  with: { list: groceries }
then:
  - expect: output == [apples, rice]
```
