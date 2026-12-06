# Distribution: sic

This page says how to install `sic` and what a project installs on its own. It is for
whoever sets up a machine or a deploy.

People who use SicLang install only `sic`, the toolchain. There is nothing else to
download: SicLang generates no code and has no packs (D52). The backend, the user
interface and their dependencies are the project's, installed with the project's own
tools (npm, pip, cargo…).

SicLang has no registry of its own. By the principle in
[`CLAUDE.md`](https://github.com/massimilianoenea/siclang/blob/main/CLAUDE.md), an
established package manager already handles versions, downloads, hashes, caches and
indexes. `sic` is written in Python and runs with [uv](https://docs.astral.sh/uv/), so
`sic` is a Python package, and uv does everything else.

## Installing sic

```bash
uv tool install siclang
```

`sic` runs on **macOS and Linux** (including inside WSL), with Python 3.11 or newer.
Windows is not supported: the gates start processes in POSIX groups and the driver
answers on its own pipe. Specification and manifest are always read and written in
UTF-8, whatever the system language; the programs it needs are looked up in `PATH` and,
if any is missing, `sic` says which.

The `siclang` package ([`pyproject.toml`](https://github.com/massimilianoenea/siclang/blob/main/pyproject.toml)) contains the commands, the
schema of the declarations, the reference interpreter, the prompts, the screens gate and
the driver contract (`sic-driver@0.1`): everything that is SicLang.

The manifest states which `sic` to work with:

```yaml
toolchain: sic@0.1.0
```

A `sic` of another minor version (while at 0.x, a minor version can change the language)
stops and says which one to install: `uv tool install siclang==0.2.*`.
`sic --version` says which one is in use.

The manifest has a schema ([`project.schema.json`](https://github.com/massimilianoenea/siclang/blob/main/docs/project.schema.json)): an unknown
key, a badly written command or a file that is not YAML stops every command with `E0270`
and the line. An error that is not the project's (a missing program, a command that does
not finish) exits with `sic <command>: error: ...` and code 1, without a traceback; with
`SIC_DEBUG=1` the traceback is shown. `sic` keeps its files in `.sic/` (the IR, the
fix reproductions, the screenshots), which keeps itself out of git (`.sic/.gitignore`).

## What the project installs

The backend's dependencies are the project's: the manifest's `build` command installs
them (`npm ci` in the shopping list), and `sic verify` runs it before the drivers
([`driver.md`](driver.md#the-backend-in-projectyaml)). The user interface's are
installed by its `install` command ([`screens.md`](screens.md)). Their versions,
lockfiles and indexes are those of the project's package managers.

## The license

`siclang` is under Apache-2.0 and declares it (`License-Expression`), with its license
files inside. What a project writes (the specification, the screens, `native/`) belongs to the
project: no SicLang license touches it. What `sic` writes into the project's `.sic/` or
prints for its specification is under 0BSD (D42 and D54 in [`decisions.md`](decisions.md)).

## The signature

Integrity and provenance are PyPI's and uv's: the attestations (Sigstore) of publishers
who use trusted publishing. Today `siclang` is not published: verifying attestations
will be added when it goes on the index, with the tools PyPI offers, not with a format
of our own ([#3](https://github.com/massimilianoenea/siclang/issues/3)).

## The test

[`tests/check_distribution.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_distribution.py) is the exit criterion
of phase 7. It simulates a clean machine: a new home and a new uv cache, and as the
index the package that [`tools/dist.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/dist.py) builds from the checkout,
without publishing anything. It installs `sic` with `uv tool install` and runs it
outside the repository on a copy of the meeting rooms, with its own backend in Python:
the check, the examples and `sic verify`, offline. It also checks that `siclang`
declares its license with its two license files and holds no test tool, that a manifest
with `targets:` says what to write instead, that a manifest that asks for another `sic`
says which one to install, and that the tools read and write their files in UTF-8.

## Limits

- The screens gate installs its npm dependencies next to itself, inside the `sic`
  installation, on first use.
