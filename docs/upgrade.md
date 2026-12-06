# Upgrades — v0.1 (draft)

Phase 6: a new version of a language or a framework is not migrated by hand, because
there is no hand-written code to migrate. It becomes a new version of the target pack,
and the project moves to it by regenerating, through the same gate as every other
change.

## The versions of a pack

A target pack has several versions side by side, each with its own pinned toolchain.
Those of the TypeScript pack:

| | `typescript@0.1` | `typescript@0.2` |
| --- | --- | --- |
| TypeScript | 5.9.3 | 7.0.2, the native compiler |
| Node types | 24.10.1 | 26.6.11 |
| Language level for `tsc` | ES2023 | ES2025 |
| Node in the logic contract | 24 | 26 |

The generator and the runtime are the same: what changes is what the version pins
(`VERSIONS` in
[`targets/typescript/generate.py`](https://github.com/massimilianoenea/siclang/blob/main/targets/typescript/generate.py)). A new toolchain
is a new version of the pack, and the old ones stay: a project that has not moved builds
as before, byte for byte. The Rust pack has only one version for now, `rust@0.1`: as of
December 4, 2026 none of its dependencies has a new major version.

A project is built with the version its manifest names, in any role. An extra target,
like the shopping list's Rust, is named with `also`:

```yaml
targets:
  app: typescript@0.2
  database: postgres@0.1
  orm: drizzle@0.1
  also: rust@0.1
```

A pack the manifest does not name is built with its latest version, which changes when a
new one comes out: this is why the two example projects name both targets.

Every lockfile fragment says which version it was written for
(`target=typescript@0.2` in its header). If the manifest names another version of the
same pack, `build` stops:

| Code | When |
| --- | --- |
| E0503 | The fragment was written for another version of the pack: `sic upgrade` |

## `sic upgrade`

```sh
sic upgrade <project> <pack>[@<version>] [--cases N] [--sessions N] [--steps N] [--seed S]
```

Without a version, the pack's latest. The project does not change until everything has
passed:

1. **Copy.** The project is copied into `.sic/upgrade/<pack>@<version>/project`, and in
   the copy the manifest names the new version.
2. **Lockfile.** Every free-logic fragment for that pack is tested on the new version
   with its gate, like `sic lock --check`. If it passes, it stays as it is and only its
   header changes. If it does not pass, because it no longer compiles or because it
   behaves differently, the upgrade stops and names it (`NOT UPGRADED`), with its brief
   in `.sic/upgrade/<pack>@<version>/briefs/`: the AI working on the project rewrites it
   for the new version in `.sic/upgrade/<pack>@<version>/fragments/`
   and runs `sic upgrade` again, which takes it from there with the same gate. `sic`
   never calls a model.
3. **Verify.** `sic verify` on the copy, for that target: build, examples and random
   sessions against the interpreter, in memory and, with `SIC_DATABASE_URL`, on Postgres.
4. **Return.** Only if everything passes do the manifest and the lockfile go back into
   the project (`UPGRADED`). Otherwise the project stays as it was (`NOT UPGRADED`), and
   the copy stays for whoever wants to understand why.

The generated code is not versioned, but it changes: `sic upgrade` writes next to the
copy the diff between the two builds (`generated.diff`) and the toolchain that changes,
to review together with the diff of the manifest and the lockfile. Everything it prints
also ends up in `report.txt`.

```text
...  typescript@0.1 -> typescript@0.2, on a copy: .sic/upgrade/typescript@0.2/project
     toolchain: @types/node 24.10.1 -> 26.6.11, es es2023 -> es2025, ..., typescript 5.9.3 -> 7.0.2
...  OrderForShopping: the fragment for typescript@0.1, on typescript@0.2 with its gate
ok   OrderForShopping -> typescript: 40 cases
...  sic verify on typescript@0.2
OK   typescript: build and tsc --strict
...
3 sessions, seed 0: 949 requests (...), 1898 answers and as many dumps compared, 0 failing
     the generated code: 12 files change (.sic/upgrade/typescript@0.2/generated.diff)
UPGRADED typescript@0.1 -> typescript@0.2; fragments: 1 carried over. Review the diff of project.yaml and sic.lock, then release.
```

| Exit | |
| --- | --- |
| 0 | upgraded, or already on that version |
| 1 | the new version does not pass: a fragment to rewrite for it, or the verification gate; the project does not change |
| 2 | does not start: unknown pack or version, a pack the manifest does not name, a lockfile not up to date with the specification |

The rules are those of auto-fix: the AI rewrites only free-logic fragments, the
specification is not touched, and nothing enters the project without passing the gate.

`node_modules` is reused only if every dependency has the version `package.json` pins:
before, it was enough for it to be there, and a build for TypeScript 7 would have used
the 5.9 already installed.

## The two examples, on TypeScript 7

On December 4, 2026 the two example projects moved to `typescript@0.2` with
`sic upgrade`. In the shopping list the `OrderForShopping` fragment passed its gate on
TypeScript 7 and stayed as it was: one line of the manifest changed and one of the
lockfile header. `sic verify` passed on memory and Postgres: 949 and 958 requests, no
differences. In the generated code 12 and 11 files change: the headers that name the
pack, `package.json` and `tsconfig.json`. The shopping list's type check goes from about
0.85 to 0.35 seconds.

## The test

`tests/check_upgrade.py` (criterion 9 in [`targets.md`](targets.md#verification)), on a copy of the
shopping list brought back to `typescript@0.1`; where needed, the test plays the AI's
part and writes the fragment for the new version:

| Case | Expected |
| --- | --- |
| the upgrade to `typescript@0.2` | `UPGRADED`, the fragment carried over as it is; `sic verify` with TypeScript 7.0.2 installed, on Postgres too; the specification does not change; `sic build` uses 0.2 |
| the 0.2 of a copy of the tools renames a runtime function the fragment uses | the fragment does not compile: `NOT UPGRADED` with its brief; rewritten with the new name, `UPGRADED` |
| the same, but rewritten with the old fragment | `NOT UPGRADED`, the project identical byte for byte |
| the 0.2 of a copy of the tools has a bug (creating a list throws an exception) | `sic verify` finds it: `NOT UPGRADED`, the project identical |
| a manifest moved by hand; a version that does not exist; the version the project already has | E0503 from `build`; exit 2; exit 0 without doing anything |

## Limits

- **Shared runtimes.** The versions of a pack share the generator and the runtime. A
  version that changes the runtime's API will need its own: the test simulates it by
  changing the generator's output, and the pack cannot do it yet.
- **Old versions and development.** An old version stays identical byte for byte as
  long as nobody changes the generator or the runtime it shares with the others. While
  the packs are in development, what does not change is the toolchain, not the bytes.
- **Node.** The Node version is not checked: the pack names it in the logic contract,
  but the driver and the tests run with the installed Node.
- **Target packs only.** `sic upgrade` applies to `typescript` and `rust`. The database
  packs (`postgres`, `drizzle`) have a single version. When they have
  two and the way of writing the schema changes, the move will be a migration like those
  for specification changes ([`migrations.md`](migrations.md)).
- **One pack at a time.** An upgrade that touches two packs together is done in two
  steps.
