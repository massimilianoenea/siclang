# Sale

Un ufficio ha delle sale riunioni, ognuna su un piano, con un numero massimo di
persone e un costo orario che serve alla contabilità interna. Una sala si può mettere
fuori servizio senza cancellarla: chi ha già una prenotazione la tiene, ma non se ne
fanno di nuove.

```yaml sic
module: Rooms
```

## La sala

```yaml sic
type: RoomName
base: Text
length: 1..40
trim: true
case: insensitive
---
type: Floor
values: [ground, first, second]
---
entity: Room
fields:
  name: RoomName
  floor: Floor
  capacity: { type: Integer, min: 1, max: 200 }
  price_per_hour: { type: Decimal, min: 0 }
  active: { type: Boolean, default: true }
unique:
  - fields: [name]
---
crud: Room
actions: [create, read, update, delete]
allow: authenticated
```

Due sale non possono avere lo stesso nome, maiuscole a parte: "Sala Blu" e "sala blu"
sono la stessa sala.

## Cercare una sala

Le sale attive che costano al massimo una certa cifra, dalla più cara alla più
economica; a parità di prezzo, per nome. E quelle fuori servizio.

```yaml sic
query: RoomsWithin
input:
  max_price: { type: Decimal, min: 0 }
  floor: Floor?
output: list<Room>
allow: authenticated
steps:
  - return:
      all: Room
      where: >-
        room.active
        && room.price_per_hour <= input.max_price
        && (!has(input.floor) || room.floor == input.floor)
      order_by: [{ desc: room.price_per_hour }, room.name]
---
query: OutOfService
output: list<Room>
allow: authenticated
steps:
  - return:
      all: Room
      where: "!room.active"
      order_by: [room.name]
```

## Esempi

```gherkin sic
Feature: Rooms

  @fixture
  Scenario: office
    Given this User exists:
      | as   | email            |
      | anna | anna@example.com |
    And these Room exist:
      | as    | name         | floor  | capacity | price_per_hour | active |
      | blue  | "Sala Blu"   | first  | 8        | 30             |        |
      | red   | "Sala Rossa" | ground | 4        | 12.5           |        |
      | attic | Soffitta     | second | 2        | 12.5           | false  |

  Scenario: rooms within a budget, the dearest first
    Given the fixture office
    And I am anna
    When I call RoomsWithin with { max_price: 40 }
    Then output == [blue, red]

  Scenario: a floor narrows the search
    Given the fixture office
    And I am anna
    When I call RoomsWithin with { max_price: 40, floor: ground }
    Then output == [red]

  Scenario: two rooms cannot share a name
    Given the fixture office
    And I am anna
    When I call CreateRoom with { name: "sala blu", floor: ground, capacity: 3, price_per_hour: 5 }
    Then it fails with conflict
```
