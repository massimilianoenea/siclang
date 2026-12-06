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

```yaml sic
fixture: office
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Room
    as: blue
    set: { name: Sala Blu, floor: first, capacity: 8, price_per_hour: 30 }
  - create: Room
    as: red
    set: { name: Sala Rossa, floor: ground, capacity: 4, price_per_hour: 12.5 }
  - create: Room
    as: attic
    set: { name: Soffitta, floor: second, capacity: 2, price_per_hour: 12.5, active: false }
---
example: rooms within a budget, the dearest first
given:
  - fixture: office
actor: anna
when:
  call: RoomsWithin
  with: { max_price: 40 }
then:
  - expect: output == [blue, red]
---
example: a floor narrows the search
given:
  - fixture: office
actor: anna
when:
  call: RoomsWithin
  with: { max_price: 40, floor: ground }
then:
  - expect: output == [red]
---
example: two rooms cannot share a name
given:
  - fixture: office
actor: anna
when:
  call: CreateRoom
  with: { name: sala blu, floor: ground, capacity: 3, price_per_hour: 5 }
then:
  error: conflict
```
