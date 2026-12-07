# Production incidents

Full reference: the auto-fix page of the site (`docs/autofix.md`, format `sic-incident/0.1`).

When a call fails unexpectedly in production (`internal`), the backend may write an
incident: the request, its user and time, and only the records it read. Where incidents are
kept is the project's choice.

```bash
sic fix <project> <incident.json>
# change the backend
sic fix <project> <incident.json> --check
```

`sic fix` replays the incident on the interpreter and on the backend, narrows the records to
those that matter, and says whose bug it is:

| Answer | Whose | What you do |
| --- | --- | --- |
| `LOGIC` | the code of a `logic` (a broken guarantee, or its code failed) | rewrite that logic's code from its `requires` and `guarantees` |
| `BACKEND` | the rest of the backend: the interpreter answers, the backend fails | fix the backend from the reproduction in `.sic/fix/<incident>/` |
| `SPEC` | the interpreter fails too: the specification does not say what happens | do not fix it yourself: show the person the reproduction and propose the rule or example to add |
| `NOT REPRODUCED` | the failure depends on something outside the records (a database down, an integration) | say so; look at the project's own logs |

Only `--check` saying `FIXED` closes it: the incident replayed answers as the interpreter
does, and for a `LOGIC` the logic's cases meet its guarantees. Then run `sic verify` again.
