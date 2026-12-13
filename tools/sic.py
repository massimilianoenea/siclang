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
  sic.py verify <project> [--driver NAME]... [--cases N] [--sessions N] [--steps N]
                       [--seed S] [--shrink-seconds N]
                                     the whole gate in one run, one line per phase: sic
                                     check, the examples on the reference interpreter,
                                     the mutants no phase catches (a warning), then
                                     the verification gate on the project's backend
                                     (its own code, under backend: in project.yaml; see
                                     tools/sic_backend.py) through sic-driver@0.1: its
                                     build, then for each of its drivers (--driver: only
                                     those) every example of the spec, the logic's cases
                                     (--cases each) and random sessions against the
                                     reference interpreter, with calls run together and
                                     the properties of the rules; a failure is shrunk to
                                     an example for the spec. See tools/sic_verify.py
  sic.py verify <project> --mutants [--sessions N] [--steps N] [--seed S] [--jobs N]
                                     how good the gate is on this spec: mutants of its
                                     IR (one small change each) behind the reference
                                     interpreter, no backend; what each phase catches,
                                     and the mutants none catches, with their lines.
                                     See tools/sic_mutants.py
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

  sic.py --version                   the toolchain's version

SIC_DEBUG=1 shows the traceback of an error.

Run it through uv:
  uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official \\
      python tools/sic.py test examples/shopping-list
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import validate_spec  # noqa: E402


def keep_out(project: Path) -> None:
    """.sic/ holds the IR of a run, incidents with the data of real requests and
    screenshots: a .gitignore in it keeps all of it out of the project's repository."""
    sic = project / ".sic"
    ignore = sic / ".gitignore"
    if not ignore.exists():
        try:
            sic.mkdir(exist_ok=True)
            ignore.write_text("# written by sic: the IR, incidents (with personal data), screenshots\n*\n", encoding="utf-8")
        except OSError:
            pass


def load(project: Path):
    if not any((project / "spec").rglob("*.md")):
        print(f"no Markdown files in {project / 'spec'}")
        sys.exit(2)
    import sic_project

    sic_project.check_toolchain(project)
    a = validate_spec.analyse(project)
    ir = None
    if a.model is not None and not a.report.errors:
        import sic_ir

        ir = sic_ir.lower(a)
    return a, ir


def checked(project: Path):
    """sic check's analysis: the language checks, the logic's ambiguity and the UI's map
    against the spec, with their problems added to the report; and the lines it adds."""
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
    return a, ir, extra


def cmd_check(project: Path) -> int:
    a, ir, extra = checked(project)
    validate_spec.print_report(a, extra)
    return 1 if a.report.errors else 0


def spec_gate(project: Path) -> dict | None:
    """The part of sic verify that needs no backend, in one run: sic check, the examples on
    the reference interpreter and the mutants no phase catches. One line per phase when it
    passes; the IR, or None after printing what failed."""
    a, ir, _ = checked(project)
    strip = lambda line: line.replace(f"{a.project.resolve()}/", "").replace(f"{a.project}/", "")  # noqa: E731
    for line in a.report.errors + a.report.warnings:
        print(strip(line))
    if a.report.errors or ir is None:
        print(f"FAIL sic check: {len(a.report.errors)} errors, {len(a.report.warnings)} warnings")
        return None
    print(f"OK   sic check: {len(a.decls)} declarations, {len(a.report.warnings)} warnings")
    import sic_run

    failed = [o for o in sic_run.run_examples(ir) if not o.ok]
    for o in failed:
        print(f"FAIL {o.example['at']}  {o.example['name']}\n     {o.message}")
    if failed:
        print(f"FAIL the spec's examples on the interpreter: {len(failed)} of {len(ir['examples'])} fail")
        return None
    print(f"OK   the spec's examples on the interpreter ({len(ir['examples'])} examples)")
    import sic_mutants

    alive, total = sic_mutants.survivors(ir)
    if alive:
        print(f"WARN mutants: {len(alive)} of {total} survive, each a rule the gate cannot tell apart from this change: "
              "give it an example on its edge, or leave it if no request can see it")
        for m in alive:
            print(f"     {m.at or '?'}  {m.what}")
    elif total:
        print(f"OK   mutants: the gate catches all {total}")
    return ir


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
        # sic check prints them all: here one line, not the same list a second time
        first = a.report.errors[0].replace(f"{a.project.resolve()}/", "").replace(f"{a.project}/", "") \
            if a.report.errors else "the specification cannot be read"
        print(f"sic test: the specification does not pass sic check ({len(a.report.errors)} errors); "
              f"the first: {first}")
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


def cmd_verify(project: Path, args: list[str]) -> int:
    import argparse

    import sic_verify

    p = argparse.ArgumentParser(prog="sic.py verify <project>")
    p.add_argument("--driver", action="append", help="only this driver of the backend (one or more)")
    p.add_argument("--cases", type=int, default=40, help="the cases of each logic block")
    p.add_argument("--sessions", type=int, default=3)
    p.add_argument("--steps", type=int, default=300)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--shrink-seconds", type=float, default=120)
    p.add_argument("--mutants", action="store_true",
                   help="measure the gate on this spec: mutants of it behind the interpreter, no backend")
    p.add_argument("--jobs", type=int, help="with --mutants: processes at once (default: one per CPU)")
    o = p.parse_args(args)
    if not o.mutants:
        ir = spec_gate(project)
        if ir is None:
            return 1
    else:
        a, ir = load(project)
        if ir is None:
            validate_spec.print_report(a)
            return 1
    if o.mutants:
        import sic_mutants

        return sic_mutants.measure(ir, sessions=o.sessions, steps=o.steps, seed=o.seed, jobs=o.jobs,
                                   out=lambda line: print(line, flush=True))
    import sic_backend

    backend = sic_backend.read(project)
    if backend is None:
        print(f"sic verify: {project / 'project.yaml'} declares no backend: nothing to verify. The backend is "
              "the project's own code, declared as backend: {build: <command>, drivers: {<store>: <command>}}")
        return 2
    return sic_verify.verify_backend(project, ir, backend, drivers=o.driver, sessions=o.sessions, steps=o.steps,
                                     seed=o.seed, shrink_seconds=o.shrink_seconds, cases=o.cases,
                                     out=lambda line: print(line, flush=True))


COMMANDS = ("check", "ir", "test", "verify", "fix", "design", "canvas")
# The commands of the packs, gone with them (D52): the backend is the project's own code.
GONE = {
    "build": "the backend is the project's own code, built by its own build command (backend: in project.yaml), "
             "which sic verify runs",
    "lock": "the logic is written in the backend, and sic verify checks it on its cases through the driver",
    "migrate": "the database and its migrations are the project's own, with the tool it chooses",
    "explain": "the backend is the project's own code: its errors name the spec's lines it reads from the IR",
    "upgrade": "there are no packs to move to: the toolchain is one distribution, siclang",
}


def main(argv: list[str]) -> int:
    """The command, with the errors a person can fix said in one line: what is wrong and
    where, not a traceback (SIC_DEBUG=1 shows it)."""
    import os
    import subprocess

    if argv[1:2] == ["--version"]:
        import sic_project

        print(f"sic {sic_project.toolchain_version()}")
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
    if len(argv) > 1 and argv[1] in GONE:
        print(f"sic {argv[1]}: error: there is no sic {argv[1]} since the packs are gone (D52): {GONE[argv[1]]}",
              file=sys.stderr)
        return 2
    if len(argv) < 3 or argv[1] not in COMMANDS:
        print(__doc__)
        return 2
    project = Path(argv[2])
    if not project.is_dir():
        print(f"sic {argv[1]}: error: {project} is not a folder (a project has project.yaml and spec/)", file=sys.stderr)
        return 2
    keep_out(project)
    if argv[1] == "verify":
        return cmd_verify(project, argv[3:])
    if argv[1] == "fix":
        return cmd_fix(project, argv[3:])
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
