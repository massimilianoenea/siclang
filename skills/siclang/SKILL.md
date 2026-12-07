---
name: siclang
description: Build and change applications specified in SicLang, with its toolchain sic. Use whenever a project has a project.yaml with `toolchain: sic@...`, a spec/ folder of Markdown with ```yaml sic blocks, or a ui/screens.yaml; whenever the person asks to add or change what the application does, its screens, or its backend in native/; and whenever a sic command (check, test, verify, design, canvas, fix) fails or must be run.
---

# Working on a SicLang project

SicLang is a specification language. The specification (`spec/*.md`) says **what** the
application does; everything that makes it run is project code you write, in the language and
with the libraries the project chose: the backend in `native/<target>/`, the screens in `ui/`.
`sic` never generates or edits project code: it checks that what you built does what the
specification says.

The person never edits files. They talk to you in their own words, and look at the screens in
the canvas. You write the specification, the backend and the screens, and you show them what
changed in their terms.

## Running sic

Use `sic` if it is installed (`sic --version`). Otherwise, from a clone of the siclang
repository, define a shell function (an alias is not expanded in a non-interactive shell, nor
is a command kept in a variable):

```bash
sic() { uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python <siclang>/tools/sic.py "$@"; }
```

The manifest's `toolchain: sic@X.Y.Z` must match the minor version of `sic`; if it does not,
`sic` says which one to install.

## The loop

Every change follows the same order. Never skip a step because the change looks small.

1. **Understand the request in the specification's terms.** Which entities, operations,
   queries, rules, errors and examples it touches. If the request is ambiguous (who may do
   it? what happens on the edge?), ask the person before writing: a rule you guess is a rule
   they did not decide.
2. **Write the prose first**, in the project's `docs_language`, as a person would read it:
   it is the documentation. Then the ```yaml sic blocks that say the same thing, next to the
   sentence they formalize.
3. **Write examples for every rule and every error**, including the edges (exactly at the
   limit, one past it, the wrong actor). An example is the person's acceptance test, and the
   only thing that pins a rule random data rarely reaches.
4. `sic check <project>`: fix every error, and read every warning (an operation no example
   calls, an error no example expects): each one is a missing example. Fix those your change
   brought; mention to the person those that were already there, without fixing them
   unasked.
5. `sic test <project>`: the examples on the reference interpreter. A failing example means
   the specification does not say what you meant: fix the specification, not the example,
   unless the example is wrong.
6. **Change the backend** in `native/` to follow the specification: read how the existing
   code writes an operation first, and follow its pattern. Then `sic verify <project>`: the
   gate compares it, through its drivers, with the reference interpreter (examples, the
   semantics cases, random sessions). See [references/backend.md](references/backend.md).
7. **Change the screens** if the request is about them, with `sic design`, and show the
   person the canvas. See [references/screens.md](references/screens.md).
8. **Tell the person** what changed, in their words: the rule, the examples that prove it,
   what the gates said, and the choices you made where they had not said. Not the YAML.
   Commit only if the person or the project's own rules say so.

Details on writing the specification: [references/specification.md](references/specification.md).
Production incidents: [references/incidents.md](references/incidents.md).

## Spending less

Each turn sends the whole conversation again, so what costs is the number of turns more than
the size of a read. Read what the task needs at the start, in one command: the reference
files here and, for a new specification, `<siclang>/docs/syntax.md` whole and one example
`spec/` of the siclang repository; not in pieces, one `grep` per turn. Copy what you can copy
(see [references/backend.md](references/backend.md)), write several files in one command, and
run `sic check <project> && sic test <project> && sic verify <project>` together. Write one
example for each rule and each edge, not one for each combination; an example that differs
from another in one value says so with `like:` (see
[references/specification.md](references/specification.md)).

## Who decides what

- **The specification is the person's.** You write it, but every rule in it is a decision they
  made or confirmed. Never change a rule, an error or an example's expected outcome to make a
  gate pass: if the gate shows the specification is wrong or incomplete, tell the person what
  it does not say and propose the change.
- **Project code is yours.** Fix the backend and the screens on your own, until the gates
  pass.
- **The boundary.** What the application does (data, rules, permissions, errors, order of
  results, when a task runs) is specification. How it runs (server, database, login library,
  scheduler, queue, retries, logging, deployment, layout, components) is project code. "Only
  @company.com emails get in" is specification; the sign-in page with OIDC is project code.
- **SicLang is never a library.** Do not look for a SicLang runtime, generator or component
  to install: there is none. Write the project's own, with established libraries the project
  chooses.

## Reading sic's output

- Every error names a file and a line (`spec/bookings.md:490`) and, for the compiler, a code
  (`E0215`): go to the line and read the message whole; it says what is wrong and usually what
  to write instead. The codes are explained in the syntax reference (Compiler checks).
- `sic verify` prints one line per driver and phase (`OK` or `FAIL`). A failure shows the
  smallest sequence of requests that reproduces it, the interpreter's answer and the
  backend's. When the sequence is small it is also printed as a specification example.
- A failure in the **semantics** phase is almost always the runtime (text, numbers, times,
  the order of the checks); in **random sessions**, an edge of a rule or the order of two
  checks; in **the examples**, a rule the backend does not implement.
- Exit code 1 means something failed. Do not report a change as done while a gate fails.

## The reference

The site has every page: https://massimilianoenea.github.io/siclang/ (syntax, IR, runtime,
driver, verify, project code, screens, auto-fix). When a reference file here and the site
disagree, the site and `sic` win.
