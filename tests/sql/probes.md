# Sonde SQL

Letture che `tests/check_sql.py` e `tests/check_drizzle.py` aggiungono all'esempio della
lista della spesa per confrontare `postgres@0.1` (in SQL e con Drizzle) con l'interprete,
su dati casuali. Ognuna prova una forma di `where` o di `order_by` che gli esempi non
toccano.

```yaml sic
module: Probes
uses: [Lists, Households]
```

Una nota può riferirsi a un prodotto; se il prodotto viene cancellato, la nota resta
senza: è l'unico `on_delete: clear` del progetto, che le cancellazioni di
`check_drizzle.py` mettono alla prova.

```yaml sic
entity: Note
fields:
  item: { type: Item?, on_delete: clear }
  body: Text
  pinned: Boolean
  mood: Mood?
  due: Date?
  remark: Text?
---
type: Mood
values: [calm, busy]
```

Le operazioni qui sotto provano nei due target costrutti che il controllo accetta e che il
pack Rust non compilava: un elemento di una lettura `all`, un enum calcolato, un
enum opzionale nel `where`, e negli esempi un testo, una data e un enum opzionali
confrontati con un valore.

```yaml sic
operation: ProbeMark
input:
  note: Note
  busy: Boolean
  due: Date?
allow: authenticated
steps:
  - update: input.note
    set:
      mood: "input.busy ? \"busy\" : \"calm\""
      remark: input.note.body + "!"
      due: input.due
---
operation: ProbeFirst
output: Text
allow: authenticated
steps:
  - let: latest
    all: Note
    order_by: [{ desc: note.body }]
  - require: size(latest) > 0
    else: no_notes
  - return: latest[0].body
---
operation: ProbeDue
input:
  note: Note
  day: Date
allow: authenticated
steps:
  - require: input.day >= date(now) && input.day > date("2026-01-01")
    else: past_day
  - update: input.note
    set: { due: input.day }
---
query: ProbeToday
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      where: has(item.bought_at) && date(item.bought_at) == date(now)
      order_by: [item.name, item.quantity]
---
query: ProbeMood
output: list<Note>
allow: authenticated
steps:
  - return:
      all: Note
      where: note.mood == "busy"
      order_by: [note.body]
---
example: a busy note keeps its day and gets a remark
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Note
    as: n
    set: { body: spesa, pinned: false }
actor: anna
when:
  call: ProbeMark
  with: { note: n, busy: true, due: 2026-12-05 }
then:
  - expect: n.mood == "busy"
  - expect: n.remark == "spesa!"
  - expect: n.due == "2026-12-05"
---
example: today is the project's day, not UTC's
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Note
    as: n
    set: { body: spesa, pinned: false }
actor: anna
now: 2026-12-04T23:30:00Z
when:
  call: ProbeDue
  with: { note: n, day: 2026-12-04 }
then:
  error: past_day
---
example: a note is due today in Rome
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Note
    as: n
    set: { body: spesa, pinned: false }
actor: anna
now: 2026-12-04T23:30:00Z
when:
  call: ProbeDue
  with: { note: n, day: 2026-12-05 }
then:
  - expect: n.due == date("2026-12-05")
---
example: the first note in reverse order of body
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Note
    as: a
    set: { body: alfa, pinned: false }
  - create: Note
    as: b
    set: { body: beta, pinned: true }
actor: anna
when:
  call: ProbeFirst
then:
  - expect: output == "beta"
---
example: without notes there is no first one
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
actor: anna
when:
  call: ProbeFirst
then:
  error: no_notes
---
example: the busy notes
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Note
    as: a
    set: { body: alfa, pinned: false, mood: busy }
  - create: Note
    as: b
    set: { body: beta, pinned: false }
actor: anna
when:
  call: ProbeMood
then:
  - expect: same_elements(output, [a])
```

```yaml sic
query: ProbeOr
input:
  min: Integer
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      where: item.state == "bought" || item.quantity > input.min
      order_by: [{ desc: item.quantity }, item.name]
---
query: ProbeStruct
input:
  shelf: Integer
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      where: >-
        has(item.location)
        && item.location.aisle % 2 == 1
        && item.location.shelf >= input.shelf
      order_by: [{ desc: item.bought_at }]
---
query: ProbeRule
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      where: is_member(item.list.household)
      order_by: [item.state, item.name]
---
query: ProbeText
input:
  name: ItemName
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      where: item.name < input.name || item.name == input.name
      order_by: [{ desc: item.name }, item.bought_at]
---
query: ProbeTime
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      where: has(item.bought_at) && item.bought_at + days(1) > now
---
query: ProbeStructEquality
input:
  location: ShelfLocation?
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      where: item.location == input.location
---
query: ProbeMembers
input:
  user: User
output: list<ShoppingList>
allow: authenticated
steps:
  - return:
      all: ShoppingList
      as: list
      where: input.user in list.household.members
      order_by: [list.name]
---
query: ProbeMacro
input:
  user: User
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      where: >-
        item.quantity > 1
        && item.list.household.members.exists(m, m == input.user)
---
query: ProbeGuardedParameter
input:
  other: ShoppingList?
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      where: input.other == null || item.list.household == input.other.household
---
query: ProbeFlipped
input:
  min: Integer
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      where: input.min <= item.quantity && 2 != item.quantity
---
query: ProbeShift
input:
  min: Integer
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      where: >-
        has(item.bought_at)
        && item.bought_at - hours(input.min) > now - days(2)
        && now - item.bought_at > hours(input.min)
      order_by: [item.bought_at]
---
example: hours longer than any span of time are not an input
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Household
    as: casa
    set: { name: Casa, members: [anna] }
  - create: ShoppingList
    as: spesa
    set: { name: Spesa, household: casa }
  - create: Item
    as: tea
    set: { list: spesa, name: tea, state: bought, bought_at: "2026-12-01T10:00:00Z" }
actor: anna
now: "2026-12-02T10:00:00Z"
when:
  call: ProbeShift
  with: { min: 100000000 }
then:
  error: invalid_input
---
example: an instant past the year 9999 is not an input
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Household
    as: casa
    set: { name: Casa, members: [anna] }
  - create: ShoppingList
    as: spesa
    set: { name: Spesa, household: casa }
  - create: Item
    as: tea
    set: { list: spesa, name: tea, state: bought, bought_at: "2026-12-01T10:00:00Z" }
actor: anna
now: "2026-12-02T10:00:00Z"
when:
  call: ProbeShift
  with: { min: -87000000 }
then:
  error: invalid_input
---
example: an hour ago the tea was bought within two days
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Household
    as: casa
    set: { name: Casa, members: [anna] }
  - create: ShoppingList
    as: spesa
    set: { name: Spesa, household: casa }
  - create: Item
    as: tea
    set: { list: spesa, name: tea, state: bought, bought_at: "2026-12-01T10:00:00Z" }
actor: anna
now: "2026-12-02T10:00:00Z"
when:
  call: ProbeShift
  with: { min: 1 }
then:
  - expect: output == [tea]
---
query: ProbeBoolean
output: list<Note>
allow: authenticated
steps:
  - return:
      all: Note
      where: note.pinned
      order_by: [note.body]
---
query: ProbeHasEquality
output: list<Note>
allow: authenticated
steps:
  - return:
      all: Note
      where: note.pinned == has(note.item)
      order_by: [note.body]
---
query: ProbeTextHas
input:
  name: ItemName
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      where: >-
        (item.name.startsWith(input.name) || item.name.contains("IL") || item.name.endsWith("S")
         || item.list.name.startsWith("spe")) && !input.name.endsWith("zz")
      order_by: [item.name, item.quantity]
```

Chi chiama ha un profilo (D39): `me.level` legge il suo, nei permessi, nei passi e nelle
letture. Senza profilo la risposta è `forbidden`.

```yaml sic
entity: Profile
fields:
  user: { type: User, on_delete: cascade }
  level: Level
  nickname: Text?
unique:
  - fields: [user]
me: user
---
type: Level
values: [member, admin]
---
operation: ProbePeers
output: list<Profile>
allow: me.level == "admin" || me.email.endsWith("@admin.example")
steps:
  - require: "!has(me.nickname) || me.nickname != \"ghost\""
    else: ghost
  - return:
      all: Profile
      where: profile.level == me.level
      order_by: [profile.nickname]
---
example: an admin sees the admins
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: User
    as: bea
    set: { email: bea@example.com }
  - create: Profile
    as: pa
    set: { user: anna, level: admin, nickname: anna }
  - create: Profile
    as: pb
    set: { user: bea, level: member }
actor: anna
when:
  call: ProbePeers
then:
  - expect: same_elements(output, [pa])
---
example: a member is not an admin
given:
  - create: User
    as: bea
    set: { email: bea@example.com }
  - create: Profile
    as: pb
    set: { user: bea, level: member }
actor: bea
when:
  call: ProbePeers
then:
  error: forbidden
---
example: without a profile the caller is nobody here
given:
  - create: User
    as: carlo
    set: { email: carlo@admin.example }
actor: carlo
when:
  call: ProbePeers
then:
  error: forbidden
```

Un sussurro non si collega a chi lo scrive né all'ordine in cui è arrivato (D40): i suoi
id non seguono quell'ordine, e `sic verify` lo controlla sulle sessioni casuali.

```yaml sic
entity: Whisper
fields:
  body: Text
unlinkable: true
---
operation: ProbeWhisper
input:
  body: Text
output: Whisper
allow: authenticated
steps:
  - create: Whisper
    as: w
    set: { body: input.body }
  - return: w
---
query: ProbeWhispers
output: list<Whisper>
allow: authenticated
steps:
  - return:
      all: Whisper
---
example: whispers are kept, not their order
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Whisper
    as: a
    set: { body: alfa }
  - create: Whisper
    as: b
    set: { body: beta }
actor: anna
when:
  call: ProbeWhispers
then:
  - expect: same_elements(output, [a, b])
---
example: an item written with an accented capital is the same item
given:
  - fixture: home_list
  - create: Item
    as: apples
    set: { list: groceries, name: Äpfel, quantity: 1 }
actor: anna
when:
  call: AddItem
  with: { list: groceries, name: äpfel, quantity: 2 }
then:
  - expect: apples.quantity == 3
  - count: Item
    where: item.list == groceries
    equals: 1
```
