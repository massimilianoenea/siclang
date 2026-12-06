# Distribution: sic and the packs

People who use SicLang install only `sic`, the toolchain. The packs a project names in
its manifest are downloaded when needed, in the version the manifest states, and stay
pinned with their hash in the project's lockfile.

SicLang has no registry of its own: by the principle in [`CLAUDE.md`](https://github.com/massimilianoenea/siclang/blob/main/CLAUDE.md), versions,
downloads, hashes, caches and indexes are already handled by an established package
manager. `sic` is written in Python and already runs with [uv](https://docs.astral.sh/uv/), so `sic` and the packs are
Python packages, and uv does everything else.

## Installing sic

```bash
uv tool install siclang
```

`sic` runs on **macOS and Linux** (including inside WSL), with Python 3.11 or newer.
Windows is not supported: the gates start processes in POSIX groups, the driver answers
on its own pipe and the packs call `npm`, `node` and `cargo` by name. Specification,
lockfile and build files are always read and written in UTF-8, whatever the system
language; the programs it needs are looked up in `PATH` and, if any is missing, `sic`
says which.

The `siclang` package ([`pyproject.toml`](https://github.com/massimilianoenea/siclang/blob/main/pyproject.toml)) contains the commands, the
schema of the declarations, the prompts, the screens gate and the driver contract
(`sic-driver@0.1`): everything that is SicLang. It contains no target pack.

The manifest states which `sic` to work with:

```yaml
toolchain: sic@0.1.0
```

A `sic` of another minor version (while at 0.x, a minor version can change the language)
stops and says which one to install: `uv tool install siclang==0.2.*`.
`sic --version` says which one is in use.

The manifest has a schema ([`project.schema.json`](https://github.com/massimilianoenea/siclang/blob/main/docs/project.schema.json)): an unknown
key, a misspelled pack or a file that is not YAML stops every command with `E0270` and
the line. An error that is not the project's (a missing program, a command that does not
finish) exits with `sic <command>: error: ...` and code 1, without a traceback; with
`SIC_DEBUG=1` the traceback is shown. `sic` keeps its files in `.sic/`, which keeps
itself out of git (`.sic/.gitignore`).

## The packs

Each version of a pack is a package of its own, `sic-pack-<name>`, with the pack's
version plus a patch number: `typescript@0.2` in the manifest is `sic-pack-typescript`
0.2.x. The package contains the pack's folder under its name (`typescript/generate.py`,
`typescript/runtime/...`) and depends on the packs it uses: the two target packs depend
on `sic-pack-postgres`, the neutral read layer.

| Package | Versions | Contents |
| --- | --- | --- |
| `sic-pack-typescript` | 0.1.0, 0.2.0 | the TypeScript target pack, with Drizzle |
| `sic-pack-rust` | 0.1.0 | the Rust target pack |
| `sic-pack-postgres` | 0.1.0 | the neutral read layer and its SQL |

The actual libraries (Hono, Drizzle, axum) remain npm or cargo dependencies of the
generated code, pinned by the pack as before.

[`tools/dist.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/dist.py) builds the packages of `sic` and of every version of
every official pack into a folder: what would go on the index. A pack's versions stay
side by side in its folder in `targets/`.

## Where a pack comes from

`sic` looks for a target pack in this order ([`tools/sic_packs.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_packs.py)):

1. **in the project**, if the manifest gives it a folder: a pack of that project only;
2. **in a SicLang checkout** (`targets/<name>/`), where packs are developed;
3. **in the cache**, downloaded by uv from the index.

```yaml
packs:
  typescript: packs/typescript      # a pack of this project: a folder
  kotlin: acme-sic-kotlin           # a third-party pack: its package
```

A third-party pack is any Python package with the pack's folder inside it (with its
`generate.py` and, if it is not an official pack, `EXT`, the extension for free logic).
It goes through the same contracts and the same gates as the official packs: how it
compiles, how the examples are run and how the driver starts are declared by the pack
itself ([`targets.md`](targets.md#what-a-pack-declares-to-sic)).

The index is uv's: PyPI, a private index, `UV_INDEX_URL`, `UV_FIND_LINKS`, `uv.toml`.
With its credentials, if it is private.

## The lockfile and the cache

The first time a project needs its packs, `sic` asks uv to pin them
(`uv pip compile --generate-hashes`): every package, dependencies included, with its
exact version and its hash, in `sic.lock/packs.txt`.

```text
# sic: the packs of this project, pinned with their hashes; written by sic, read by uv
# wants: sic-pack-typescript==0.2.*
sic-pack-postgres==0.1.0 \
    --hash=sha256:...
sic-pack-typescript==0.2.0 \
    --hash=sha256:...
```

From there uv installs exactly those, checking their hash (`--require-hashes`), into a
cache folder (`~/.cache/sic/packs`, or `SIC_CACHE`) named after the lockfile's hash: two
projects with the same packs share it, and a build already done works offline. A package
that does not have the lockfile's hash stops the build. If the manifest names other
versions (after `sic upgrade`, for example), `sic` pins again.

In CI, use `sic --locked <command>` (or `SIC_LOCKED=1`): a `sic.lock/packs.txt` that no
longer matches the manifest stops the command instead of being rewritten, like cargo's
`--locked` and uv's `--frozen`.

Only the target packs the manifest names are downloaded, with their dependencies. The
commands that work on all targets (`lock`, `verify`) take the manifest's targets when
run without `--target`.

## The license

`siclang` and the packages of the official packs are under Apache-2.0 and declare it
(`License-Expression`), with `LICENSE` and `LICENSE-0BSD` inside. The packs that copy
runtimes into the build declare `Apache-2.0 AND 0BSD`: those files, and everything that
`sic` and the packs write into the project, are under 0BSD and belong to the project,
with no notices to keep (D42 in [`decisions.md`](decisions.md)). A third-party pack
declares its own.

## The signature

Integrity comes from the lockfile's hashes: uv does not install a package different from
the one pinned the first time. Provenance, that is who built the package, comes on PyPI
from the attestations (Sigstore) of publishers who use trusted publishing. Today no
package is published: verifying attestations will be added when the packs go on the
index, with the tools PyPI offers, not with a format of our own.

## The test

[`tests/check_distribution.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_distribution.py) is the exit criterion
of phase 7. It simulates a clean machine: a new home, a new uv cache and a new `sic`
cache, and as the index the packages that `tools/dist.py` builds from the checkout,
without publishing anything. It installs `sic` with `uv tool install` and runs it outside
the repository. Then it checks that:

- a copy of the shopping list that names only TypeScript passes `check` and `test`
  and builds, and that the lockfile pins TypeScript and Postgres with their hashes;
- the cache has TypeScript and Postgres, and not Rust;
- the build is identical to one from a checkout;
- offline, without the build folder, it builds again from the cache;
- a lockfile with a wrong hash stops the build;
- `typescript@0.1` in the manifest makes it pin again, at 0.1;
- a project pack (a folder) is used without downloading anything;
- a third-party pack is downloaded by its package name;
- `siclang` and the official packs declare their license, and a third-party pack none of SicLang's;
- a manifest that asks for another `sic` says which one to install.

## Limits

- The screens gate installs its npm dependencies next to itself, inside the `sic`
  installation, on first use.
- `sic explain` knows only the build folders of the official target packs.
- A project pack that uses another pack (Postgres) looks for it next to itself, in the
  project's packs folder.
