# Notes

A small specification for `tests/check_backend.py`: `sic verify` on a project whose
backend is declared in project.yaml. Each person keeps notes with a title; adding a note
that is already there counts one more copy of it.

```yaml sic
module: Notes
```

## The note

```yaml sic
type: Title
base: Text
length: 1..40
trim: true
case: insensitive
---
type: Body
base: Text
length: 1..200
---
entity: Note
fields:
  owner: User
  title: Title
  body: Body?
  copies: { type: Integer, min: 1, default: 1 }
states:
  values: [open, archived]
  initial: open
  transitions:
    archive:
      from: open
      to: archived
unique:
  - fields: [owner, title]
---
rule: owns
params:
  note: Note
expr: me == note.owner
```

## Adding a note

A note already there gets one more copy. A body given with it replaces the body it had;
without a body, it keeps the one it had.

```yaml sic
operation: AddNote
input:
  title: Title
  body: Body?
output: Note
allow: authenticated
steps:
  - let: existing
    one: Note
    where: note.owner == me && note.title == input.title
  - if: existing != null
    then:
      - update: existing
        set:
          copies: existing.copies + 1
      - if: has(input.body)
        then:
          - update: existing
            set:
              body: input.body
      - return: existing
    else:
      - create: Note
        as: added
        set:
          owner: me
          title: input.title
          body: input.body
      - return: added
---
operation: RenameNote
input:
  note: Note
  title: Title
allow: owns(input.note)
steps:
  - require: input.note.state == "open"
    else: archived_note
  - update: input.note
    set:
      title: input.title
---
operation: ArchiveNote
input:
  note: Note
allow: owns(input.note)
steps:
  - apply: archive
    to: input.note
```

## The order of my notes

The most copied first; with as many copies, by title.

```yaml sic
logic: ByCopies
input:
  notes: list<Note>
output: list<Note>
requires:
  distinct_titles: all_distinct(input.notes.map(n, n.title))
guarantees:
  same_notes: same_elements(output, input.notes)
  most_copied_first: consecutive(output).all(p, p.a.copies >= p.b.copies)
  tie_break: consecutive(output).all(p, p.a.copies != p.b.copies || p.a.title <= p.b.title)
---
query: MyNotes
output: list<Note>
allow: authenticated
steps:
  - let: mine
    all: Note
    where: note.owner == me
    order_by: [note.title]
  - return: ByCopies(mine)
```

## Examples

```yaml sic
fixture: desk
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Note
    as: milk
    set: { owner: anna, title: milk, body: any brand }
---
example: adding a note already there counts one more copy
given:
  - fixture: desk
actor: anna
when:
  call: AddNote
  with: { title: Milk }
then:
  - expect: milk.copies == 2
  - expect: milk.body == "any brand"
---
example: a body given with a note already there replaces its body
given:
  - fixture: desk
actor: anna
when:
  call: AddNote
  with: { title: milk, body: lactose-free }
then:
  - expect: milk.copies == 2
  - expect: milk.body == "lactose-free"
---
example: an archived note cannot be renamed
given:
  - fixture: desk
  - create: Note
    as: old
    set: { owner: anna, title: old, state: archived }
actor: anna
when:
  call: RenameNote
  with: { note: old, title: new }
then:
  error: archived_note
---
example: only the owner renames a note
given:
  - fixture: desk
  - create: User
    as: eve
    set: { email: eve@example.com }
actor: eve
when:
  call: RenameNote
  with: { note: milk, title: mine }
then:
  error: forbidden
---
example: a note is archived once
given:
  - fixture: desk
  - create: Note
    as: old
    set: { owner: anna, title: old, state: archived }
actor: anna
when:
  call: ArchiveNote
  with: { note: old }
then:
  error: invalid_transition
---
example: the most copied first, then by title
given:
  - fixture: desk
  - create: Note
    as: bread
    set: { owner: anna, title: bread, copies: 3 }
  - create: Note
    as: apples
    set: { owner: anna, title: apples }
when:
  call: ByCopies
  with: { notes: [milk, bread, apples] }
then:
  - expect: output == [bread, apples, milk]
---
example: my notes, the most copied first
given:
  - fixture: desk
  - create: Note
    as: bread
    set: { owner: anna, title: bread, copies: 3 }
actor: anna
when:
  call: MyNotes
  with: {}
then:
  - expect: output == [bread, milk]
```
