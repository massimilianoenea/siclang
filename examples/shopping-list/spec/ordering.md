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

```gherkin sic
Feature: Ordering

  Scenario: items follow the serpentine path, unknown items last
    Given the fixture home_list
    And these Item exist:
      | as      | list      | name    | location               |
      | bread   | groceries | bread   | { aisle: 1, shelf: 5 } |
      | milk    | groceries | milk    | { aisle: 2, shelf: 1 } |
      | pasta   | groceries | pasta   | { aisle: 1, shelf: 2 } |
      | salt    | groceries | salt    | { aisle: 2, shelf: 8 } |
      | candles | groceries | candles |                        |
    When I call OrderForShopping with { items: [bread, milk, pasta, salt, candles] }
    Then output == [pasta, bread, salt, milk, candles]
```

The route of a list follows the aisles and leaves out what has already been picked up.

```gherkin sic
Feature: Ordering

  Scenario: the route of a list leaves out what is bought
    Given the fixture home_list
    And these Item exist:
      | as    | list      | name  | location               | state  | bought_at            |
      | bread | groceries | bread | { aisle: 1, shelf: 5 } |        |                      |
      | pasta | groceries | pasta | { aisle: 1, shelf: 2 } |        |                      |
      | tea   | groceries | tea   |                        | bought | 2026-12-01T10:00:00Z |
    And I am anna
    When I call ShoppingRoute with { list: groceries }
    Then output == [pasta, bread]
```
