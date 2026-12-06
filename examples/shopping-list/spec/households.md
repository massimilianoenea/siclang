# Households

A household is a group of people who share the same shopping lists. Whoever creates
a household becomes its first member and can invite other people by their email.

```yaml sic
module: Households
```

## The household

```yaml sic
entity: Household
fields:
  name: { type: Text, length: 1..60 }
  members: many<User>
---
rule: is_member
params:
  household: Household
expr: me in household.members
```

`is_member` is the rule almost every permission of the application rests on: someone
who is not in the household sees nothing and changes nothing.

## Creating a household

```yaml sic
operation: CreateHousehold
input:
  name: { type: Text, length: 1..60 }
output: Household
allow: authenticated
steps:
  - create: Household
    as: household
    set:
      name: input.name
      members: [me]
  - return: household
```

## Inviting a member

You invite a person who already has an account. The same person cannot be invited
twice.

```yaml sic
operation: InviteMember
input:
  household: Household
  email: Email
allow: is_member(input.household)
steps:
  - let: user
    one: User
    where: user.email == input.email
  - require: user != null
    else: unknown_user
  - require: "!(user in input.household.members)"
    else: already_member
  - update: input.household
    set:
      members: input.household.members + [user]
```

## Examples

```yaml sic
example: a new household has its creator as the only member
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
actor: anna
when:
  call: CreateHousehold
  with: { name: Home }
then:
  - expect: same_elements(output.members, [anna])
---
example: only members can invite
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: User
    as: eve
    set: { email: eve@example.com }
  - create: Household
    as: home
    set: { name: Home, members: [anna] }
actor: eve
when:
  call: InviteMember
  with: { household: home, email: eve@example.com }
then:
  error: forbidden
---
example: inviting an existing member is refused
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Household
    as: home
    set: { name: Home, members: [anna] }
actor: anna
when:
  call: InviteMember
  with: { household: home, email: anna@example.com }
then:
  error: already_member
```

Only people who already have an account can be invited: an address nobody uses does
not get in.

```yaml sic
example: only people with an account can be invited
given:
  - create: User
    as: anna
    set: { email: anna@example.com }
  - create: Household
    as: home
    set: { name: Home, members: [anna] }
actor: anna
when:
  call: InviteMember
  with: { household: home, email: nobody@example.com }
then:
  error: unknown_user
```
