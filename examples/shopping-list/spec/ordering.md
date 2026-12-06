# Shopping order

Someone at the supermarket sees the items in the order they come across them while
walking. This module holds the two parts of the application that templates alone do
not generate: an external service and a piece of free logic.

```yaml sic
module: Ordering
uses: [Lists, Households]
```

## Where an item is

Knowing that milk is in the dairy aisle is a judgment made at runtime, about items
nobody knows in advance. An external service makes it. If it does not answer, the
item stays without a location and ends up at the bottom of the list.

```yaml sic
integration: ProductLocator
actions:
  locate:
    input:
      name: ItemName
    output: ShelfLocation?
on_failure: absent
---
reaction: LocateNewItem
on_event: ItemAdded
steps:
  - update: event.item
    set:
      location: ProductLocator.locate(event.item.name)
```

## The serpentine path

The aisles are walked in a serpentine: the odd ones from the entrance to the back,
the even ones from the back to the entrance. Items without a location go last. At the
same location, items go in alphabetical order, so there is always only one result.
For the tie-break to be enough, the input must not have two items with the same
name: within a list, the `unique` constraint of `Item` already guarantees it.

```yaml sic
logic: OrderForShopping
input:
  items: list<Item>
output: list<Item>
requires:
  distinct_names: all_distinct(input.items.map(i, i.name))
guarantees:
  same_items: same_elements(output, input.items)
  unknown_last: >-
    consecutive(output).all(p, has(p.a.location) || !has(p.b.location))
  aisles_ascending: >-
    consecutive(output).all(p,
      !has(p.a.location) || !has(p.b.location)
      || p.a.location.aisle <= p.b.location.aisle)
  serpentine: >-
    consecutive(output).all(p,
      !has(p.a.location) || !has(p.b.location)
      || p.a.location.aisle != p.b.location.aisle
      || (p.a.location.aisle % 2 == 1
          ? p.a.location.shelf <= p.b.location.shelf
          : p.a.location.shelf >= p.b.location.shelf))
  tie_break: >-
    consecutive(output).all(p,
      p.a.location != p.b.location || p.a.name <= p.b.name)
```

## The route of a list

```yaml sic
query: ShoppingRoute
input:
  list: ShoppingList
output: list<Item>
allow: is_member(input.list.household)
steps:
  - let: to_buy
    all: Item
    where: item.list == input.list && item.state == "to_buy"
    order_by: [item.name]
  - return: OrderForShopping(to_buy)
```

## Examples

```yaml sic
example: items follow the serpentine path, unknown items last
given:
  - fixture: home_list
  - create: Item
    as: bread
    set: { list: groceries, name: bread, location: { aisle: 1, shelf: 5 } }
  - create: Item
    as: milk
    set: { list: groceries, name: milk, location: { aisle: 2, shelf: 1 } }
  - create: Item
    as: pasta
    set: { list: groceries, name: pasta, location: { aisle: 1, shelf: 2 } }
  - create: Item
    as: salt
    set: { list: groceries, name: salt, location: { aisle: 2, shelf: 8 } }
  - create: Item
    as: candles
    set: { list: groceries, name: candles }
when:
  call: OrderForShopping
  with: { items: [bread, milk, pasta, salt, candles] }
then:
  - expect: output == [pasta, bread, salt, milk, candles]
```

The route of a list follows the aisles and leaves out what has already been picked up.

```yaml sic
example: the route of a list leaves out what is bought
given:
  - fixture: home_list
  - create: Item
    as: bread
    set: { list: groceries, name: bread, location: { aisle: 1, shelf: 5 } }
  - create: Item
    as: pasta
    set: { list: groceries, name: pasta, location: { aisle: 1, shelf: 2 } }
  - create: Item
    as: tea
    set: { list: groceries, name: tea, state: bought, bought_at: "2026-12-01T10:00:00Z" }
actor: anna
when:
  call: ShoppingRoute
  with: { list: groceries }
then:
  - expect: output == [pasta, bread]
```
