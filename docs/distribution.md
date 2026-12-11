# Distribution: sic

This page says how to install `sic` and what a project installs on its own. It is for whoever
sets up a machine or a deploy.

People who use SicLang install only `sic`, the toolchain. There is nothing else to download:
SicLang generates no code and has no packs (D52). The backend, the user interface and their
dependencies are the project's, installed with the project's own tools (npm, pip, cargo…).

SicLang has no registry of its own. By the principle in
[`CLAUDE.md`](https://github.com/massimilianoenea/siclang/blob/main/CLAUDE.md), an established
package manager handles versions, downloads, hashes, caches and indexes. `sic` is written in
Python and runs with [uv](https://docs.astral.sh/uv/), so `sic` is a Python package and uv does
the rest.

## Installing sic

`sic` is on [PyPI](https://pypi.org/p/siclang), as the `siclang` package:

```bash
uv tool install siclang
```

Every release is built and uploaded by the repository's `release` workflow, with PyPI's
trusted publishing: no token, and each file carries a Sigstore attestation of the workflow
that built it. To check that what you installed comes from this repository, with the
established tool:

```bash
uvx pypi-attestations verify pypi --repository https://github.com/massimilianoenea/siclang pypi:siclang-0.1.0-py3-none-any.whl
```

To work on `sic` itself, use it from a clone instead:

```bash
git clone https://github.com/massimilianoenea/siclang && cd siclang
alias sic='uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official python tools/sic.py'
```

`sic` runs on **macOS and Linux** (inside WSL too), with Python 3.11 or newer. Windows is not
supported: the gates start processes in POSIX groups and the driver answers on its own pipe.
Specification and manifest are always read and written in UTF-8, whatever the system language.
The programs `sic` needs are looked up in `PATH`; if one is missing, `sic` says which.

The `siclang` package ([`pyproject.toml`](https://github.com/massimilianoenea/siclang/blob/main/pyproject.toml))
contains everything that is SicLang: the commands, the schema of the declarations, the reference
interpreter, the prompts, the screens gate and the driver contract (`sic-driver@0.1`).

The manifest states which `sic` to work with:

```yaml
toolchain: sic@0.1.0
```

A `sic` of another minor version (while at 0.x, a minor version can change the language) stops
and says which one to install: `uv tool install siclang==0.2.*`. `sic --version` says which one
is in use.

The manifest has a schema ([`project.schema.json`](https://github.com/massimilianoenea/siclang/blob/main/docs/project.schema.json)).
An unknown key, a badly written command or a file that is not YAML stops every command with
`E0270` and the line. An error that is not the project's (a missing program, a command that
does not finish) exits with `sic <command>: error: ...` and code 1, without a traceback; with
`SIC_DEBUG=1` the traceback is shown. `sic` keeps its files in `.sic/` (the IR, the fix
reproductions, the screenshots), which keeps itself out of git (`.sic/.gitignore`).

## What the project installs

The backend's dependencies are the project's. The manifest's `build` command installs them
(`npm ci` in the shopping list), and `sic verify` runs it before the drivers
([`native.md`](native.md#the-backend-in-projectyaml)). The user interface's dependencies are
installed by its `install` command ([`screens.md`](screens.md)). Versions, lockfiles and indexes
are those of the project's package managers.

The screens' gate needs Playwright and axe for its browser. On first use `sic` installs them
with `npm ci`, from the gate's lockfile, and Chromium with `npx playwright install`, into its
own cache: `$SIC_CACHE`, or `siclang/` in the user's cache folder (`$XDG_CACHE_HOME`,
`~/Library/Caches` on macOS, `~/.cache` on Linux). Never inside `sic`'s installation, which may
be read-only. The folder is named by the hash of the gate's files, so another version of `sic`
gets its own; deleting it is safe, the next gate installs it again.

## The skill for the AI

People who use SicLang talk to the AI, so the AI has to know how to use `sic`. The repository
has a skill for that, in the open Agent Skills format:
[`skills/siclang`](https://github.com/massimilianoenea/siclang/tree/main/skills/siclang). It
gives the AI the way of working (the blocks, the examples the gate needs, `sic check`,
`sic test`, the backend and `sic verify`, the screens with `sic design`), the boundary
between specification and project code, how to read `sic`'s errors and the mistakes a
backend most often makes. It is documentation, not code: it names no library and adds
nothing to a project.

Any agent that reads skills can use it. It is installed with the established tool, or by
copying the folder into the agent's skills folder (for Claude Code, `.claude/skills/` in the
project or `~/.claude/skills/`):

```bash
npx skills add massimilianoenea/siclang
```

`tests/check_docs_code.py` checks it like the documentation: every command, option and error
code it names exists in `sic`.

## The license

`siclang` is under Apache-2.0 and declares it (`License-Expression`), with its license files
inside. What a project writes (the specification, the screens, `native/`) belongs to the
project: no SicLang license touches it. What `sic` writes into the project's `.sic/` or prints
for its specification is under 0BSD (D42 and D54 in [`decisions.md`](decisions.md)).
