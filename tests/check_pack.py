"""A pack sic has never heard of goes through the same gates (docs/targets.md).

How a target builds, runs the spec's examples and starts its driver is the pack's to
say: sic runs what the pack declares and does not know which pack it is. Here a pack of
the project's own, pyref, is neither TypeScript nor Rust: its "build" is the IR in a
file, its examples and its driver are sic's interpreter in Python. sic build, sic test
and sic verify on the meeting rooms (a project without free logic) must take it like
the official packs; and a pack whose driver gives a wrong answer must fail sic verify,
so that the run is not a check that cannot fail.

The database is a pack too: memdb, a database pack of the project's own, says in
its pack.py what it offers. sic verify must run the examples and the sessions on it, with
its name, when SIC_DATABASE_URL is one of its URLs, say when it is not tested, refuse a URL
it does not take; and sic migrate must say that it writes no migrations.

Usage: python3 tests/check_pack.py   (needs uv)
"""
from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
SIC = [UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python",
       "python", str(ROOT / "tools" / "sic.py")]

PACK = '''"""pyref: a pack for tests/check_pack.py. Its driver is sic's interpreter."""
from __future__ import annotations

import json
import sys
from pathlib import Path

NAME = "pyref"
VERSIONS = {"0.1": {}}
LATEST = "0.1"
PACK = "pyref@0.1"
EXT = "py"
TOOLS = TOOLS_DIR


def use(version: str) -> None:
    global PACK
    PACK = f"{NAME}@{version}"


DRIVER = """import json, os, sys
sys.path.insert(0, %r)
import sic_reference as R
ir = json.load(open("ir.json"))
d = R.Driver(ir, False)
fd = os.environ.get("SIC_DRIVER_OUT")
out = os.fdopen(int(fd), "w", buffering=1) if fd else sys.stdout
out.write(json.dumps({"ready": "sic-driver@0.1", "target": %r}) + "\\\\n")
for line in sys.stdin:
    if line.strip():
        answer = d.line(line)
        WRONG
        out.write(json.dumps(answer) + "\\\\n")
"""

EXAMPLES = """import json, sys
sys.path.insert(0, %r)
import sic_run
outcomes = sic_run.run_examples(json.load(open("ir.json")))
failed = [o for o in outcomes if not o.ok]
for o in failed:
    print(o.example["at"], o.message, file=sys.stderr)
print(f"{len(outcomes) - len(failed)} examples")
sys.exit(1 if failed else 0)
"""


def generate(ir: dict, fragments: dict) -> dict[str, str]:
    return {"ir.json": json.dumps(ir), "driver.py": DRIVER % (TOOLS, PACK), "examples.py": EXAMPLES % TOOLS}


NEEDS: dict[str, str] = {}  # Python is sic's own
KEEP: set[str] = set()
CHECKED = "the IR read back"


def compile(b):
    r = b.sh([sys.executable, "-c", "import json; json.load(open('ir.json'))"])
    return b.errors("python", r.stderr, "python -c ...") if r.returncode else None


def examples(b, env):
    r = b.sh([sys.executable, "examples.py"], env=env)
    return (True, r.stdout.strip()) if r.returncode == 0 else (False, (r.stdout + r.stderr)[-3000:])


def driver(b):
    return [sys.executable, "driver.py"], b.dir


def gate(b):
    return {"compiles": True, "passed": True, "failures": {}, "output": ""}
'''

# a driver that answers one call in ten with the wrong error
WRONG = ('        WRONG\n',
         '        if isinstance(answer, dict) and "error" in answer and len(line) // 7 * 7 == len(line):\\n'
         '            answer = {**answer, "error": "conflict"}\n')


def project(tmp: Path, name: str, pack: str) -> Path:
    p = tmp / name
    shutil.copytree(ROOT / "examples" / "meeting-rooms", p, ignore=shutil.ignore_patterns(".sic", "node_modules", "ui"))
    folder = p / "packs" / "pyref"
    folder.mkdir(parents=True)
    (folder / "generate.py").write_text(pack.replace("TOOLS_DIR", repr(str(ROOT / "tools"))), encoding="utf-8")
    manifest = (p / "project.yaml").read_text(encoding="utf-8").replace("\nui: ui\n", "\n")
    manifest = manifest.replace("  also: typescript@0.2", "  also: pyref@0.1")
    (p / "project.yaml").write_text(manifest + "\npacks:\n  pyref: packs/pyref\n", encoding="utf-8")
    return p


MEMDB = '''"""memdb: a database pack for tests/check_pack.py (pyref keeps its data in memory)."""
NAME = "memdb"
URLS = ("memdb://",)
SEQUENCE = False
MIGRATE = None


def notes(ir):
    return ["memdb: every read is evaluated in memory"]
'''


def with_memdb(p: Path) -> Path:
    (p / "packs" / "memdb").mkdir(parents=True)
    (p / "packs" / "memdb" / "pack.py").write_text(MEMDB, encoding="utf-8")
    manifest = (p / "project.yaml").read_text(encoding="utf-8").replace("database: postgres@0.1", "database: memdb@0.1")
    (p / "project.yaml").write_text(manifest + "  memdb: packs/memdb\n", encoding="utf-8")
    return p


def sic(*args, url: str | None = None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "SIC_DATABASE_URL"}
    if url:
        env["SIC_DATABASE_URL"] = url
    return subprocess.run([*SIC, *args], capture_output=True, text=True, env=env, timeout=1800)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="sic-pack-"))
    bad = 0

    def expect(what: str, ok: bool, detail: str = "") -> None:
        nonlocal bad
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {what}" + ("" if ok else f"\n{detail[-3000:]}"))

    # a name defined twice in a pack's generate.py: the second hides the first (the
    # tooling's driver(b) hid the TypeScript generator's driver(ir, ...))
    twice = []
    for f in sorted((ROOT / "targets").glob("*/generate.py")):
        names = [n.name for n in ast.parse(f.read_text(encoding="utf-8")).body
                 if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
        twice += [f"{f.relative_to(ROOT)}: {n}" for n in sorted(set(names)) if names.count(n) > 1]
    expect("the official packs define each name once", not twice, "\n".join(twice))

    good = project(tmp, "good", PACK.replace("        WRONG\n", ""))
    r = sic("build", str(good), "pyref")
    expect("sic build writes the pack's files", r.returncode == 0
           and (good / ".sic" / "build" / "pyref" / "driver.py").exists(), r.stdout + r.stderr)
    r = sic("verify", str(good), "--target", "pyref", "--sessions", "2", "--steps", "150")
    out = r.stdout + r.stderr
    expect("sic verify builds it, runs its examples and drives it as the pack says",
           r.returncode == 0 and "OK   pyref: build and the IR read back" in out
           and "examples" in out and "OK   pyref/memory: random sessions" in out, out)

    wrong = project(tmp, "wrong", PACK.replace(*WRONG))
    r = sic("verify", str(wrong), "--target", "pyref", "--sessions", "2", "--steps", "150", "--shrink-seconds", "20")
    out = r.stdout + r.stderr
    expect("a driver of that pack that answers a wrong error fails sic verify",
           r.returncode != 0 and "FAIL pyref/memory: random sessions" in out, out)

    db = with_memdb(project(tmp, "memdb", PACK.replace("        WRONG\n", "")))
    r = sic("build", str(db), "pyref")
    out = r.stdout + r.stderr
    expect("sic build says what the database pack has to say", r.returncode == 0
           and "memdb: every read is evaluated in memory" in out, out)
    r = sic("verify", str(db), "--target", "pyref", "--sessions", "1", "--steps", "60", url="memdb://here")
    out = r.stdout + r.stderr
    expect("sic verify runs the examples and the sessions on the database the pack names",
           r.returncode == 0 and "OK   pyref: the spec's examples on memdb" in out
           and "OK   pyref/memdb: random sessions" in out, out)
    r = sic("verify", str(db), "--target", "pyref", "--sessions", "1", "--steps", "20")
    out = r.stdout + r.stderr
    expect("without SIC_DATABASE_URL it says the database is not tested",
           r.returncode == 0 and "SKIP memdb: no SIC_DATABASE_URL" in out, out)
    r = sic("verify", str(db), "--target", "pyref", "--sessions", "1", "--steps", "20", url="postgres://x")
    out = r.stdout + r.stderr
    expect("a URL the database pack does not take fails sic verify",
           r.returncode != 0 and "FAIL memdb: SIC_DATABASE_URL is not a URL the memdb pack takes" in out, out)
    r = sic("migrate", str(db))
    out = r.stdout + r.stderr
    expect("sic migrate says the database pack writes no migrations",
           r.returncode != 0 and "the database pack memdb writes no migrations" in out, out)

    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
