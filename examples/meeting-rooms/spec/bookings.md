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

```yaml sic
fixture: agenda
given:
  - fixture: office
  - create: User
    as: bruno
    set: { email: bruno@example.com }
  - create: User
    as: carla
    set: { email: carla@example.com }
---
example: a request becomes a booking once confirmed, and is logged
given:
  - fixture: agenda
  - create: Booking
    as: standup
    set:
      room: blue
      organizer: anna
      title: Standup
      starts_at: "2026-01-02T09:00:00Z"
      ends_at: "2026-01-02T09:30:00Z"
      attendees: [bruno]
actor: anna
when:
  call: ConfirmBooking
  with: { booking: standup }
then:
  - expect: standup.state == "confirmed"
  - expect: has(standup.confirmed_at)
  - count: LogEntry
    where: log_entry.booking == standup && log_entry.change == "confirmed"
    equals: 1
---
example: a room cannot hold two confirmed bookings at once
given:
  - fixture: agenda
  - create: Booking
    as: review
    set:
      room: blue
      organizer: bruno
      title: Review
      starts_at: "2026-01-02T10:00:00Z"
      ends_at: "2026-01-02T11:00:00Z"
      attendees: []
      state: confirmed
  - create: Booking
    as: planning
    set:
      room: blue
      organizer: anna
      title: Planning
      starts_at: "2026-01-02T10:30:00Z"
      ends_at: "2026-01-02T12:00:00Z"
      attendees: []
actor: anna
when:
  call: ConfirmBooking
  with: { booking: planning }
then:
  error: room_busy
---
example: a booking can start when another one in the same room ends
given:
  - fixture: agenda
  - create: Booking
    as: review
    set:
      room: blue
      organizer: bruno
      title: Review
      starts_at: "2026-01-02T10:00:00Z"
      ends_at: "2026-01-02T11:00:00Z"
      attendees: []
      state: confirmed
  - create: Booking
    as: planning
    set:
      room: blue
      organizer: anna
      title: Planning
      starts_at: "2026-01-02T11:00:00Z"
      ends_at: "2026-01-02T12:00:00Z"
      attendees: []
actor: anna
when:
  call: ConfirmBooking
  with: { booking: planning }
then:
  - expect: planning.state == "confirmed"
---
example: a booking can end when another one in the same room starts
given:
  - fixture: agenda
  - create: Booking
    as: review
    set:
      room: blue
      organizer: bruno
      title: Review
      starts_at: "2026-01-02T10:00:00Z"
      ends_at: "2026-01-02T11:00:00Z"
      attendees: []
      state: confirmed
  - create: Booking
    as: standup
    set:
      room: blue
      organizer: anna
      title: Standup
      starts_at: "2026-01-02T09:30:00Z"
      ends_at: "2026-01-02T10:00:00Z"
      attendees: []
actor: anna
when:
  call: ConfirmBooking
  with: { booking: standup }
then:
  - expect: standup.state == "confirmed"
---
example: a request can be extended within eight hours
given:
  - fixture: agenda
  - create: Booking
    as: workshop
    set:
      room: blue
      organizer: anna
      title: Workshop
      starts_at: "2026-01-02T09:00:00Z"
      ends_at: "2026-01-02T15:00:00Z"
      attendees: []
actor: anna
when:
  call: ExtendBooking
  with: { booking: workshop, by: 90 minutes }
then:
  - expect: workshop.ends_at == workshop.starts_at + minutes(450)
---
example: a request can be extended to exactly eight hours
given:
  - fixture: agenda
  - create: Booking
    as: workshop
    set:
      room: blue
      organizer: anna
      title: Workshop
      starts_at: "2026-01-02T09:00:00Z"
      ends_at: "2026-01-02T15:00:00Z"
      attendees: []
actor: anna
when:
  call: ExtendBooking
  with: { booking: workshop, by: 2 hours }
then:
  - expect: workshop.ends_at == workshop.starts_at + hours(8)
---
example: a request cannot be extended beyond eight hours
given:
  - fixture: agenda
  - create: Booking
    as: workshop
    set:
      room: blue
      organizer: anna
      title: Workshop
      starts_at: "2026-01-02T09:00:00Z"
      ends_at: "2026-01-02T15:00:00Z"
      attendees: []
actor: anna
when:
  call: ExtendBooking
  with: { booking: workshop, by: 3 hours }
then:
  error: bad_interval
---
example: requests move to another room, confirmed bookings stay
given:
  - fixture: agenda
  - create: Booking
    as: standup
    set:
      room: blue
      organizer: anna
      title: Standup
      starts_at: "2026-01-02T09:00:00Z"
      ends_at: "2026-01-02T09:30:00Z"
      attendees: []
  - create: Booking
    as: review
    set:
      room: blue
      organizer: bruno
      title: Review
      starts_at: "2026-01-02T10:00:00Z"
      ends_at: "2026-01-02T11:00:00Z"
      attendees: []
      state: confirmed
actor: anna
when:
  call: MoveRequests
  with: { from_room: blue, to_room: red }
then:
  - expect: standup.room == red && standup.title == "Standup (spostata)"
  - expect: review.room == blue && review.title == "Review"
---
example: only the organizer confirms
given:
  - fixture: agenda
  - create: Booking
    as: standup
    set:
      room: blue
      organizer: anna
      title: Standup
      starts_at: "2026-01-02T09:00:00Z"
      ends_at: "2026-01-02T09:30:00Z"
      attendees: [bruno]
actor: bruno
when:
  call: ConfirmBooking
  with: { booking: standup }
then:
  error: forbidden
---
example: a room too small for the attendees
given:
  - fixture: agenda
  - create: User
    as: dario
    set: { email: dario@example.com }
  - create: User
    as: elena
    set: { email: elena@example.com }
actor: anna
when:
  call: RequestBooking
  with:
    room: red
    title: All hands
    starts_at: "2026-01-03T09:00:00Z"
    ends_at: "2026-01-03T10:00:00Z"
    attendees: [bruno, carla, dario, elena]
then:
  error: room_too_small
---
example: a room's bookings, the latest confirmed first and the unconfirmed last
given:
  - fixture: agenda
  - create: Booking
    as: standup
    set:
      room: blue
      organizer: anna
      title: Standup
      starts_at: "2026-01-02T09:00:00Z"
      ends_at: "2026-01-02T09:30:00Z"
      attendees: []
  - create: Booking
    as: review
    set:
      room: blue
      organizer: bruno
      title: Review
      starts_at: "2026-01-02T10:00:00Z"
      ends_at: "2026-01-02T11:00:00Z"
      attendees: []
      state: confirmed
      confirmed_at: "2025-12-30T08:00:00Z"
  - create: Booking
    as: planning
    set:
      room: blue
      organizer: anna
      title: Planning
      starts_at: "2026-01-02T14:00:00Z"
      ends_at: "2026-01-02T15:00:00Z"
      attendees: []
      state: confirmed
      confirmed_at: "2025-12-31T08:00:00Z"
actor: anna
when:
  call: RoomBookings
  with: { room: blue }
then:
  - expect: output == [planning, review, standup]
---
example: a room with bookings cannot be deleted
given:
  - fixture: agenda
  - create: Booking
    as: standup
    set:
      room: blue
      organizer: anna
      title: Standup
      starts_at: "2026-01-02T09:00:00Z"
      ends_at: "2026-01-02T09:30:00Z"
      attendees: []
actor: anna
when:
  call: DeleteRoom
  with: { record: blue }
then:
  error: restricted
---
example: the agenda shows confirmed bookings where I take part
given:
  - fixture: agenda
  - create: Booking
    as: late
    set:
      room: red
      organizer: bruno
      title: Retro
      starts_at: "2026-01-02T16:00:00Z"
      ends_at: "2026-01-02T17:00:00Z"
      attendees: [anna]
      state: confirmed
  - create: Booking
    as: early
    set:
      room: blue
      organizer: anna
      title: Standup
      starts_at: "2026-01-02T09:00:00Z"
      ends_at: "2026-01-02T09:30:00Z"
      attendees: []
      state: confirmed
  - create: Booking
    as: other
    set:
      room: red
      organizer: bruno
      title: Interview
      starts_at: "2026-01-02T11:00:00Z"
      ends_at: "2026-01-02T12:00:00Z"
      attendees: [carla]
      state: confirmed
actor: anna
when:
  call: MyAgenda
  with: { from: "2026-01-02T00:00:00Z" }
then:
  - expect: output == [early, late]
---
example: in the agenda, bookings that start together are in order of title
given:
  - fixture: agenda
  - create: Booking
    as: retro
    set:
      room: red
      organizer: anna
      title: Retro
      starts_at: "2026-01-02T16:00:00Z"
      ends_at: "2026-01-02T17:00:00Z"
      attendees: []
      state: confirmed
  - create: Booking
    as: budget
    set:
      room: blue
      organizer: bruno
      title: Budget
      starts_at: "2026-01-02T16:00:00Z"
      ends_at: "2026-01-02T16:30:00Z"
      attendees: [anna]
      state: confirmed
actor: anna
when:
  call: MyAgenda
  with: { from: "2026-01-02T00:00:00Z" }
then:
  - expect: output == [budget, retro]
---
example: the agenda leaves out a booking that ends exactly when it starts
given:
  - fixture: agenda
  - create: Booking
    as: standup
    set:
      room: blue
      organizer: anna
      title: Standup
      starts_at: "2026-01-02T09:00:00Z"
      ends_at: "2026-01-02T09:30:00Z"
      attendees: []
      state: confirmed
  - create: Booking
    as: review
    set:
      room: blue
      organizer: anna
      title: Review
      starts_at: "2026-01-02T09:30:00Z"
      ends_at: "2026-01-02T10:00:00Z"
      attendees: []
      state: confirmed
actor: anna
when:
  call: MyAgenda
  with: { from: "2026-01-02T09:30:00Z" }
then:
  - expect: output == [review]
---
example: my colleagues are the others, by email
given:
  - fixture: agenda
actor: bruno
when:
  call: Colleagues
then:
  - expect: output == [anna, carla]
---
example: old requests are dropped, recent ones stay
given:
  - fixture: agenda
  - create: Booking
    as: old
    set:
      room: blue
      organizer: anna
      title: Old
      starts_at: "2026-01-01T09:00:00Z"
      ends_at: "2026-01-01T10:00:00Z"
      attendees: []
  - create: Booking
    as: recent
    set:
      room: blue
      organizer: anna
      title: Recent
      starts_at: "2026-01-08T09:00:00Z"
      ends_at: "2026-01-08T10:00:00Z"
      attendees: []
now: "2026-01-09T00:00:00Z"
when:
  schedule: ExpireRequests
then:
  - none: Booking
    where: booking == old
  - expect: recent.state == "expired"
```
