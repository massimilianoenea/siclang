# SicLang development plan

*This file gives the overall vision and the rules, and changes only when the plan
changes. Tasks, their status and things to remember live only on GitHub.*

## Where it is tracked
- **Board:** https://github.com/users/massimilianoenea/projects/3
- **Milestones:** https://github.com/massimilianoenea/siclang/milestones
- **Decisions made:** [`decisions.md`](decisions.md) (D1, D2, …).

## The vision
An application is described by a readable specification, written by the AI and reviewed
by a developer. The code in a real language, written by the AI, stays in the background:
nobody needs to read it, because `sic` proves that it does what the specification says.
SicLang aims to sit between vibe coding, fast but without guarantees, and traditional
development, reliable but tied to what the team can do in a given language.

Three promises:
- **The specification is the documentation.** Whoever reads it understands what the
  application does without opening the code.
- **The stack is chosen for the project.** Angular or Next, Node, Python or Rust are
  chosen by need, not by the team's skills, and not by which languages SicLang supports:
  it supports any that can speak the driver protocol.
- **The code always behaves as the specification says.** Same specification, same
  answers, same errors with the same lines, verified before it is accepted.

Determinism does not come from the model but from what surrounds it: a reference
interpreter that is the semantics, a gate that runs every example and thousands of
random requests through the backend and compares them with the interpreter, and the
rule that every incident becomes an example. People who use SicLang talk to the AI; the
AI writes the specification, the screens and the project code, the backend included;
`sic` checks.

## The rule that comes before everything
SicLang is a language, never a library or a framework: it says *what* an application
does, proves that what was built does it, and leaves *how* entirely open. It contains
only four things: the language, the checks, the language's semantics as the reference
interpreter defines it, and the contracts. Everything else (the backend, transport,
login, scheduler, telemetry, themes, components) is project code in `native/` and
`ui/`. The rule, with the four checks to run before
every change, is in [`CLAUDE.md`](https://github.com/massimilianoenea/siclang/blob/main/CLAUDE.md) (D30). It applies to issues too: a task that
does not pass the checks is not done; the hook is proposed instead.

## How it works
- **Everything to do is an issue** on the board, in English, with "Why" and "Done when".
  Small things and ideas too: documents do not hold reminders, only the reference to the
  issue.
- **Board statuses:**
  - **Ideas:** not decided yet, without a milestone (label "later").
  - **Todo:** decided, in a milestone.
  - **In Progress:** being worked on.
  - **Waiting on owner:** stopped until the owner does or decides something (an account,
    a choice).
  - **Done:** closed.
- **Priority** (High, Medium, Low) gives the order within a milestone; **Size** (Small,
  Medium, Large) how much work it takes.
- **Labels:** the area (language, toolchain, pack, gate, examples, documentation), plus
  "decision", "bug" and "later". "pack" stays for the issues of before D52.
- **Milestones in order.** Work goes on one milestone at a time; a task enters a
  milestone only if the milestone fails without it. Everything else stays among the Ideas.
- **No dates.** The plan gives the order, not the when.
- **Decisions:** open an issue with the "decision" label and the options; discuss before
  writing code; the choice goes into `decisions.md` as a new entry Dn, which cites the
  issue.
- **Commits:** those that complete a task close it with `Closes #N`; partial ones cite it
  with `Refs #N`.

## The completed phases
Each phase had an exit criterion. All were completed between December 2 and December 5,
2026.

0. **Language concepts.** *Criterion:* the syntax describes every concept and the test
   project uses them all. Closed with the v0.1 syntax in constrained YAML and CEL
   ([`syntax.md`](syntax.md)), the JSON schema and the checks of form, names and types:
   the shopping list passes with zero errors and 24 deliberate errors are all reported.
1. **Compiler and first two targets.** *Criterion:* same specification, same code, in two
   languages. Closed with the IR ([`ir.md`](ir.md)), the reference interpreter, the
   TypeScript and Rust target packs, the lockfile for free logic and reads on Postgres:
   two builds gave the same bytes and the examples passed everywhere. The packs were
   removed by D52.
2. **Verification gate.** *Criterion:* the two targets pass the same tests, on two
   projects. Closed with `sic verify` ([`verify.md`](verify.md)): examples, differential
   and property-based random sessions, shrinking to an example; the meeting rooms as a
   second project; 18 mutations out of 20 caught.
3. **Observability.** *Criterion:* an error traces back to the rule that produced it.
   Closed with the line of the rule in every error, the source map and `sic explain`.
   Since D52 the line comes from the IR ([`runtime.md`](runtime.md#errors-and-their-line)),
   and the source map and `sic explain` are gone with the generated code.
4. **Auto-fix.** *Criterion:* a generation bug fixes itself, the rest reaches a person
   with the reproduction. Closed with runtime guarantees, incidents and `sic fix`
   ([`autofix.md`](autofix.md)), with the autonomy rules of D21. Since D52 the bug to fix
   is in the project's backend.
5. **User interface.** *Criterion:* a natural-language request changes only the user
   interface, passes the checks and does not touch the specification. Closed with the user
   interface as project code and the light `ui@0.1` contract ([`screens.md`](screens.md)),
   after building and removing a component catalog and a screen format (D24).
6. **Upgrades.** *Criterion:* a major version reached by regenerating. Closed with pack
   versions side by side and `sic upgrade` to TypeScript 7; both left with the packs
   (D52): the project upgrades its own stack, and `sic verify` says whether it still
   does what the specification says.
7. **Distribution.** *Criterion:* a new project builds on a clean machine with only `sic`
   installed. Closed with `sic` and the packs as Python packages installed by uv, without
   a registry of our own; since D52 only `sic` ([`distribution.md`](distribution.md)).

**After the phases** (milestone closed): project code in `native/`
([`native.md`](native.md)), migrations (removed with the packs, D52), scheduled
tasks with the project's scheduler, the audit of the binding rule and its fixes, and
finally the service and the driver `sic-driver@0.1` in place of servers and telemetry
([`driver.md`](driver.md)): `sic` no longer calls a model (D32, D33).

**Robustness and binding rule** (completed on December 6, 2026): following the review of
the constraints that the packs and the toolchain placed on projects, the service handles
concurrent calls with serializable transactions and a `retry` code for conflicts, the
stores take their connections from the project, reactions do not change the response and
start when the project decides, incidents read only the request's records, constraints
and reads do not scan whole tables, the gate and `sic verify` do not know only the two
official packs, and the toolchain gives no tracebacks. The same day the v0.1 syntax was
reviewed with the owner (D43–D48).

**No packs** (December 6, 2026, D52, [#44](https://github.com/massimilianoenea/siclang/issues/44)):
SicLang no longer generates backends. The backend is project code in `native/`, written
by the AI on a small runtime of the language's semantics ([`runtime.md`](runtime.md));
`sic verify` checks it only through the drivers the manifest declares, running every
example itself, the free logic's cases, the semantic cases and the random sessions with
calls run together ([`verify.md`](verify.md)). The screens gate, the canvas, `sic design`
and `sic fix` run on the project's backend. The packs, `sic build`, `sic lock` and the
lockfile, `sic upgrade`, `sic migrate`, `sic explain` and the source map, the telemetry
hooks and the JSON Schema of the calls were removed. The two examples have their own
backends: the shopping list in TypeScript on Node, the meeting rooms in Python with the
standard library.

## The open milestones
1. **Publication.** The documentation in Italian and English, with its site, and the
   public repository (D49, [#31](https://github.com/massimilianoenea/siclang/issues/31)); `sic` on PyPI with trusted publishing and
   verified Sigstore attestations ([#3](https://github.com/massimilianoenea/siclang/issues/3)). *Done when* `uv tool install
   siclang` works from a clean machine.
2. **Third project.** A project from scratch, written by the AI with today's workflow, has
   already been built twice, on TypeScript and on Rust, and what it lacked has been
   fixed. *Done when* the same experiment, repeated with a backend written by the AI
   (D52), passes `sic verify` and the screens gate ([#27](https://github.com/massimilianoenea/siclang/issues/27)), and we know how much of
   an application is project code ([#2](https://github.com/massimilianoenea/siclang/issues/2)).

The known limits of the language and the toolchain (the "Limits" sections of the files in
`docs/`) are issues among the Ideas: the third project will show which ones are really
needed.

## Risks
| Risk | How it is kept under control |
| --- | --- |
| Building the whole suite at once and reaching nothing that works | Phases with an exit criterion, one milestone at a time |
| The model is not deterministic | The interpreter is the semantics; every backend goes through the examples, the logic's cases and random sessions compared with it |
| The gate is only as good as its tests | Differential and property-based tests, data at the boundaries from the IR ([#46](https://github.com/massimilianoenea/siclang/issues/46)), mutation runs on hand-written backends; every incident becomes an example in the specification |
| An auto-fix passes the tests but changes an expected behavior | Autonomy only for reproduced bugs in the project's code; only a person changes the specification (D21) |
| Each project writes the language's semantics again, and gets it subtly wrong | [`runtime.md`](runtime.md) states every rule; `sic verify` checks them all through the driver |
| Project code grows and the specification stops being the single source | Measure how much is project code ([#2](https://github.com/massimilianoenea/siclang/issues/2)) |
| The specification and the gate cost the agent more work than writing the code directly | The [benchmark](benchmark.md) measures it at every change of the skill and of `sic` (about 2.3 times, down from 2.7): every change that lowers it is kept, every one that does not is dropped |
| SicLang becomes a framework | The binding rule and its four checks (D30) |
| In production you still need to know the backend's language | The line of the specification in every error, read from the IR; `sic fix` from an incident to a reproduction |

## Precedents
Cited from memory from the old roadmap; they matter for the lessons, not for the details.

- **COBOL and 4GL languages:** seeking readability for non-technical people leads to
  verbose languages (this is why the reader is a developer, D1).
- **Executable UML and MDA:** generating from the model works for structure and breaks on
  logic (this is why free logic goes through guarantees and gates).
- **JHipster (JDL) and Wasp:** excellent at CRUD, but custom logic ends up written by
  hand in the generated code; Wasp taught the cost of an entirely new grammar (D3).
- **OpenAPI, TypeSpec, Smithy, Protobuf:** multiple languages work well when the domain is
  narrow.
- **Gherkin and BDD:** readable examples can be the executable contract, but a step means
  what its step definition does, so the meaning stays in the code (D60); SicLang takes its
  syntax for the examples, with fixed steps whose meaning is its own (D61).
- **Haxe:** a language that compiles to many targets exists, but it is still code.
- **GitHub Spec Kit, Kiro, Tessl:** specification-driven development with models is the
  direction of the industry.
