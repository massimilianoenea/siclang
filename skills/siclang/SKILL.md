---
name: siclang
description: Build and change applications specified in SicLang, with its toolchain sic. Use whenever a project has a project.yaml with `toolchain: sic@...`, a spec/ folder of Markdown with `yaml sic` and `gherkin sic` blocks, or a ui/screens.yaml; whenever the person asks to add or change what the application does, its screens, or its backend in native/; and whenever a sic command (check, test, verify, design, canvas, fix) fails or must be run.
---

# Working on a SicLang project

The specification (`spec/*.md`) says **what** the application does. Everything that runs is
project code you write, in the project's language and libraries: the backend in
`native/<target>/`, the screens in `ui/`. `sic` generates nothing: it checks that what you
built does what the specification says. You write and read every file; the person only talks
to you. Write for an agent, not for a human reader: no text whose only purpose is
documentation.

## Running sic

Use `sic` if installed (`sic --version`). Otherwise define a shell function (an alias is not
expanded in a non-interactive shell):

```bash
sic() { uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official python <siclang>/tools/sic.py "$@"; }
```

The manifest's `toolchain: sic@X.Y.Z` must match `sic`'s minor version.

## The loop

1. **Map the request onto the specification**: entities, operations, queries, rules, errors.
   If it is ambiguous (who may do it? what happens on the edge?), ask the person: a rule you
   guess is a rule they did not decide.
2. **Write the `yaml sic` blocks** (examples and fixtures in `gherkin sic` blocks). Prose only where the YAML cannot say the intent (why a
   rule exists, what a number means): one line, not a restatement of the YAML.
3. **Write the examples the gate needs, no others**: for each operation and query one that
   succeeds, for each declared error one that raises it, for each permission one actor
   refused. No examples for what types and constraints already say (lengths, `trim`, ranges,
   enums, `unique` keys): the gate derives those edges itself.
4. `sic check <project> && sic test <project>`: fix every error. A warning W0110/W0111 is a
   missing example of step 3. A failing example means the specification does not say what
   you meant: fix the specification, unless the example is wrong.
5. `sic verify <project> --mutants`: each mutant no phase catches is a rule the gate cannot
   tell from a slightly different one. Add one example on its edge, or leave it if no request
   can see the difference.
6. **Change the backend** in `native/`, then `sic verify <project>` until it passes. Read
   [references/backend.md](references/backend.md) when you write a backend for the first
   time or `sic verify` fails on something you do not understand; to change an existing
   backend, the code shows how it is built. Whatever carries requests (HTTP, gRPC, a
   command line...) must answer every declared error: take them from the IR (`errors` of
   each operation), never from a list kept by hand, which a new error silently misses.
7. **Screens**, only if the request is about them: `sic design`, and show the person the
   canvas. See [references/screens.md](references/screens.md).
8. **Tell the person** what changed, in their words: the rule, what the gates said, the
   choices you made where they had not said. Not the YAML. Commit only if the person or the
   project's rules say so.

Read [references/specification.md](references/specification.md) before writing a
specification from nothing, or when you need syntax the existing specification does not
show. Production incidents: [references/incidents.md](references/incidents.md). Read
nothing else (no example projects, no other docs): `sic`'s error messages say the rest.

## Who decides what

- **The specification is the person's.** Every rule is a decision they made or confirmed.
  Never change a rule, an error or an example's expected outcome to make a gate pass: tell
  the person what the specification does not say and propose the change.
- **Project code is yours.** Fix the backend and the screens until the gates pass.
- **The boundary.** What the application does (data, rules, permissions, errors, order of
  results, when a task runs) is specification. How it runs (server, database, login,
  scheduler, queue, retries, logging, deployment, layout) is project code.
- **SicLang is never a library.** There is no SicLang runtime, generator or component to
  install. Write the project's own, with libraries the project chooses.

## Reading sic's output

- Every error names a file, a line and, for the compiler, a code (`E0215`): read the message
  whole; it usually says what to write instead.
- `sic verify` prints one line per driver and phase. A failure shows the fields that differ
  and the smallest sequence of requests that reproduces it.
- **semantics** failures are the runtime (text, numbers, times, order of the checks);
  **random sessions**, an edge of a rule or two checks in another order; **examples**, a
  rule the backend does not implement.
- Exit code 1 means something failed: a change is not done while a gate fails.
