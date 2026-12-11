# Prenotazioni

Chiunque abbia un account può chiedere una sala per un intervallo di tempo, con degli
invitati. La richiesta diventa una prenotazione solo quando l'organizzatore la conferma:
in quel momento la sala non deve essere già occupata da un'altra prenotazione
confermata. Una richiesta mai confermata scade quando arriva il suo orario, e sparisce
una settimana dopo.

```yaml sic
module: Bookings
uses: [Rooms]
```

## La prenotazione

Una prenotazione dura al massimo otto ore. Finché esistono prenotazioni di una sala, la
sala non si può cancellare: si mette fuori servizio.

```yaml sic
entity: Booking
fields:
  room: { type: Room, on_delete: restrict }
  organizer: User
  title: { type: Text, length: 1..80, trim: true }
  starts_at: Timestamp
  ends_at: Timestamp
  attendees: many<User>
  confirmed_at: Timestamp?
states:
  values: [requested, confirmed, cancelled, expired]
  initial: requested
  transitions:
    confirm: { from: requested, to: confirmed, set: { confirmed_at: now } }
    cancel: { from: [requested, confirmed], to: cancelled }
    expire: { from: requested, to: expired }
invariants:
  ends_after_start: booking.ends_at > booking.starts_at
  at_most_eight_hours: booking.ends_at <= booking.starts_at + hours(8)
---
rule: organizes
params:
  booking: Booking
expr: booking.organizer == me
---
event: BookingConfirmed
fields:
  booking: Booking
---
event: BookingCancelled
fields:
  booking: Booking
```

## Chiedere una sala

La sala deve essere in servizio e abbastanza grande per l'organizzatore e i suoi
invitati. L'organizzatore non conta tra gli invitati. Gli invitati si scelgono tra i
colleghi, cioè le altre persone dell'ufficio, in ordine di email.

```yaml sic
operation: RequestBooking
input:
  room: Room
  title: { type: Text, length: 1..80, trim: true }
  starts_at: Timestamp
  ends_at: Timestamp
  attendees: many<User>
output: Booking
allow: authenticated
steps:
  - require: input.room.active
    else: room_out_of_service
  - require: input.ends_at > input.starts_at && input.ends_at <= input.starts_at + hours(8)
    else: bad_interval
  - require: size(input.attendees) < input.room.capacity
    else: room_too_small
  - require: "!(me in input.attendees)"
    else: organizer_invited
  - create: Booking
    as: booking
    set:
      room: input.room
      organizer: me
      title: input.title
      starts_at: input.starts_at
      ends_at: input.ends_at
      attendees: input.attendees
  - return: booking
---
query: Colleagues
output: list<User>
allow: authenticated
steps:
  - return:
      all: User
      where: user != me
      order_by: [user.email]
```

## Confermare e annullare

Si conferma solo una richiesta che non si sovrappone a una prenotazione già confermata
della stessa sala, e solo prima che cominci. Due prenotazioni una dopo l'altra non si
sovrappongono: una può cominciare nell'istante in cui l'altra finisce.

```yaml sic
operation: ConfirmBooking
input:
  booking: Booking
output: Booking
allow: organizes(input.booking)
steps:
  - require: input.booking.starts_at > now
    else: too_late
  - let: clash
    exists: Booking
    as: other
    where: >-
      other.room == input.booking.room
      && other.state == "confirmed"
      && other.starts_at < input.booking.ends_at
      && input.booking.starts_at < other.ends_at
  - require: "!clash"
    else: room_busy
  - apply: confirm
    to: input.booking
  - emit: BookingConfirmed
    with: { booking: input.booking }
  - return: input.booking
---
operation: CancelBooking
input:
  booking: Booking
allow: organizes(input.booking)
steps:
  - apply: cancel
    to: input.booking
  - emit: BookingCancelled
    with: { booking: input.booking }
```

## Allungare una richiesta

Finché non è confermata, una richiesta si può allungare, sempre entro le otto ore (otto
ore esatte vanno bene).

```yaml sic
operation: ExtendBooking
input:
  booking: Booking
  by: Duration
output: Booking
allow: organizes(input.booking)
steps:
  - require: input.booking.state == "requested"
    else: not_a_request
  - require: >-
      input.by > minutes(0)
      && input.booking.ends_at + input.by <= input.booking.starts_at + hours(8)
    else: bad_interval
  - update: input.booking
    set:
      ends_at: input.booking.ends_at + input.by
  - return: input.booking
```

## Spostare le richieste

Quando una sala va in manutenzione, le richieste non ancora confermate si spostano tutte
in un'altra sala, e il titolo lo ricorda. Le prenotazioni confermate restano dove sono.

```yaml sic
operation: MoveRequests
input:
  from_room: Room
  to_room: Room
allow: authenticated
steps:
  - require: input.from_room != input.to_room
    else: same_room
  - update:
      all: Booking
      where: booking.room == input.from_room && booking.state == "requested"
    set:
      room: input.to_room
      title: booking.title + " (spostata)"
```

## Il registro

Ogni conferma e ogni annullamento finiscono in un registro, che si svuota dopo trenta
giorni. Il registro segue la prenotazione: se sparisce lei, sparisce anche la sua storia.

```yaml sic
type: Change
values: [confirmed, cancelled]
---
entity: LogEntry
fields:
  booking: { type: Booking, on_delete: cascade }
  change: Change
  at: Timestamp
---
reaction: LogConfirmation
on_event: BookingConfirmed
steps:
  - create: LogEntry
    as: entry
    set: { booking: event.booking, change: confirmed, at: now }
---
reaction: LogCancellation
on_event: BookingCancelled
steps:
  - create: LogEntry
    as: entry
    set: { booking: event.booking, change: cancelled, at: now }
```

## Cosa vedo in agenda

Le prenotazioni confermate dove sono organizzatore o invitato che non sono finite a un
certo momento (una che finisce proprio allora non c'è più), in ordine di inizio e, se
cominciano insieme, di titolo. Le prenotazioni di una sala, prima le confermate più di
recente e poi quelle mai confermate. E quante prenotazioni confermate ha una sala.

```yaml sic
query: MyAgenda
input:
  from: Timestamp
output: list<Booking>
allow: authenticated
steps:
  - return:
      all: Booking
      where: >-
        booking.state == "confirmed"
        && booking.ends_at > input.from
        && (booking.organizer == me || me in booking.attendees)
      order_by: [booking.starts_at, booking.title]
---
query: RoomBookings
input:
  room: Room
output: list<Booking>
allow: authenticated
steps:
  - return:
      all: Booking
      where: booking.room == input.room
      order_by: [{ desc: booking.confirmed_at }, booking.title, booking.starts_at]
---
query: ConfirmedCount
input:
  room: Room
output: Integer
allow: authenticated
steps:
  - return:
      count: Booking
      where: booking.room == input.room && booking.state == "confirmed"
```

## Pulizia

```yaml sic
schedule: ExpireRequests
every: hour
steps:
  - apply: expire
    to:
      all: Booking
      where: booking.state == "requested" && booking.starts_at <= now
  - delete:
      all: Booking
      where: booking.state == "expired" && booking.starts_at <= now - days(7)
---
schedule: PurgeLog
every: day
at: "02:00"
steps:
  - delete:
      all: LogEntry
      where: entry.at < now - days(30)
      as: entry
```

## Esempi

```gherkin sic
Feature: Bookings

  @fixture
  Scenario: agenda
    Given the fixture office
    And these User exist:
      | as    | email             |
      | bruno | bruno@example.com |
      | carla | carla@example.com |

  Scenario: a request becomes a booking once confirmed, and is logged
    Given the fixture agenda
    And this Booking exists:
      | as      | room | organizer | title   | starts_at            | ends_at              | attendees |
      | standup | blue | anna      | Standup | 2026-01-02T09:00:00Z | 2026-01-02T09:30:00Z | [bruno]   |
    And I am anna
    When I call ConfirmBooking with { booking: standup }
    Then standup.state == "confirmed"
    And has(standup.confirmed_at)
    And there is 1 LogEntry where log_entry.booking == standup && log_entry.change == "confirmed"

  Scenario: a room cannot hold two confirmed bookings at once
    Given the fixture agenda
    And these Booking exist:
      | as       | room | organizer | title    | starts_at            | ends_at              | attendees | state     |
      | review   | blue | bruno     | Review   | 2026-01-02T10:00:00Z | 2026-01-02T11:00:00Z | []        | confirmed |
      | planning | blue | anna      | Planning | 2026-01-02T10:30:00Z | 2026-01-02T12:00:00Z | []        |           |
    And I am anna
    When I call ConfirmBooking with { booking: planning }
    Then it fails with room_busy

  Scenario: a booking can start when another one in the same room ends
    Given the fixture agenda
    And these Booking exist:
      | as       | room | organizer | title    | starts_at            | ends_at              | attendees | state     |
      | review   | blue | bruno     | Review   | 2026-01-02T10:00:00Z | 2026-01-02T11:00:00Z | []        | confirmed |
      | planning | blue | anna      | Planning | 2026-01-02T11:00:00Z | 2026-01-02T12:00:00Z | []        |           |
    And I am anna
    When I call ConfirmBooking with { booking: planning }
    Then planning.state == "confirmed"

  Scenario: a booking can end when another one in the same room starts
    Given the fixture agenda
    And these Booking exist:
      | as      | room | organizer | title   | starts_at            | ends_at              | attendees | state     |
      | review  | blue | bruno     | Review  | 2026-01-02T10:00:00Z | 2026-01-02T11:00:00Z | []        | confirmed |
      | standup | blue | anna      | Standup | 2026-01-02T09:30:00Z | 2026-01-02T10:00:00Z | []        |           |
    And I am anna
    When I call ConfirmBooking with { booking: standup }
    Then standup.state == "confirmed"

  Scenario: a request can be extended within eight hours
    Given the fixture agenda
    And this Booking exists:
      | as       | room | organizer | title    | starts_at            | ends_at              | attendees |
      | workshop | blue | anna      | Workshop | 2026-01-02T09:00:00Z | 2026-01-02T15:00:00Z | []        |
    And I am anna
    When I call ExtendBooking with { booking: workshop, by: "90 minutes" }
    Then workshop.ends_at == workshop.starts_at + minutes(450)

  Scenario: a request can be extended to exactly eight hours
    Given the scenario "a request can be extended within eight hours"
    When it is called with { by: "2 hours" }
    Then workshop.ends_at == workshop.starts_at + hours(8)

  Scenario: a request cannot be extended beyond eight hours
    Given the scenario "a request can be extended within eight hours"
    When it is called with { by: "3 hours" }
    Then it fails with bad_interval

  Scenario: requests move to another room, confirmed bookings stay
    Given the fixture agenda
    And these Booking exist:
      | as      | room | organizer | title   | starts_at            | ends_at              | attendees | state     |
      | standup | blue | anna      | Standup | 2026-01-02T09:00:00Z | 2026-01-02T09:30:00Z | []        |           |
      | review  | blue | bruno     | Review  | 2026-01-02T10:00:00Z | 2026-01-02T11:00:00Z | []        | confirmed |
    And I am anna
    When I call MoveRequests with { from_room: blue, to_room: red }
    Then standup.room == red && standup.title == "Standup (spostata)"
    And review.room == blue && review.title == "Review"

  Scenario: only the organizer confirms
    Given the fixture agenda
    And this Booking exists:
      | as      | room | organizer | title   | starts_at            | ends_at              | attendees |
      | standup | blue | anna      | Standup | 2026-01-02T09:00:00Z | 2026-01-02T09:30:00Z | [bruno]   |
    And I am bruno
    When I call ConfirmBooking with { booking: standup }
    Then it fails with forbidden

  Scenario: a room too small for the attendees
    Given the fixture agenda
    And these User exist:
      | as    | email             |
      | dario | dario@example.com |
      | elena | elena@example.com |
    And I am anna
    When I call RequestBooking with { room: red, title: "All hands", starts_at: 2026-01-03T09:00:00Z, ends_at: 2026-01-03T10:00:00Z, attendees: [bruno, carla, dario, elena] }
    Then it fails with room_too_small

  Scenario: a room's bookings, the latest confirmed first and the unconfirmed last
    Given the fixture agenda
    And these Booking exist:
      | as       | room | organizer | title    | starts_at            | ends_at              | attendees | state     | confirmed_at         |
      | standup  | blue | anna      | Standup  | 2026-01-02T09:00:00Z | 2026-01-02T09:30:00Z | []        |           |                      |
      | review   | blue | bruno     | Review   | 2026-01-02T10:00:00Z | 2026-01-02T11:00:00Z | []        | confirmed | 2025-12-30T08:00:00Z |
      | planning | blue | anna      | Planning | 2026-01-02T14:00:00Z | 2026-01-02T15:00:00Z | []        | confirmed | 2025-12-31T08:00:00Z |
    And I am anna
    When I call RoomBookings with { room: blue }
    Then output == [planning, review, standup]

  Scenario: a room with bookings cannot be deleted
    Given the fixture agenda
    And this Booking exists:
      | as      | room | organizer | title   | starts_at            | ends_at              | attendees |
      | standup | blue | anna      | Standup | 2026-01-02T09:00:00Z | 2026-01-02T09:30:00Z | []        |
    And I am anna
    When I call DeleteRoom with { record: blue }
    Then it fails with restricted

  Scenario: the agenda shows confirmed bookings where I take part
    Given the fixture agenda
    And these Booking exist:
      | as    | room | organizer | title     | starts_at            | ends_at              | attendees | state     |
      | late  | red  | bruno     | Retro     | 2026-01-02T16:00:00Z | 2026-01-02T17:00:00Z | [anna]    | confirmed |
      | early | blue | anna      | Standup   | 2026-01-02T09:00:00Z | 2026-01-02T09:30:00Z | []        | confirmed |
      | other | red  | bruno     | Interview | 2026-01-02T11:00:00Z | 2026-01-02T12:00:00Z | [carla]   | confirmed |
    And I am anna
    When I call MyAgenda with { from: 2026-01-02T00:00:00Z }
    Then output == [early, late]

  Scenario: in the agenda, bookings that start together are in order of title
    Given the fixture agenda
    And these Booking exist:
      | as     | room | organizer | title  | starts_at            | ends_at              | attendees | state     |
      | retro  | red  | anna      | Retro  | 2026-01-02T16:00:00Z | 2026-01-02T17:00:00Z | []        | confirmed |
      | budget | blue | bruno     | Budget | 2026-01-02T16:00:00Z | 2026-01-02T16:30:00Z | [anna]    | confirmed |
    And I am anna
    When I call MyAgenda with { from: 2026-01-02T00:00:00Z }
    Then output == [budget, retro]

  Scenario: the agenda leaves out a booking that ends exactly when it starts
    Given the fixture agenda
    And these Booking exist:
      | as      | room | organizer | title   | starts_at            | ends_at              | attendees | state     |
      | standup | blue | anna      | Standup | 2026-01-02T09:00:00Z | 2026-01-02T09:30:00Z | []        | confirmed |
      | review  | blue | anna      | Review  | 2026-01-02T09:30:00Z | 2026-01-02T10:00:00Z | []        | confirmed |
    And I am anna
    When I call MyAgenda with { from: 2026-01-02T09:30:00Z }
    Then output == [review]

  Scenario: my colleagues are the others, by email
    Given the fixture agenda
    And I am bruno
    When I call Colleagues
    Then output == [anna, carla]

  Scenario: old requests are dropped, recent ones stay
    Given the fixture agenda
    And these Booking exist:
      | as     | room | organizer | title  | starts_at            | ends_at              | attendees |
      | old    | blue | anna      | Old    | 2026-01-01T09:00:00Z | 2026-01-01T10:00:00Z | []        |
      | recent | blue | anna      | Recent | 2026-01-08T09:00:00Z | 2026-01-08T10:00:00Z | []        |
    And it is 2026-01-09T00:00:00Z
    When the schedule ExpireRequests runs
    Then no Booking exists where booking == old
    And recent.state == "expired"
```
