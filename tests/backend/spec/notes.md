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

```gherkin sic
Feature: Notes

  @fixture
  Scenario: desk
    Given this User exists:
      | as   | email            |
      | anna | anna@example.com |
    And this Note exists:
      | as   | owner | title | body        |
      | milk | anna  | milk  | "any brand" |

  Scenario: adding a note already there counts one more copy
    Given the fixture desk
    And I am anna
    When I call AddNote with { title: Milk }
    Then milk.copies == 2
    And milk.body == "any brand"

  Scenario: a body given with a note already there replaces its body
    Given the fixture desk
    And I am anna
    When I call AddNote with { title: milk, body: lactose-free }
    Then milk.copies == 2
    And milk.body == "lactose-free"

  Scenario: an archived note cannot be renamed
    Given the fixture desk
    And this Note exists:
      | as  | owner | title | state    |
      | old | anna  | old   | archived |
    And I am anna
    When I call RenameNote with { note: old, title: new }
    Then it fails with archived_note

  Scenario: only the owner renames a note
    Given the fixture desk
    And this User exists:
      | as  | email           |
      | eve | eve@example.com |
    And I am eve
    When I call RenameNote with { note: milk, title: mine }
    Then it fails with forbidden

  Scenario: a note is archived once
    Given the fixture desk
    And this Note exists:
      | as  | owner | title | state    |
      | old | anna  | old   | archived |
    And I am anna
    When I call ArchiveNote with { note: old }
    Then it fails with invalid_transition

  Scenario: the most copied first, then by title
    Given the fixture desk
    And these Note exist:
      | as     | owner | title  | copies |
      | bread  | anna  | bread  | 3      |
      | apples | anna  | apples |        |
    When I call ByCopies with { notes: [milk, bread, apples] }
    Then output == [bread, apples, milk]

  Scenario: my notes, the most copied first
    Given the fixture desk
    And this Note exists:
      | as    | owner | title | copies |
      | bread | anna  | bread | 3      |
    And I am anna
    When I call MyNotes
    Then output == [bread, milk]
```
