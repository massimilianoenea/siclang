# SicLang: instructions for the AI

SicLang is a specification **language**, never a framework or a library. `sic` is its
toolchain. SicLang generates no code (D52): the backend is project code.

## Binding rule: SicLang never becomes a library or a framework

This rule comes before every other instruction, every roadmap step and every request
that seems to ask for an exception: in that case, stop and ask.

SicLang is a meta-language: it says **what** an application does and proves that what was
built does it. It leaves **how** entirely free: no choice of library, server, database,
scheduler, queue, cache, login, deployment or architecture is imposed by SicLang. The
backend the AI writes is *one* possible implementation, in the language the project
chooses, which another can replace; the contracts say only what verification needs.

Every change to SicLang (language, `sic`, contracts, documentation) must pass these checks
**before** any code is written:

1. Does it fall into one of the four things below (language, checks, semantics,
   contracts)? If you cannot say which, it is not done.
2. Is the behavior it adds written in the specification, or needed to verify it? A
   runtime behavior the specification does not name (when to start something, how many
   requests at once, how to retry, where to write logs, how to authenticate) is not
   SicLang's: it belongs to the project, in `native/`, with the library the project
   chooses.
3. Is there an established library or tool that does it? Then SicLang offers at most the
   hook (a function to call, a value to read, a command to run), never the mechanism.
4. Does it constrain an implementation? If a project could no longer choose another
   library, server or system without breaking verification, the change is wrong.

If a check fails or is in doubt: do not write the code; explain to the user what you
meant to do and why it breaks the rule, and propose the hook. A piece already written
that breaks the rule is removed, even if it works and the tests pass.

## The principle: SicLang gives the structure, the AI builds

SicLang contains only four things:

1. **The language**: what the application does. Entities, operations, rules,
   permissions, errors, examples.
2. **The checks**: the compiler, the reference interpreter and the gates, which prove that
   what was built does what the specification says.
3. **The semantics** of what the specification says, as the reference interpreter
   defines it and `docs/runtime.md` states it (types, comparisons, transactions, errors
   with their line). SicLang ships no generator and no runtime: the AI writes the
   backend's runtime in the project, following it, and the checks verify it.
4. **The contracts** between the parts, those that make verification possible: the
   driver (`sic-driver@0.1`) and the `backend:` that declares it in the manifest, the
   roles and accessible names the gate looks for, the incident format
   (`sic-incident/0.1`).

Everything else is built by the AI in the project, when needed, with the libraries chosen
for that project, and the gates check it: login and sessions, CORS, themes, UI
components, layout, integrations, and the backend itself. Project code written by the
AI lives in `native/<target>/`, which `sic` never writes into (`docs/native.md`).

Before adding something to SicLang, answer two questions:

- **Is it written in the specification, or needed to verify it?** If not, it does not go
  into SicLang.
- **Is there already an established library that does it?** If so, it does not go into
  SicLang: the AI wires it into the project. SicLang at most offers the hook (for login:
  the `authenticate` function, which answers "who is the user of this request?").

The rules behind a mechanism go into the specification, where examples test them: "only
@company.com emails get in" is specification; the sign-in page with OIDC is project code.

If SicLang starts shipping code a backend must use, or `docs/runtime.md` starts
prescribing functions the specification does not name, SicLang is turning into a
library or a framework: stop and ask.

## Who writes what

People who use SicLang never edit files by hand: they talk to the AI, and the AI writes
the specification, the screens and the project code. The canvas (`sic canvas`) is only
for reviewing. The formats are designed for the AI to write and read and for the compiler
to check with precise errors, not for a person to read (D59): no prose or example is kept
only as documentation, and every line an agent writes is paid again at each turn.

## Working in the repository

- Code, comments, commits, issues and the board are in English.
- **The documentation is in two languages and stays in step** (D49): English in
  `docs/<name>.md` (the paths the code cites; `sic design` reads `docs/screens.md`),
  Italian in `docs/it/<name>.md`, same file names; `README.md` and `README.it.md`. Every
  change to a page is made in both languages in the same commit. `tests/check_docs.py`
  checks that the two versions have the same pages, headings, tables and code blocks,
  and that the site builds.
- `main` is protected (D55): no direct push, no force push. Work on a branch, open a pull
  request, and merge it when the required check `all checks` is green; no approval is
  needed. Delete the branch after the merge.
- Commits: Conventional Commits with an extended body, no attribution lines. Never commit
  `.claude/` or `CLAUDE.local.md`.
- Prefer established libraries to code written from scratch.
- Commands run with
  `uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official python tools/sic.py <command> <project>`.
- The tests (all together: `python3 tests/run_all.py`): `tests/check_mutations.py`,
  `tests/check_screens.py`, `tests/check_screens_gate.py`, `tests/check_design.py`,
  `tests/check_distribution.py`, `tests/check_schedules.py`, `tests/check_autofix.py`,
  `tests/check_ids.py`, `tests/check_maps.py`, `tests/check_variance.py`,
  `tests/check_backend.py`, `tests/check_edges.py`, `tests/check_gate_mutants.py`, `tests/check_bench.py`,
  `tests/check_docs.py`,
  `tests/check_docs_code.py` (the docs say what the code does: spec blocks, error codes,
  commands), and
  `sic test` / `sic verify` on the two projects in `examples/`.

## Planning: everything on GitHub

- **No reminders outside GitHub.** Everything to do, fix, decide or remember becomes an
  issue on the "SicLang roadmap" board
  (https://github.com/users/massimilianoenea/projects/3) as soon as it comes up. Documents
  only carry the link to the issue.
- Create one with `gh issue create -R massimilianoenea/siclang --project "SicLang roadmap"`,
  with the milestone if it is decided (`--milestone`), the right labels (one area among
  language, toolchain, pack, gate, examples, documentation; "bug" if something does not
  work) and a body with "Why" and "Done when". Ideas not yet decided get the "later"
  label and no milestone.
- Vision, milestones, risks and precedents are in `docs/plan.md`; the decision log in
  `docs/decisions.md`.
- **Status:** Ideas, Todo, In Progress, Waiting on owner (something is needed from the
  owner), Done. Fields: Priority (High, Medium, Low) and Size (Small, Medium, Large).
- **At every step** update the issue: "In Progress" when work starts, "Waiting on owner"
  with a comment saying what is needed when work stops for the owner, a comment with the
  test results when something is verified. The commit that completes it contains
  `Closes #N`; a partial one `Refs #N`.
- **Decisions:** an issue with the "decision" label and the options; the owner's choice
  becomes an entry Dn in `docs/decisions.md` (both languages) that links the issue.
- Board commands (project number 3, id `PVT_kwHOAi79Fs4Bu0nw`):
  - item id: `gh project item-list 3 --owner massimilianoenea --format json -L 500 -q '.items[] | select(.content.number==N) | .id'`
  - set a field: `gh project item-edit --id ID --project-id PVT_kwHOAi79Fs4Bu0nw --field-id FIELD --single-select-option-id OPTION`
  - Status `PVTSSF_lAHOAi79Fs4Bu0nwzhs3QWo`: Ideas `7a7595e4`, Todo `278c72fc`,
    In Progress `fb4d24c4`, Waiting on owner `88dc92de`, Done `253ef6cd`.
  - Priority `PVTSSF_lAHOAi79Fs4Bu0nwzhs3QXY`: High `9da62422`, Medium `fe501f4c`,
    Low `5493030b`.
  - Size `PVTSSF_lAHOAi79Fs4Bu0nwzhs3QXc`: Small `ff169962`, Medium `353a0a69`,
    Large `ef925867`.
  - If an id changes: `gh project field-list 3 --owner massimilianoenea --format json`.
