"""The exit criteria of phases 1 to 4: same spec, same code, in two languages, the two
targets pass the same tests, an error traces back to the spec, and a bug of a free
logic's fragment is found, reproduced and fixed through its gate.

  1. determinism: two builds of each target give the same bytes;
  2. the spec's examples pass in TypeScript (node --test, after tsc) and in Rust
     (cargo test), on the memory store and on Postgres;
  3. the reads give what the interpreter gives: their SQL (tests/check_sql.py, the
     SQL the Rust target runs) and the TypeScript app's queries through Drizzle, with
     deletions (tests/check_drizzle.py);
  4. the lockfile's free-logic fragments pass the gate of sic lock (--check:
     compiled, then run on generated cases against the guarantees, no model);
  5. the verification gate (sic verify, docs/verify.md) on the shopping list with the
     probes of tests/sql/probes.md and on examples/meeting-rooms: the spec's examples
     and random sessions through the drivers, both targets against the reference interpreter, on
     memory and on Postgres;
  6. each behaviour change of tests/check_mutations.py is noticed by both targets: an
     example fails, or the build stops because the lockfile is stale (E0501);
  7. an unexpected error traces back to the spec (tests/check_telemetry.py): a fault
     injected into a step of each target shows that step's spec line through sic
     explain, and to the project's own observer. (The errors of the spec's
     rules are checked by sic verify, in the answers: 5.)
  8. an error in production leads to its fix (tests/check_autofix.py): a fragment of
     the lockfile that breaks a guarantee, or fails, writes an incident; sic fix
     reproduces it and names the fragment, and the fragment written again is locked by
     sic fix --check only if it passes, the incident included; a bug of the pack is told
     apart and left to a person.
  9. a major of the toolchain is adopted through the gates (tests/check_upgrade.py): sic
     upgrade moves a project to typescript@0.2 (TypeScript 7); a fragment that no longer
     compiles stops it until it is written again; a fragment written wrong, or a bug of
     the new version, leaves the project as it was.

Usage: python3 tests/check_targets.py   (needs uv, node, npm, a Rust toolchain, and
Docker or SIC_DATABASE_URL for Postgres; without them the Postgres checks are
skipped, and said so)
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# one cargo target dir per checkout: every build names its binary "driver"
ROOT_KEY = hashlib.sha256(str(ROOT).encode()).hexdigest()[:8]
sys.path.insert(0, str(ROOT / "tests"))
from check_mutations import B  # noqa: E402
from database import database_url  # noqa: E402

UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
RUST = next(iter(sorted((Path.home() / ".rustup" / "toolchains").glob("stable-*/bin"))), Path.home() / ".cargo" / "bin")
ENV = {**os.environ, "PATH": f"{RUST}:{os.environ['PATH']}",
       "CARGO_TARGET_DIR": str(Path(tempfile.gettempdir()) / f"sic-cargo-target-{ROOT_KEY}")}
EXAMPLE = ROOT / "examples" / "shopping-list"
TARGETS = ("typescript", "rust")
SIC = [UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python",
       "python", str(ROOT / "tools" / "sic.py")]


def sh(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, env=ENV, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def build(project: Path, target: str):
    return sh(SIC + ["build", str(project), target])


def run_tests(project: Path, target: str, url: str | None = None):
    """The examples, on the memory store, or on Postgres when url is given."""
    out = project / ".sic" / "build" / target
    env = {**ENV, "SIC_DATABASE_URL": url} if url else {k: v for k, v in ENV.items() if k != "SIC_DATABASE_URL"}
    if target == "typescript":
        cmd = ["node", "--test"]
    else:
        cmd = ["cargo", "test", "--quiet"] + (["--features", "postgres"] if url else [])
    r = subprocess.run(cmd, cwd=out, env=env, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def copy(project: Path) -> Path:
    tmp = Path(tempfile.mkdtemp()) / project.name
    tmp.mkdir()
    for part in ("spec", "sic.lock", "project.yaml"):
        src = project / part
        (shutil.copytree if src.is_dir() else shutil.copy)(src, tmp / part)
    return tmp


def main() -> int:
    bad = 0
    project = copy(EXAMPLE)
    for target in TARGETS:
        hashes = []
        for _ in range(2):
            code, out = build(project, target)
            if code:
                print(f"FAIL build {target}\n{out}")
                return 1
            # the build's digest, wherever it is in the output (uv may print after it)
            hashes.append((re.findall(r"sha256:[0-9a-f]+", out) or [out.strip()[-80:]])[-1])
        same = hashes[0] == hashes[1]
        bad += not same
        print(f"{'OK  ' if same else 'FAIL'} {target}: two builds, {hashes[0]}{'' if same else ' != ' + hashes[1]}")
    out_ts = project / ".sic" / "build" / "typescript"
    code, out = sh(["npm", "install", "--no-audit", "--no-fund", "--silent"], cwd=out_ts)
    code, out = sh(["npx", "tsc", "-p", "."], cwd=out_ts)
    bad += bool(code)
    print(f"{'FAIL' if code else 'OK  '} typescript: tsc strict" + (f"\n{out}" if code else ""))
    url = database_url()
    for target in TARGETS:
        for store, u in (("memory", None), ("postgres", url)):
            if store == "postgres" and not u:
                print(f"SKIP {target}: examples on postgres (no Docker, no SIC_DATABASE_URL)")
                continue
            code, out = run_tests(project, target, u)
            bad += bool(code)
            print(f"{'FAIL' if code else 'OK  '} {target}: examples pass on {store}" + (f"\n{out[-2000:]}" if code else ""))

    # the gate, with the packages just installed
    env = {**ENV, "SIC_NODE_MODULES": str(out_ts / "node_modules")}
    if url:
        env["SIC_DATABASE_URL"] = url
    tmp = Path(tempfile.mkdtemp())
    shopping = copy(EXAMPLE)
    shutil.copy(ROOT / "tests" / "sql" / "probes.md", shopping / "spec" / "probes.md")
    shutil.copytree(ROOT / "examples" / "meeting-rooms", tmp / "meeting-rooms", ignore=shutil.ignore_patterns(".sic"))
    for gated in (shopping, tmp / "meeting-rooms"):
        r = subprocess.run(SIC + ["verify", str(gated)], env=env, capture_output=True, text=True)
        out = r.stdout + r.stderr
        bad += bool(r.returncode)
        summary = next((l for l in reversed(out.splitlines()) if " sessions, seed " in l), out.strip()[-200:])
        print(f"{'FAIL' if r.returncode else 'OK  '} verify {gated.name}: {summary}" + (f"\n{out[-4000:]}" if r.returncode else ""))
    shutil.rmtree(tmp)
    shutil.rmtree(shopping.parent)
    shutil.rmtree(project.parent)
    if url:
        code, out = sh([sys.executable, str(ROOT / "tests" / "check_sql.py")])
        bad += bool(code)
        print(f"{'FAIL' if code else 'OK  '} postgres: reads in SQL match the interpreter ({out.strip().splitlines()[-1] if out.strip() else ''})"
              + (f"\n{out[-2000:]}" if code else ""))
        code, out = sh([sys.executable, str(ROOT / "tests" / "check_drizzle.py")])
        bad += bool(code)
        print(f"{'FAIL' if code else 'OK  '} drizzle: the app's queries and deletions match the interpreter ({out.strip().splitlines()[-1] if out.strip() else ''})"
              + (f"\n{out[-2000:]}" if code else ""))

    code, out = sh(SIC + ["lock", str(EXAMPLE), "--check"])
    bad += bool(code)
    print(f"{'FAIL' if code else 'OK  '} lock --check: the lockfile's fragments pass the gate"
          + (f"\n{out[-2000:]}" if code else f" ({'; '.join(l.split(': ', 1)[0][5:] + ': ' + l.split(': ', 1)[1] for l in out.strip().splitlines())})"))

    code, out = sh([sys.executable, str(ROOT / "tests" / "check_telemetry.py")])
    bad += bool(code)
    print(out.rstrip())

    code, out = sh([sys.executable, str(ROOT / "tests" / "check_autofix.py")])
    bad += bool(code)
    print(out.rstrip())

    code, out = sh([sys.executable, str(ROOT / "tests" / "check_upgrade.py")])
    bad += bool(code)
    print(out.rstrip())

    for f, old, new, _ in B:
        project = copy(EXAMPLE)
        p = project / "spec" / f
        p.write_text(p.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8")
        results = []
        for target in TARGETS:
            code, out = build(project, target)
            if code:
                results.append(f"{target}: build stops ({'E0501' if 'E0501' in out else out.strip()[:80]})")
                noticed = "E0501" in out
            else:
                code, out = run_tests(project, target)
                noticed = code != 0
                results.append(f"{target}: {'an example fails' if noticed else 'all examples pass'}")
            bad += not noticed
        shutil.rmtree(project.parent)
        ok = all("all examples pass" not in r and "E0501" in r or "fails" in r for r in results)
        print(f"{'OK  ' if ok else 'MISS'} {f}: {new.strip()[:50]!r} | " + " || ".join(results))
    print("problems:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
