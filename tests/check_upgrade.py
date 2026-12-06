"""The exit criterion of phase 6: a major of the toolchain, adopted by regenerating.

typescript@0.2 is typescript@0.1 with TypeScript 7 (the native compiler), the types of
Node 26 and ES2025. On a copy of examples/shopping-list put on typescript@0.1, `sic
upgrade`, with the test playing the AI where a fragment has to be written again:

  1. upgrade: to typescript@0.2. The lockfile's fragment passes its gate on the new
     version and is carried over (only its header changes); sic verify passes, with
     TypeScript 7.0.2 installed (on Postgres too, with SIC_DATABASE_URL); the manifest
     names typescript@0.2 and the spec does not change; sic build then builds with it;
  2. runtime changed: in a copy of the tools, the 0.2 runtime renames compareText, which
     the fragment imports: the fragment does not compile on 0.2, and the upgrade stops
     naming it, with its brief; written again with the new name in
     .sic/upgrade/typescript@0.2/fragments/, the upgrade run again passes: upgraded, the
     fragment written again;
  3. wrong answer: the same, but the fragment written again is the old one: not
     upgraded, the project byte for byte as before;
  4. pack: in a copy of the tools, 0.2 has a bug (creating a list throws): sic verify
     finds it: not upgraded, the project as before;
  5. refusals: a manifest moved by hand gives E0503 on build; a version the pack does not
     have exits 2; the version the project already has, 0 with nothing to do.

Usage: python3 tests/check_upgrade.py   (needs uv, node and npm)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
PYTHON = [UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python", "python"]
EXAMPLE = ROOT / "examples" / "shopping-list"
LOCK = Path("sic.lock") / "typescript" / "OrderForShopping.ts"
OLD, NEW = "typescript@0.1", "typescript@0.2"

# A copy of the tools whose 0.2 differs: the generator's output is changed after the fact.
RENAMED = '''

_sic_generate = generate


def generate(ir, fragments, native=frozenset()):  # injected by check_upgrade: 0.2 renames a helper of the runtime
    import re
    files = _sic_generate(ir, fragments, native=native)
    if PACK == "typescript@0.2":
        for rel in files:
            if not rel.startswith("logic/"):
                files[rel] = re.sub(r"\\bcompareText\\b", "compareTextCaseless", files[rel])
    return files
'''
FAULT = '''

_sic_generate = generate


def generate(ir, fragments, native=frozenset()):  # injected by check_upgrade: a bug of 0.2
    files = _sic_generate(ir, fragments, native=native)
    if PACK == "typescript@0.2":
        lines = files["app.ts"].split("\\n")
        i = next(i for i, l in enumerate(lines) if l.startswith("export async function CreateShoppingListThen<"))
        lines.insert(i + 1, '  throw new Error("injected by check_upgrade");')
        files["app.ts"] = "\\n".join(lines)
    return files
'''


def run(cmd: list[str]) -> tuple[int, str]:
    rust = next(iter(sorted((Path.home() / ".rustup" / "toolchains").glob("stable-*/bin"))), Path.home() / ".cargo" / "bin")
    env = {**os.environ, "PATH": f"{rust}:{os.environ['PATH']}"}
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def tools(tmp: Path, name: str, patch: str | None) -> Path:
    if patch is None:
        return ROOT
    root = tmp / name
    for part in ("tools", "targets", "docs"):
        shutil.copytree(ROOT / part, root / part, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
    g = root / "targets" / "typescript" / "generate.py"
    g.write_text(g.read_text(encoding="utf-8") + patch, encoding="utf-8")
    return root


def at(project: Path, pack: str) -> None:
    """The project put on a version of the typescript pack by hand: manifest and lockfile."""
    m = project / "project.yaml"
    m.write_text(re.sub(r"typescript@0\.\d+", pack, m.read_text(encoding="utf-8")), encoding="utf-8")
    lock = project / LOCK
    lock.write_text(re.sub(r"target=typescript@0\.\d+", f"target={pack}", lock.read_text(encoding="utf-8")), encoding="utf-8")


def snapshot(project: Path) -> dict[str, bytes]:
    files = [project / "project.yaml", *sorted((project / "spec").rglob("*")), *sorted((project / "sic.lock").rglob("*"))]
    return {str(f.relative_to(project)): f.read_bytes() for f in files if f.is_file()}


def copy(tmp: Path, name: str) -> Path:
    project = tmp / "projects" / name
    shutil.copytree(EXAMPLE, project, ignore=shutil.ignore_patterns(".sic"))
    at(project, OLD)
    return project


def upgrade(root: Path, project: Path, pack: str, *more: str) -> tuple[int, str]:
    return run(PYTHON + [str(root / "tools" / "sic.py"), "upgrade", str(project), pack, *more])


def told(out: str) -> list[str]:
    keep = ("...", "UPGRADED", "NOT", "OK", "FAIL", "ok", "     toolchain", "     the generated")
    return [l for l in out.splitlines() if l.startswith(keep) and "sessions," not in l][:14]


def main() -> int:
    tmp = Path(tempfile.mkdtemp())
    original = (EXAMPLE / LOCK).read_text(encoding="utf-8")
    body = original.split("\n", 2)[2]
    postgres = bool(os.environ.get("SIC_DATABASE_URL"))
    results = []

    # 1. the real upgrade
    p = copy(tmp, "upgrade")
    spec = {k: v for k, v in snapshot(p).items() if k.startswith("spec")}
    code, out = upgrade(ROOT, p, NEW)
    problems = []
    if code != 0 or f"UPGRADED {OLD} -> {NEW}; fragments: 1 carried over" not in out:
        problems.append(f"exit {code}, expected UPGRADED with the fragment carried over\n{out[-3000:]}")
    if "app: typescript@0.2" not in (p / "project.yaml").read_text(encoding="utf-8"):
        problems.append("the manifest does not name typescript@0.2")
    lock = (p / LOCK).read_text(encoding="utf-8")
    if f"target={NEW}" not in lock or lock.split("\n", 2)[2] != body:
        problems.append("the fragment is not the same with target=typescript@0.2 in its header")
    if {k: v for k, v in snapshot(p).items() if k.startswith("spec")} != spec:
        problems.append("the spec changed")
    tsc = p / ".sic" / "upgrade" / NEW / "project" / ".sic" / "verify" / "typescript" / "node_modules" / "typescript"
    version = json.loads((tsc / "package.json").read_text(encoding="utf-8"))["version"] if tsc.exists() else None
    if version != "7.0.2":
        problems.append(f"sic verify ran with TypeScript {version}, not 7.0.2")
    if postgres and "on postgres" not in out:
        problems.append("sic verify did not run on Postgres")
    c2, built = run(PYTHON + [str(ROOT / "tools" / "sic.py"), "build", str(p), "typescript"])
    if c2 != 0 or f"{NEW}:" not in built:
        problems.append(f"sic build after the upgrade: {built.strip()}")
    results.append(("upgrade" + (" (verify on memory and Postgres)" if postgres else ""), problems, told(out)))

    # 2. and 3. the runtime of 0.2 renames a helper the fragment uses
    renamed = tools(tmp, "renamed", RENAMED)
    for name, fragment, upgraded in (("runtime changed", body.replace("compareText", "compareTextCaseless"), True),
                                     ("wrong answer", body, False)):
        p = copy(tmp, name.replace(" ", "-"))
        before = snapshot(p)
        code, out = upgrade(renamed, p, NEW, "--sessions", "1")
        problems = []
        brief = p / ".sic" / "upgrade" / NEW / "briefs" / "OrderForShopping.md"
        if code != 1 or "NOT UPGRADED OrderForShopping do not pass" not in out or not brief.exists():
            problems.append(f"exit {code}, expected NOT UPGRADED naming the fragment, with its brief\n{out[-3000:]}")
        written = p / ".sic" / "upgrade" / NEW / "fragments" / "OrderForShopping.ts"
        written.parent.mkdir(parents=True, exist_ok=True)
        written.write_text(fragment, encoding="utf-8")  # the AI writes it for 0.2
        code, more = upgrade(renamed, p, NEW, "--sessions", "1")
        out += more
        if upgraded:
            if code != 0 or "1 written again (OrderForShopping)" not in out:
                problems.append(f"exit {code}, expected UPGRADED with the fragment written again\n{out[-3000:]}")
            lock = (p / LOCK).read_text(encoding="utf-8")
            if f"target={NEW}" not in lock or "compareTextCaseless" not in lock:
                problems.append("the lockfile does not have the fragment written again for typescript@0.2")
        else:
            if code != 1 or "NOT UPGRADED OrderForShopping" not in more:
                problems.append(f"exit {code}, expected NOT UPGRADED for the fragment\n{out[-3000:]}")
            if snapshot(p) != before:
                problems.append("the project changed")
        results.append((name, problems, told(out)))

    # 4. 0.2 has a bug: the verification gate finds it
    p = copy(tmp, "pack")
    before = snapshot(p)
    code, out = upgrade(tools(tmp, "fault", FAULT), p, NEW, "--sessions", "1")
    problems = []
    if code != 1 or f"NOT UPGRADED {NEW} does not pass the verification gate" not in out:
        problems.append(f"exit {code}, expected NOT UPGRADED by the verification gate\n{out[-3000:]}")
    if snapshot(p) != before:
        problems.append("the project changed")
    results.append(("pack", problems, told(out)))

    # 5. refusals
    p = copy(tmp, "refusals")
    problems, said = [], []
    m = p / "project.yaml"
    m.write_text(m.read_text(encoding="utf-8").replace(OLD, NEW), encoding="utf-8")
    code, out = run(PYTHON + [str(ROOT / "tools" / "sic.py"), "build", str(p), "typescript"])
    if code != 1 or "E0503" not in out or "sic upgrade" not in out:
        problems.append(f"a manifest moved by hand: exit {code}, expected E0503\n{out}")
    said.append(next((l.split(": ", 1)[1] for l in out.splitlines() if "E0503" in l), out.strip())[:150])
    at(p, OLD)
    code, out = upgrade(ROOT, p, "typescript@0.9")
    if code != 2 or "no version 0.9" not in out:
        problems.append(f"an unknown version: exit {code}, expected 2\n{out}")
    said.append(out.strip())
    code, out = upgrade(ROOT, p, OLD)
    if code != 0 or "already builds with" not in out:
        problems.append(f"the same version: exit {code}, expected 0\n{out}")
    said.append(out.strip())
    results.append(("refusals", problems, said))

    bad = 0
    for name, problems, said in results:
        bad += bool(problems)
        print(f"{'FAIL' if problems else 'OK  '} {name}" + "".join("\n  " + x for x in problems))
        if not problems:
            print("".join(f"       {line}\n" for line in said), end="")
    shutil.rmtree(tmp)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
