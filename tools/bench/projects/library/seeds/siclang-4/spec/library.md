```yaml sic
module: Library
```

Registration creates the `User` in the transport (login); the operation adds the profile.

```yaml sic
type: PersonName
base: Text
length: 1..60
trim: true
---
type: ItemTitle
base: Text
length: 1..100
trim: true
case: insensitive
---
type: Role
values: [member, librarian]
---
entity: Person
fields:
  user: { type: User, on_delete: cascade }
  name: PersonName
  role: Role
unique:
  - fields: [user]
me: user
---
entity: Item
fields:
  title: ItemTitle
  available: { type: Boolean, default: true }
---
entity: Loan
fields:
  item: { type: Item, on_delete: restrict }
  borrower: { type: User, on_delete: cascade }
  borrowed_at: Timestamp
  due_at: Timestamp
  returned_at: Timestamp?
states:
  values: [open, closed]
  initial: open
  transitions:
    give_back: { from: open, to: closed, set: { returned_at: now } }
---
operation: Register
input:
  name: PersonName
  role: Role
output: Person
allow: authenticated
steps:
  - create: Person
    as: person
    set: { user: me, name: input.name, role: input.role }
  - return: person
---
operation: AddItem
input:
  title: ItemTitle
output: Item
allow: me.role == "librarian"
steps:
  - create: Item
    as: item
    set: { title: input.title }
  - return: item
---
query: ListItems
output: list<Item>
allow: authenticated
steps:
  - return:
      all: Item
      order_by: [item.title]
---
operation: Borrow
input:
  item: Item
output: Loan
allow: authenticated
steps:
  - let: taken
    exists: Loan
    where: loan.item == input.item && loan.state == "open"
  - require: "!taken"
    else: item_on_loan
  - let: overdue
    exists: Loan
    where: loan.borrower == me && loan.state == "open" && loan.due_at < now
  - require: "!overdue"
    else: has_overdue
  - let: held
    count: Loan
    where: loan.borrower == me && loan.state == "open"
  - require: 'held < (me.role == "librarian" ? 10 : 3)'
    else: too_many_loans
  - create: Loan
    as: loan
    set: { item: input.item, borrower: me, borrowed_at: now, due_at: now + days(14) }
  - update: input.item
    set: { available: false }
  - return: loan
---
operation: Return
input:
  loan: Loan
output: Loan
allow: input.loan.borrower == me || me.role == "librarian"
steps:
  - require: input.loan.state == "open"
    else: already_returned
  - apply: give_back
    to: input.loan
  - update: input.loan.item
    set: { available: true }
  - return: input.loan
---
query: MyLoans
output: list<Loan>
allow: authenticated
steps:
  - return:
      all: Loan
      where: loan.borrower == me && loan.state == "open"
      order_by: [loan.borrowed_at]
---
query: AllLoans
output: list<Loan>
allow: me.role == "librarian"
steps:
  - return:
      all: Loan
      where: loan.state == "open"
      order_by: [loan.borrowed_at]
```

```gherkin sic
Feature: Library

  @fixture
  Scenario: shop
    Given these User exist:
      | as     | email     |
      | ana_u  | ana@x.com |
      | bob_u  | bob@x.com |
      | newbie | new@x.com |
    And these Person exist:
      | as  | user  | name | role      |
      | ana | ana_u | Ana  | librarian |
      | bob | bob_u | Bob  | member    |
    And these Item exist:
      | as    | title | available |
      | drill | Drill |           |
      | saw   | saw   |           |
      | game  | Game  |           |
      | book  | Book  |           |
      | lent  | Lent  | false     |
    And this Loan exists:
      | as  | item | borrower | borrowed_at          | due_at               |
      | old | lent | ana_u    | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
```

```gherkin sic
Feature: library

  Scenario: a new person registers
    Given the fixture shop
    And I am newbie
    When I call Register with { name: Neo, role: member }
    Then output.name == "Neo"

  Scenario: a librarian adds an item
    Given the fixture shop
    And I am ana_u
    When I call AddItem with { title: Hammer }
    Then there are 1 Item where item.title == "Hammer"

  Scenario: a member cannot add an item
    Given the fixture shop
    And I am bob_u
    When I call AddItem with { title: Hammer }
    Then it fails with forbidden

  Scenario: items are listed by title
    Given the fixture shop
    And I am bob_u
    When I call ListItems with { }
    Then output.map(i, i.title) == ["Book", "Drill", "Game", "Lent", "saw"]

  Scenario: an item is borrowed
    Given the fixture shop
    And I am bob_u
    When I call Borrow with { item: drill }
    Then there are 1 Loan where loan.item == drill && loan.state == "open"
    And a Item exists where item.title == "Drill" && !item.available

  Scenario: an item on loan cannot be borrowed
    Given the fixture shop
    And I am bob_u
    When I call Borrow with { item: lent }
    Then it fails with item_on_loan

  Scenario: a fourth loan is refused
    Given the fixture shop
    And I am bob_u
    And these Loan exist:
      | as | item | borrower | borrowed_at | due_at |
      | l1 | drill | bob_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
      | l2 | saw | bob_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
      | l3 | game | bob_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
    When I call Borrow with { item: book }
    Then it fails with too_many_loans

  Scenario: a librarian may hold more than three loans
    Given the fixture shop
    And I am ana_u
    And it is 2026-03-02T09:00:00Z
    And these Loan exist:
      | as | item | borrower | borrowed_at | due_at |
      | l1 | drill | ana_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
      | l2 | saw | ana_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
      | l3 | game | ana_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
    When I call Borrow with { item: book }
    Then there are 1 Loan where loan.item == book

  Scenario: a librarian is refused an eleventh loan
    Given the fixture shop
    And I am ana_u
    And it is 2026-03-02T09:00:00Z
    And these Item exist:
      | as | title |
      | i1 | One |
      | i2 | Two |
      | i3 | Three |
      | i4 | Four |
      | i5 | Five |
      | i6 | Six |
    And these Loan exist:
      | as | item | borrower | borrowed_at | due_at |
      | l1 | drill | ana_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
      | l2 | saw | ana_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
      | l3 | game | ana_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
      | l4 | i1 | ana_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
      | l5 | i2 | ana_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
      | l6 | i3 | ana_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
      | l7 | i4 | ana_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
      | l8 | i5 | ana_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
      | l9 | i6 | ana_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
    When I call Borrow with { item: book }
    Then it fails with too_many_loans

  Scenario: a loan is due 14 days after it was borrowed
    Given the fixture shop
    And I am bob_u
    And it is 2026-03-02T09:00:00Z
    When I call Borrow with { item: drill }
    Then output.due_at == now + days(14)

  Scenario: a loan due right now is not overdue
    Given the fixture shop
    And I am bob_u
    And it is 2026-03-15T09:00:00Z
    And this Loan exists:
      | as | item | borrower | borrowed_at | due_at |
      | l1 | saw | bob_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
    When I call Borrow with { item: drill }
    Then there are 1 Loan where loan.item == drill

  Scenario: a loan overdue by one millisecond blocks borrowing
    Given the fixture shop
    And I am bob_u
    And it is 2026-03-15T09:00:00Z
    And this Loan exists:
      | as | item | borrower | borrowed_at | due_at |
      | l1 | saw | bob_u | 2026-03-01T09:00:00Z | 2026-03-15T08:59:59.999Z |
    When I call Borrow with { item: drill }
    Then it fails with has_overdue

  Scenario: has_overdue wins over too_many_loans
    Given the fixture shop
    And I am bob_u
    And it is 2026-03-15T09:00:00Z
    And these Loan exist:
      | as | item | borrower | borrowed_at | due_at |
      | l1 | saw | bob_u | 2026-03-01T09:00:00Z | 2026-03-14T09:00:00Z |
      | l2 | game | bob_u | 2026-03-14T09:00:00Z | 2026-03-28T09:00:00Z |
      | l3 | lent | bob_u | 2026-03-14T09:00:00Z | 2026-03-28T09:00:00Z |
    When I call Borrow with { item: book }
    Then it fails with has_overdue

  Scenario: the borrower returns an item
    Given the fixture shop
    And I am ana_u
    When I call Return with { loan: old }
    Then output.returned_at == now
    And a Item exists where item.title == "Lent" && item.available

  Scenario: someone else cannot return it
    Given the fixture shop
    And I am bob_u
    When I call Return with { loan: old }
    Then it fails with forbidden

  Scenario: a returned loan cannot be returned again
    Given the fixture shop
    And I am bob_u
    And this Loan exists:
      | as | item | borrower | borrowed_at | due_at | returned_at | state |
      | done | drill | bob_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z | 2026-03-02T09:00:00Z | closed |
    When I call Return with { loan: done }
    Then it fails with already_returned

  Scenario: my open loans, oldest first
    Given the fixture shop
    And I am bob_u
    And these Loan exist:
      | as | item | borrower | borrowed_at | due_at | state |
      | l2 | saw | bob_u | 2026-03-03T09:00:00Z | 2026-03-15T09:00:00Z | open |
      | l1 | drill | bob_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z | open |
    And this Loan exists:
      | as | item | borrower | borrowed_at | due_at | returned_at | state |
      | l0 | game | bob_u | 2026-02-01T09:00:00Z | 2026-03-15T09:00:00Z | 2026-02-02T09:00:00Z | closed |
    When I call MyLoans with { }
    Then output.map(l, l.item) == [drill, saw]
```

```gherkin sic
Feature: librarians

  Scenario: a librarian sees every open loan, oldest first
    Given the fixture shop
    And I am ana_u
    And these Loan exist:
      | as | item | borrower | borrowed_at | due_at | state |
      | l2 | saw | bob_u | 2026-03-03T09:00:00Z | 2026-03-17T09:00:00Z | open |
      | l1 | drill | bob_u | 2026-03-02T09:00:00Z | 2026-03-16T09:00:00Z | open |
    And this Loan exists:
      | as | item | borrower | borrowed_at | due_at | returned_at | state |
      | l0 | game | bob_u | 2026-02-01T09:00:00Z | 2026-03-15T09:00:00Z | 2026-02-02T09:00:00Z | closed |
    When I call AllLoans with { }
    Then output.map(l, l.item) == [lent, drill, saw]

  Scenario: a member cannot list all loans
    Given the fixture shop
    And I am bob_u
    When I call AllLoans with { }
    Then it fails with forbidden

  Scenario: a librarian returns someone else's loan
    Given the fixture shop
    And I am ana_u
    And this Loan exists:
      | as | item | borrower | borrowed_at | due_at |
      | bl | drill | bob_u | 2026-03-01T09:00:00Z | 2026-03-15T09:00:00Z |
    When I call Return with { loan: bl }
    Then output.returned_at == now
```
