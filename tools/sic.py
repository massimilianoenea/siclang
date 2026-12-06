"""SicLang command line (phase 1 prototype).

  sic.py check <project>        language checks, plus E0412/E0413 on the logic
  sic.py ir <project> [-o FILE] write the IR (default <project>/.sic/ir.json)
  sic.py test <project>         run the examples on the reference interpreter
  sic.py test <project> --screens [--driver NAME]
                                     run them through the project's UI (ui@0.1: the map
                                     ui/screens.yaml and the data-sic marks), in a
                                     browser, on the project's backend (one of its
                                     drivers, default the first, which serves its
                                     transport), against the same calls to the
                                     interpreter. See tools/sic_ui_gate.py
  sic.py canvas <project> [-o FILE] [--driver NAME]
                                     the screens to review, in the states of the spec's
                                     examples, before and after each action, at desktop
                                     and phone widths, with each element's stable name:
                                     one HTML file (.sic/canvas.html). See
                                     tools/sic_canvas.py
  sic.py design <project> "<request>"
  sic.py design <project> --check [--canvas] [--driver NAME] | --accept | --discard
                                     a change to the UI, asked in words and made by the
                                     AI in ui/: "<request>" keeps the UI as it is aside
                                     and writes the brief (.sic/design/brief.md);
                                     --check runs the UI's check and the screens' gate on
                                     the change (--canvas: the screens before and after);
                                     --accept keeps a change that passed, --discard puts
                                     the UI back. See tools/sic_design.py
  sic.py build <project> <target>
                                     generate the code of one target pack (typescript, rust)
                                     into <project>/.sic/build/<target>, with the pack's
                                     version the manifest names (else its latest);
                                     deterministic: free logic comes from
                                     <project>/sic.lock
  sic.py migrate <project> [--name NAME] [--rename A=B]... [--drop X]... [--check]
                                     write the next migration of the database in
                                     <project>/migrations: the SQL from the schema of the
                                     last one (migrations/schema.json) to the schema the
                                     spec asks for. What the spec cannot say comes from
                                     --rename (Entity=New, Entity.field=new,
                                     Entity.field.value=new) and --drop (Entity,
                                     Entity.field). --check: exit 1 if one is due. See
                                     tools/sic_migrate.py
  sic.py lock <project> [--target T]... [--logic NAME]... [--check] [--cases N]
  sic.py lock <project> --brief NAME [--target T]
                                     lock the free-logic fragments the AI wrote in the
                                     lockfile (sic.lock/<target>/<name>.<ext>): each new
                                     or changed one goes through its gate (compiled, then
                                     run on generated cases against the guarantees) and
                                     gets its header only if it passes. --check: the
                                     locked ones go through the gate too. --brief: what
                                     the AI needs to write one. See tools/sic_lock.py
  sic.py verify <project> [--target T]... [--sessions N] [--steps N] [--seed S]
                       [--shrink-seconds N] [--driver NAME]... [--cases N]
                                     the verification gate: every target built with its
                                     driver (sic-driver@0.1), the examples in each, and
                                     random sessions against the reference interpreter, with the
                                     properties of the rules; a failure is shrunk to an
                                     example for the spec. Postgres too with
                                     SIC_DATABASE_URL. With `backend:` in project.yaml
                                     (the project's own code, tools/sic_backend.py): its
                                     build, then for each of its drivers (--driver: only
                                     those) every example of the spec, the logic's cases
                                     (--cases each) and the random sessions, with calls
                                     run together. See tools/sic_verify.py
  sic.py explain <project> [target] [--build DIR] [FILE]
                                     the spec lines behind the generated code a stack
                                     trace, a panic or a log names (FILE, or stdin),
                                     through the build's sic.map.json. See
                                     tools/sic_map.py
  sic.py fix <project> INCIDENT [--check] [--driver NAME] [--cases N] [--shrink-seconds N]
                                     from an incident (sic-incident/0.1) to a
                                     fix: reproduced on the interpreter and on the
                                     project's backend through one of its drivers
                                     (default the first), shrunk, and told apart: a
                                     broken guarantee or a failure of a logic, or another
                                     bug of the backend, is the project's code for the AI
                                     to write again, and --check checks the fix (the
                                     incident replayed on a fresh build, and a logic's
                                     cases through the driver); a gap in the spec is
                                     written up for a person. See tools/sic_fix.py
  sic.py upgrade <project> <pack>[@<version>] [--cases N] [--sessions N] [--steps N]
                       [--seed S] [--shrink-seconds N]
                                     move the project to another version of a target
                                     pack (a new toolchain): on a copy, the manifest
                                     changed, each fragment of the lockfile tried on the
                                     new version with its gate (the AI writes again the
                                     ones that fail, and upgrade runs again), then sic
                                     verify; the project changes only if everything
                                     passes. See tools/sic_upgrade.py

  sic.py --version                   the toolchain's version

Every command takes --locked: the packs come from sic.lock/packs.txt as it is, and a lock
that project.yaml no longer matches stops the command instead of being written again
(for CI). SIC_DEBUG=1 shows the traceback of an error.

Run it through uv:
  uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python \\
      python tools/sic.py test examples/shopping-list
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import validate_spec  # noqa: E402


def keep_out(project: Path) -> None:
    """.sic/ holds builds, incidents with the data of real requests and screenshots: a
    .gitignore in it keeps all of it out of the project's repository."""
    sic = project / ".sic"
    ignore = sic / ".gitignore"
    if not ignore.exists():
        try:
            sic.mkdir(exist_ok=True)
            ignore.write_text("# written by sic: builds, incidents (with personal data), screenshots\n*\n", encoding="utf-8")
        except OSError:
            pass


def load(project: Path):
    if not any((project / "spec").rglob("*.md")):
        print(f"no Markdown files in {project / 'spec'}")
        sys.exit(2)
    import sic_packs

    sic_packs.check_toolchain(project)
    a = validate_spec.analyse(project)
    ir = None
    if a.model is not None and not a.report.errors:
        import sic_ir

        ir = sic_ir.lower(a)
    return a, ir


def cmd_check(project: Path) -> int:
    a, ir = load(project)
    extra = []
    if ir is not None:
        import sic_run

        problems = sic_run.check_logic(ir)
        for at, code, msg in problems:
            line = f"{at}: {'warning' if code.startswith('W') else 'error'}: {code} {msg}"
            (a.report.warnings if code.startswith("W") else a.report.errors).append(line)
        extra.append(f"logic checked for ambiguity: {len(ir['logic'])}")
        import sic_ui

        ui, problems = sic_ui.load(project)
        if ui is not None:
            problems += sic_ui.check(ir, ui)
        for at, code, msg in problems:
            a.report.errors.append(f"{at}: error: {code} {msg}")
        if ui is not None:
            extra.append(f"screens of the UI checked against the spec: {len(ui.screens)}")
    validate_spec.print_report(a, extra)
    return 1 if a.report.errors else 0


def cmd_ir(project: Path, out: Path | None) -> int:
    a, ir = load(project)
    if ir is None:
        validate_spec.print_report(a)
        return 1
    import sic_backend

    out = sic_backend.write_ir(ir, out or project / sic_backend.IR_FILE)
    print(f"IR written to {out} ({len(ir['operations'])} operations, {len(ir['examples'])} examples)")
    return 0


def cmd_test(project: Path) -> int:
    a, ir = load(project)
    if ir is None:
        validate_spec.print_report(a)
        return 1
    import sic_run

    failed = 0
    for o in sic_run.run_examples(ir):
        mark = "ok  " if o.ok else "FAIL"
        print(f"{mark} {o.example['at']}  {o.example['name']}")
        if not o.ok:
            failed += 1
            print(f"     {o.message}")
    total = len(ir["examples"])
    print(f"\n{total - failed} passed, {failed} failed")
    return 1 if failed else 0


def ui_ready(project: Path, out=print):
    """(the UI's map, the IR) when the map passes its check and the UI its own (its
    `check` command, such as a type check); None after printing why not."""
    import subprocess

    import sic_ui

    a, ir = load(project)
    if ir is None:
        validate_spec.print_report(a)
        return None
    ui, problems = sic_ui.load(project)
    if ui is None and not problems:
        out(f"{project} has no UI: project.yaml names none (ui: <folder>)")
        return None
    problems += sic_ui.check(ir, ui) if ui else []
    if problems:
        out(sic_ui.problems_text(problems))
        return None
    if ui.install and not (ui.folder / "node_modules").exists():
        if subprocess.run(ui.install, cwd=ui.folder).returncode != 0:
            return None
    if ui.check:
        r = subprocess.run(ui.check, cwd=ui.folder, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            out(f"the UI does not pass its check ({' '.join(ui.check)}):\n{(r.stdout + r.stderr)[-3000:]}")
            return None
    return ui, ir


def cmd_test_screens(project: Path, args: list[str]) -> int:
    """The examples run through the project's UI (tools/sic_ui_gate.py)."""
    import argparse

    import sic_ui_gate

    p = argparse.ArgumentParser(prog="sic.py test <project> --screens")
    p.add_argument("--screens", action="store_true")
    p.add_argument("--driver", help="the backend's driver that serves the screens (default: the first)")
    o = p.parse_args(args)
    ready = ui_ready(project)
    if ready is None:
        return 1
    ui, ir = ready
    return sic_ui_gate.run_gate(project, ir, ui, out=lambda s: print(s, flush=True), driver=o.driver)


ROOT = Path(__file__).resolve().parent.parent
EXT = {"typescript": "ts", "rust": "rs"}


def logic_hash(decl: dict) -> str:
    """What a free-logic fragment depends on: signature, requires, guarantees."""
    import hashlib

    basis = {
        # where the lines are does not count: moving the logic in its file changes nothing
        "input": {k: {f: x for f, x in v.items() if f != "at"} for k, v in decl["input"].items()},
        "output": decl["output"],
        "requires": {k: v["src"] for k, v in decl["requires"].items()},
        "guarantees": {k: v["src"] for k, v in decl["guarantees"].items()},
    }
    text = json.dumps(basis, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:16]


def pack_version(ir: dict, target: str, versions) -> str:
    """The version of a target pack a project builds with: the one its manifest names
    (in any role: app, database, ...), or the pack's latest when it names none."""
    named = [v.split("@", 1)[1] for v in (ir["project"].get("targets") or {}).values()
             if isinstance(v, str) and v.startswith(target + "@")]
    if not named:
        return list(versions)[-1]
    if named[0] not in versions:
        raise SystemExit(f"the manifest asks for {target}@{named[0]}; the {target} pack has "
                         f"{', '.join(target + '@' + v for v in versions)}")
    return named[0]


def load_pack(target: str, ir: dict | None = None, version: str | None = None, *,
              project: Path | None = None, lock: bool = True):
    """A target pack's generator (<pack>/generate.py), set to a version: the one given,
    else the one the project's manifest names, else the latest. The pack comes from the
    project, a checkout of SicLang or the cache (tools/sic_packs.py); lock: False when the
    version is only being tried (sic upgrade), so the project's lock stays as it is."""
    import importlib.util

    import sic_packs

    named = sic_packs.targets(project, ir).get(target) if (project or ir) else None
    folder = sic_packs.locate(target, version or named, project, lock=lock)
    sys.path.insert(0, str(ROOT / "targets" / "driver"))  # the driver's contract, part of the toolchain
    spec = importlib.util.spec_from_file_location(f"sic_target_{target}", folder / "generate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    EXT.setdefault(target, getattr(mod, "EXT", target))
    mod.use(version or (pack_version(ir, target, mod.VERSIONS) if ir else mod.LATEST))
    return mod


def default_targets(project: Path, ir: dict) -> list[str]:
    """The target packs a command works on when none is given: those the manifest names,
    else the official ones."""
    import sic_packs

    return sorted(sic_packs.targets(project, ir)) or sorted(EXT)


def read_lock(project: Path, ir: dict, target: str, pack: str) -> tuple[dict, list[str]]:
    """Fragments of free logic for one target, checked against the spec: locked by sic
    lock (its gate passed) for this spec, this pack, and this very text."""
    import sic_lock

    fragments, problems = {}, []
    for name, decl in sorted(ir["logic"].items()):
        path = project / "sic.lock" / target / f"{name}.{EXT[target]}"
        rel = path.relative_to(project)
        want = logic_hash(decl)
        if not path.exists():
            problems.append(f"{decl['at']}: error: E0502 no {target} implementation of {name} in "
                            f"the lockfile ({rel}): write it (sic lock {project} --brief {name} --target "
                            f"{target}), then run sic lock")
            continue
        text = path.read_text(encoding="utf-8")
        header = next((l for l in text.splitlines()[:5] if "sic-lock" in l), "")
        fields = dict(part.split("=", 1) for part in header.split() if "=" in part)
        if fields.get("spec") == want and fields.get("logic") == name and fields.get("target", "").split(
                "@")[0] == pack.split("@")[0] and fields.get("target") != pack:
            problems.append(f"{decl['at']}: error: E0503 the lockfile's {target} implementation of "
                            f"{name} is for {fields.get('target')}, the project builds with {pack}: "
                            f"run sic upgrade {project} {pack}")
            continue
        if fields.get("spec") != want or fields.get("target") != pack or fields.get("logic") != name:
            problems.append(f"{decl['at']}: error: E0501 the lockfile's {target} implementation of "
                            f"{name} is not locked for this version of the spec (has {fields.get('spec')}, "
                            f"needs {want}, target {pack}): check it against the spec, then run sic lock")
            continue
        if fields.get("body") != sic_lock.body_hash(text):
            problems.append(f"{decl['at']}: error: E0504 the lockfile's {target} implementation of "
                            f"{name} ({rel}) changed after its gate passed: run sic lock")
            continue
        fragments[name] = text
    return fragments, problems


def cmd_build(project: Path, target: str) -> int:
    import shutil

    a, ir = load(project)
    if ir is None:
        validate_spec.print_report(a)
        return 1
    mod = load_pack(target, ir, project=project)
    fragments, problems = read_lock(project, ir, target, mod.PACK)
    if problems:
        print("\n".join(problems))
        return 1
    import sic_native

    files = sic_native.files(project, ir, target, mod, fragments)
    import sic_migrate

    warning = sic_migrate.stale(project, ir)
    if warning:
        print(warning)
    import sic_packs

    db = sic_packs.database_pack(project, ir)
    # what the database pack has to say about this spec (postgres: the reads it cannot evaluate)
    for line in (db.notes(ir) if db is not None and hasattr(db, "notes") else []):
        print(line, file=sys.stderr)
    out = project / ".sic" / "build" / target
    if out.exists():
        keep = {"node_modules", "target", "package-lock.json", "Cargo.lock", "test-results"}
        for child in out.iterdir():
            if child.name not in keep:
                shutil.rmtree(child) if child.is_dir() else child.unlink()
    for rel, content in sorted(files.items()):
        sic_native.write(out / rel, content)
    import hashlib

    digest = hashlib.sha256()
    for rel, content in sorted(files.items()):
        digest.update(rel.encode() + b"\0" + (content if isinstance(content, bytes) else content.encode()) + b"\0")
    lines = sum(c.count("\n") for c in files.values() if isinstance(c, str))
    print(f"{mod.PACK}: {len(files)} files, {lines} lines in {out} (sha256:{digest.hexdigest()[:16]})")
    write_api_schema(project, ir)
    return 0


def write_api_schema(project: Path, ir: dict) -> None:
    """The calls of the service in JSON Schema, the same for every target (D41)."""
    import json

    sys.path.insert(0, str(ROOT / "targets" / "driver"))
    import api_schema as schema

    path = project / ".sic" / "build" / schema.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(schema.api(ir), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def cmd_fix(project: Path, args: list[str]) -> int:
    import argparse

    import sic_fix

    p = argparse.ArgumentParser(prog="sic.py fix <project>")
    p.add_argument("incident", type=Path, help="an incident (sic-incident/0.1), as the project kept it")
    p.add_argument("--check", action="store_true", help="check the backend fixed for the incident")
    p.add_argument("--driver", help="the backend's driver to replay it on (default: the first)")
    p.add_argument("--cases", type=int, default=40, help="with --check: the cases of the logic it names")
    p.add_argument("--shrink-seconds", type=float, default=120)
    o = p.parse_args(args)
    a, ir = load(project)
    if ir is None:
        validate_spec.print_report(a)
        return 1
    return sic_fix.fix(project, ir, o.incident, n_cases=o.cases, shrink_seconds=o.shrink_seconds, check=o.check,
                       driver=o.driver)


def cmd_lock(project: Path, args: list[str]) -> int:
    import argparse

    import sic_lock

    p = argparse.ArgumentParser(prog="sic.py lock <project>")
    p.add_argument("--target", action="append")
    p.add_argument("--logic", action="append")
    p.add_argument("--check", action="store_true", help="the locked fragments go through the gate too")
    p.add_argument("--brief", metavar="NAME", help="what the AI needs to write the fragment of NAME")
    p.add_argument("--cases", type=int, default=40)
    o = p.parse_args(args)
    a, ir = load(project)
    if ir is None:
        validate_spec.print_report(a)
        return 1
    targets = o.target or default_targets(project, ir)
    if o.brief:
        for target in targets:
            print(sic_lock.brief_of(project, ir, o.brief, target))
        return 0
    return sic_lock.lock(project, ir, targets, logic=o.logic, check=o.check, n_cases=o.cases)


def cmd_design(project: Path, args: list[str]) -> int:
    import argparse

    import sic_design

    p = argparse.ArgumentParser(prog="sic.py design <project>")
    p.add_argument("request", nargs="?", help="the change to the UI, in words: opens it")
    p.add_argument("--check", action="store_true", help="check the change made in ui/")
    p.add_argument("--canvas", action="store_true", help="with --check: the screens before and after")
    p.add_argument("--accept", action="store_true", help="keep the change that passed its check")
    p.add_argument("--discard", action="store_true", help="put the UI back as it was")
    p.add_argument("--driver", help="with --check: the backend's driver that serves the screens (default: the first)")
    o = p.parse_args(args)
    if o.accept or o.discard:
        return sic_design.accept(project) if o.accept else sic_design.discard(project)
    a, ir = load(project)
    if ir is None:
        validate_spec.print_report(a)
        return 1
    if o.check:
        r = sic_design.check(project, ir, canvas=o.canvas, driver=o.driver)
        sic_design.report(r, project)
        return 0 if r.status == "passed" else 1
    if not o.request:
        p.error("the request is missing (or --check, --accept, --discard)")
    return sic_design.begin(project, ir, o.request)


def cmd_migrate(project: Path, args: list[str]) -> int:
    import argparse

    import sic_migrate

    p = argparse.ArgumentParser(prog="sic.py migrate <project>")
    p.add_argument("--name", help="what the migration does, in a few words (its file name)")
    p.add_argument("--rename", action="append", default=[], metavar="A=B",
                   help="Entity=New, Entity.field=new (the entity's new name) or Entity.field.value=new")
    p.add_argument("--drop", action="append", default=[], metavar="X", help="Entity or Entity.field, and its data")
    p.add_argument("--check", action="store_true", help="write nothing: exit 1 if a migration is due")
    o = p.parse_args(args)
    return sic_migrate.run(project, o.name, o.rename, o.drop, o.check)


def cmd_upgrade(project: Path, args: list[str]) -> int:
    import argparse
    import os

    import sic_upgrade

    p = argparse.ArgumentParser(prog="sic.py upgrade <project>")
    p.add_argument("pack", help="the target pack, with the version to move to (typescript@0.2) or "
                                "without (its latest)")
    p.add_argument("--cases", type=int, default=40)
    p.add_argument("--sessions", type=int, default=3)
    p.add_argument("--steps", type=int, default=300)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--shrink-seconds", type=float, default=120)
    o = p.parse_args(args)
    a, ir = load(project)
    if ir is None:
        validate_spec.print_report(a)
        return 1
    return sic_upgrade.upgrade(project, ir, o.pack, n_cases=o.cases, sessions=o.sessions, steps=o.steps,
                               seed=o.seed, database=os.environ.get("SIC_DATABASE_URL"),
                               shrink_seconds=o.shrink_seconds, out=lambda line="": print(line, flush=True))


def cmd_verify(project: Path, args: list[str]) -> int:
    import argparse
    import os

    import sic_verify

    p = argparse.ArgumentParser(prog="sic.py verify <project>")
    p.add_argument("--target", action="append")
    p.add_argument("--sessions", type=int, default=3)
    p.add_argument("--steps", type=int, default=300)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--shrink-seconds", type=float, default=120)
    p.add_argument("--driver", action="append", help="with backend: only this driver (one or more)")
    p.add_argument("--cases", type=int, default=40, help="with backend: the cases of each logic block")
    o = p.parse_args(args)
    a, ir = load(project)
    if ir is None:
        validate_spec.print_report(a)
        return 1
    import sic_backend

    backend = sic_backend.read(project)
    if backend is not None:
        return sic_verify.verify_backend(project, ir, backend, drivers=o.driver, sessions=o.sessions, steps=o.steps,
                                         seed=o.seed, shrink_seconds=o.shrink_seconds, cases=o.cases,
                                         out=lambda line: print(line, flush=True))
    return sic_verify.verify(project, ir, o.target or default_targets(project, ir)[::-1], sessions=o.sessions,
                             steps=o.steps, seed=o.seed, database=os.environ.get("SIC_DATABASE_URL"),
                             shrink_seconds=o.shrink_seconds, out=lambda line: print(line, flush=True))


def cmd_explain(project: Path, args: list[str]) -> int:
    import argparse

    import sic_map

    p = argparse.ArgumentParser(prog="sic.py explain <project>")
    p.add_argument("target", nargs="?", choices=sorted(EXT))
    p.add_argument("--build", type=Path, help="the build directory (default <project>/.sic/build/<target>)")
    p.add_argument("file", nargs="?", type=Path, help="the text to read (default stdin)")
    o = p.parse_args(args)
    dirs = [o.build] if o.build else [project / ".sic" / "build" / t for t in ([o.target] if o.target else sorted(EXT))]
    maps = [json.loads((d / sic_map.MAP).read_text(encoding="utf-8")) for d in dirs if (d / sic_map.MAP).exists()]
    if not maps:
        print(f"no {sic_map.MAP} in {', '.join(map(str, dirs))}: run sic build first")
        return 2
    text = o.file.read_text(encoding="utf-8") if o.file else sys.stdin.read()
    lines = [line for m in maps for line in sic_map.explain(project, m, text)]
    print("\n".join(lines) if lines else "no line of generated code in the text")
    return 0 if lines else 1


COMMANDS = ("check", "ir", "test", "build", "lock", "verify", "explain", "fix", "upgrade", "design", "canvas", "migrate")


def main(argv: list[str]) -> int:
    """The command, with the errors a person can fix said in one line: what is wrong and
    where, not a traceback (SIC_DEBUG=1 shows it)."""
    import os
    import subprocess

    if "--locked" in argv:
        argv = [a for a in argv if a != "--locked"]
        os.environ["SIC_LOCKED"] = "1"  # the commands sic runs inherit it
    if argv[1:2] == ["--version"]:
        import sic_packs

        print(f"sic {sic_packs.toolchain_version()}")
        return 0
    try:
        return command(argv)
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # noqa: BLE001: what a person can do about it, else the traceback
        if os.environ.get("SIC_DEBUG"):
            raise
        if isinstance(e, FileNotFoundError) and e.filename and not Path(str(e.filename)).suffix:
            why = f"{e.filename} is not installed, or not in the PATH"
        elif isinstance(e, subprocess.CalledProcessError):
            cmd = " ".join(map(str, e.cmd)) if isinstance(e.cmd, (list, tuple)) else str(e.cmd)
            why = f"{cmd} failed (exit {e.returncode})"
        elif isinstance(e, subprocess.TimeoutExpired):
            why = f"{' '.join(map(str, e.cmd))} did not end in {e.timeout:.0f}s"
        elif isinstance(e, UnicodeDecodeError):
            why = f"a file is not UTF-8 text: {e}"
        elif isinstance(e, OSError):
            why = f"{e.strerror or e}: {e.filename}" if e.filename else str(e)
        else:
            why = f"{type(e).__name__}: {e} (a bug of sic: SIC_DEBUG=1 shows where)"
        print(f"sic {argv[1] if len(argv) > 1 else ''}: error: {why}", file=sys.stderr)
        return 2


def command(argv: list[str]) -> int:
    if len(argv) < 3 or argv[1] not in COMMANDS:
        print(__doc__)
        return 2
    project = Path(argv[2])
    if not project.is_dir():
        print(f"sic {argv[1]}: error: {project} is not a folder (a project has project.yaml and spec/)", file=sys.stderr)
        return 2
    keep_out(project)
    if argv[1] == "lock":
        return cmd_lock(project, argv[3:])
    if argv[1] == "verify":
        return cmd_verify(project, argv[3:])
    if argv[1] == "explain":
        return cmd_explain(project, argv[3:])
    if argv[1] == "fix":
        return cmd_fix(project, argv[3:])
    if argv[1] == "upgrade":
        return cmd_upgrade(project, argv[3:])
    if argv[1] == "migrate":
        return cmd_migrate(project, argv[3:])
    if argv[1] == "design":
        return cmd_design(project, argv[3:])
    if argv[1] == "canvas":
        import argparse

        import sic_canvas

        p = argparse.ArgumentParser(prog="sic.py canvas <project>")
        p.add_argument("-o", type=Path, default=project / ".sic" / "canvas.html", help="the HTML file")
        p.add_argument("--driver", help="the backend's driver that serves the screens (default: the first)")
        o = p.parse_args(argv[3:])
        a, ir = load(project)
        if ir is None:
            validate_spec.print_report(a)
            return 1
        return sic_canvas.canvas(project, ir, o.o, driver=o.driver)
    if argv[1] == "build":
        if len(argv) < 4:
            print(__doc__)
            return 2
        return cmd_build(project, argv[3])
    if argv[1] == "check":
        return cmd_check(project)
    if argv[1] == "test" and "--screens" in argv[3:]:
        return cmd_test_screens(project, argv[3:])
    if argv[1] == "test":
        return cmd_test(project)
    out = Path(argv[4]) if len(argv) > 4 and argv[3] == "-o" else None
    return cmd_ir(project, out)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
