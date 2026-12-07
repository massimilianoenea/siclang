# Writing the specification

Full reference: the syntax page of the site (`docs/syntax.md` in the siclang repository).

## Files

- `spec/*.md`: Markdown. The prose is documentation in the manifest's `docs_language`; the
  compiler reads only the blocks fenced ```yaml sic. Each file starts with its one `module`
  block, and lists in `uses` every module whose names it uses (imports are not transitive).
- Inside a block `---` separates declarations. The first key gives the kind and the name:
  `entity: Booking`, `operation: RequestBooking`.
- Names: PascalCase for types, entities, operations, queries, events, modules; snake_case for
  fields, states, rules, errors, fixtures; an example's name is a sentence.

## Prose first

Write the sentence the person would say, then the block that formalizes it, right below.
Every rule in a block has a sentence above it. The prose is what the person reviews and what
others read as documentation: keep it true when the block changes.

## YAML traps

- Quote times and instants: `at: "03:00"`, `now: "2026-12-09T03:00:00Z"`.
- Never bare `yes`, `no`, `on`, `off`.
- An expression that starts with `!` goes in quotes: `"!(x in y)"`.
- Long expressions, or ones with `? :`, go on several lines with `>-`.
- A comma in an unquoted flow value splits it (`{ name: Rossi, Mario }` is E0001): quote it.
- No anchors, aliases or tags.

## Operations

- Every operation and query declares `allow` (`anyone`, `authenticated`, or an expression).
  Nothing is implicit: standard operations are declared with `crud`, cascading deletes with
  `on_delete`.
- Steps run in order, and **the order is part of the behavior**: when a request breaks two
  `require`s, the first one's error is the answer. Put the checks in the order the person
  would expect the error ("the room is out of service" before "the room is busy"), and say
  it in the prose when it matters.
- `require: cond` + `else: error_name` declares an error. Name it for the person
  (`room_busy`, `already_started`), and give each one an example.
- `one` needs a `unique` constraint that guarantees a single record (E0215); a value that may
  be missing needs `has()` or `!= null` before use (E0221).
- `me` is the caller and `now` the time of the call: inputs, never hidden reads.
- Reads: `- let: x` with `one:`, `all:`, `count:` or `exists:` and an entity, plus `where:`;
  inside `where` the record is the entity's name in snake_case (`booking.organizer == me`).
  The reads table of the syntax page has every form.
- A `query` cannot write. An `all` read without `order_by` is a set: if the order matters to
  the person, write `order_by`, with a tie-break.

## Logic

A `logic` is the only part described by `requires` and `guarantees` instead of steps: you
write its code in the backend. The compiler tries small inputs: E0412 means the guarantees
admit more than one result (add a tie-break guarantee), E0413 that they admit none. Keep
`same_elements(output, ...)` so it can be tested (W0414).

## Examples

```yaml sic
example: a room too small for the attendees cannot be requested
given:
  - fixture: office
actor: anna
now: "2026-03-02T09:00:00Z"
when:
  call: RequestBooking
  with: { room: small_room, title: Review, starts_at: "2026-03-02T10:00:00Z", ends_at: "2026-03-02T11:00:00Z", attendees: [bruno, carla] }
then: { error: room_too_small }
```

- `given` creates the records (or uses a `fixture`), `actor` fixes `me`, `now` the time
  (`2026-01-01T00:00:00Z` when the example sets none: set it whenever the rule reads time),
  `when` makes one call (or `schedule`), `then` is an error or checks: `expect`, `count` +
  `equals`, `exists`, `none`.
- For each rule: one example where it holds, one where it fails, and the edge (equal to the
  limit). For each permission: the actor allowed and one not allowed.
- An example that differs from another in a value says only that: `like: <the other's name>`
  and `with: { by: 3 hours }` (the inputs that change), plus `then` if it changes.
- An example that fails on `sic test` is the specification disagreeing with itself or with
  you: understand which before changing anything.
- `sic verify <project> --mutants` lists the rules the gate cannot tell apart from a
  slightly different one (with their lines): each needs an example on its edge, or is a
  change no request can see.
- An example printed by `sic verify` or `sic fix` can be pasted into the specification: give
  it a sentence as a name and keep it; every failure found becomes an example.

## Warnings are missing examples

- W0110: an operation or query no example calls.
- W0111: a declared error no example expects.
- W0108: an optional field nothing assigns (a forgotten step, or a field to remove).
