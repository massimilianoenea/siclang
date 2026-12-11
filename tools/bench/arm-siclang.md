
## The tools

This project is built with SicLang: the specification in `spec/` says what the application
does, the backend in `native/python/` is your own code, verified against the specification
with `sic verify`. Use the siclang skill (`.claude/skills/siclang`). Run `sic` as:

```bash
sic() { uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official python {SICLANG}/tools/sic.py "$@"; }
```

Everything you need is in the skill: do not read the siclang repository at `{SICLANG}`.
The HTTP server and `start.sh` are project code too.
