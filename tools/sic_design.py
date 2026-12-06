"""sic design <project>: a change to the UI, asked in words, made by the AI and checked
before it stays.

The UI is project code (docs/screens.md), and the AI working on the project writes it;
sic never calls a model. sic design gives the work a beginning and an end:

  sic design <project> "<request>"   the UI as it is, kept aside (.sic/design/base), and
                                     the brief for the AI (.sic/design/brief.md): the
                                     contract of the work (tools/prompts/screens.md,
                                     screens@0.3), the request, the contract between the
                                     UI and SicLang, and a summary of what the UI can use.
                                     The AI then changes the files of ui/ in place, or
                                     tells the person what the specification would need
                                     (the UI never touches it).
  sic design <project> --check [--canvas]
                                     the change, on a scratch copy of the project: the
                                     UI's map checked against the spec (tools/sic_ui.py),
                                     the UI's own check (its `check` command, such as the
                                     type checker), and the screens' gate
                                     (tools/sic_ui_gate.py): no example may fail through
                                     the UI. What the gate reached before and does not
                                     reach after is reported: a request may remove a
                                     button on purpose. --canvas: the screens as they
                                     were next to the changed ones, for a person.
  sic design <project> --accept      the change stays, if its last check passed on the
                                     files as they are.
  sic design <project> --discard     the UI goes back to what it was.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

import sic_canvas
import sic_ui
import sic_ui_gate
import sic_verify as V

ROOT = Path(__file__).resolve().parent.parent
PROMPT = "screens@0.4"
SYSTEM = ROOT / "tools" / "prompts" / "screens.md"
# never the UI's sources, whatever its stack: the rest the map says (ignore) and git ignores
SKIP = {"node_modules", ".git"}


# ---- what the AI reads ------------------------------------------------------------

def type_text(ir: dict, t: dict) -> str:
    k = t["kind"]
    opt = "?" if t.get("optional") else ""
    if k == "list":
        return f"list<{type_text(ir, t['of'])}>{opt}"
    if k == "page":
        return f"page<{t['of']['name']}>"
    if k == "alias":
        a = ir["types"][t["name"]]
        c = a.get("constraints") or {}
        extra = []
        if "length" in c:
            extra.append(f"length {c['length'].get('min', 0)}..{c['length'].get('max', '')}")
        for x in ("min", "max"):
            if x in c:
                extra.append(f"{x} {c[x]}")
        if c.get("case") == "insensitive":
            extra.append("case-insensitive")
        return f"{t['name']} ({a['base']['name']}{', ' + ', '.join(extra) if extra else ''}){opt}"
    if k == "enum":
        return f"{t['name']} (one of {', '.join(ir['types'][t['name']]['values'])}){opt}"
    return f"{t.get('name', k)}{opt}"


def summary(ir: dict) -> str:
    lines = ["Entities (each record also has id; state when it has states):"]
    for name, e in ir["entities"].items():
        fields = ", ".join(f"{f}: {type_text(ir, d['type'])}" + (f" = {d['default']}" if "default" in d else "")
                           for f, d in e["fields"].items())
        states = f"; states: {', '.join(e['states']['values'])}" if e.get("states") else ""
        lines.append(f"  {name}: {fields}{states}")
    for kind in ("operation", "query"):
        lines.append(f"\n{'Operations' if kind == 'operation' else 'Queries'}:")
        for name, op in ir["operations"].items():
            if op["kind"] != kind:
                continue
            inputs = ", ".join(f"{k}: {type_text(ir, v['type'])}" + (f" = {v['default']}" if "default" in v else "")
                               for k, v in (op.get("input") or {}).items())
            out = type_text(ir, op["output"]) if op.get("output") else "nothing"
            lines.append(f"  {name}({inputs}) -> {out}")
            allow = op.get("allow") or {}
            lines.append(f"    allow: {allow.get('expr', {}).get('src') or allow.get('kind')}")
            lines.append(f"    errors: {', '.join(op.get('errors', []))}")
            if op.get("error_fields"):
                lines.append("    errors tied to inputs: " + "; ".join(f"{c}: {', '.join(i)}" for c, i in op["error_fields"].items()))
    return "\n".join(lines)


def skipped(rel: Path, ignore: list[str]) -> bool:
    """Whether a path of the UI's folder is not its source: SKIP, or a path the map ignores
    (a folder, with what is in it)."""
    posix = rel.as_posix()
    return bool(SKIP & set(rel.parts)) or any(posix == i or posix.startswith(i + "/") for i in ignore)


def git_ignored(base: Path, paths: list[Path]) -> set[Path]:
    """The files git ignores (.gitignore, the project's excludes), when the folder is in a
    git repository and git is installed; none otherwise."""
    git = shutil.which("git")
    if not git or not paths:
        return set()
    r = subprocess.run([git, "check-ignore", "--no-index", "-z", "--stdin"], cwd=base, capture_output=True,
                       input=b"\0".join(str(p.relative_to(base)).encode() for p in paths) + b"\0")
    if r.returncode not in (0, 1):  # 128: not a repository
        return set()
    return {base / p.decode() for p in r.stdout.split(b"\0") if p}


def ui_files(folder: Path, ignore: list[str] = ()) -> dict[str, str]:
    """The UI's text files, by their path in the UI's folder: not what the map ignores, nor
    what git ignores."""
    candidates = [f for f in sorted(folder.rglob("*")) if f.is_file() and not skipped(f.relative_to(folder), ignore)]
    gitignored = git_ignored(folder, candidates)
    out = {}
    for f in candidates:
        rel = f.relative_to(folder)
        if f not in gitignored:
            try:
                out[rel.as_posix()] = f.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
    return out


def brief(project: Path, ir: dict, request: str, ui: sic_ui.UI) -> str:
    base = ui.folder.relative_to(project).as_posix()
    generated = ("\nWritten by a tool, never by hand (the map's generated): "
                 + ", ".join(f"{base}/{g}" for g in ui.generated) + ".") if ui.generated else ""
    return f"""{SYSTEM.read_text(encoding="utf-8").strip()}

# The request

From a person who uses this project's screens:

> {request}

The project's docs_language is {ir['project'].get('docs_language') or 'en'}: every text on the screens is in it.
The UI is in {base}/. The specification is in spec/.{generated}

## The contract between the UI and SicLang (docs/screens.md)

{(ROOT / 'docs' / 'screens.md').read_text(encoding="utf-8")}

## What the UI can use

{summary(ir)}
"""


# ---- the scratch copy, the check, the gate ---------------------------------------------

def scratch(project: Path, ui: sic_ui.UI) -> Path:
    """A copy of the project; the UI shares the project's node_modules."""
    work = Path(tempfile.mkdtemp(prefix="sic-design-")) / project.name
    shutil.copytree(project, work, ignore=shutil.ignore_patterns(".sic", *SKIP))
    modules = ui.folder / "node_modules"
    if modules.exists():
        (work / ui.folder.relative_to(project) / "node_modules").symlink_to(modules.resolve())
    return work


def install(ui) -> None:
    """The UI's dependencies, in its folder, when they are not there. What the install
    rewrites (the lockfile, which another npm writes otherwise) goes back as it was: the
    UI's files are the AI's, and a change sic made is not one to check or accept."""
    if not ui.install or (ui.folder / "node_modules").exists():
        return
    before = ui_files(ui.folder, ui.ignore)
    subprocess.run(V.program(ui.install), cwd=ui.folder, check=True)
    write_ui(ui.folder, before, ui_files(ui.folder, ui.ignore))


def write_ui(folder: Path, files: dict[str, str | None], previous: dict[str, str | None]) -> None:
    """The UI's folder as files says, for every path files or previous names."""
    for rel in set(files) | set(previous):
        f = folder / rel
        text = files.get(rel)
        if text is None:
            if f.exists():
                f.unlink()
        elif not f.exists() or f.read_text(encoding="utf-8") != text:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")


def gate(work: Path, ir: dict, driver: str | None = None) -> tuple[list[str], list[tuple]]:
    """(problems, results) of the UI in the scratch copy, served by the project's backend
    (driver: which of its drivers, default the first)."""
    ui, problems = sic_ui.load(work)
    problems += sic_ui.check(ir, ui) if ui else []
    if problems or ui is None:
        return [f"{a}: {c} {m}" for a, c, m in problems] or ["the project has no UI"], []
    modules = ui.folder / "node_modules"
    if modules.is_symlink() and (ui.folder / "package.json").read_text(encoding="utf-8") != (modules.resolve().parent / "package.json").read_text(encoding="utf-8"):
        modules.unlink()  # new dependencies: this copy installs its own
    if ui.install and not modules.exists():
        r = subprocess.run(ui.install, cwd=ui.folder, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            return [f"{' '.join(ui.install)} fails: {(r.stdout + r.stderr)[-1500:]}"], []
    if ui.check:
        r = subprocess.run(ui.check, cwd=ui.folder, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            return [f"{' '.join(ui.check)} fails:\n{(r.stdout + r.stderr)[-3000:]}"], []
    results: list[tuple] = []
    sic_ui_gate.run_gate(work, ir, ui, out=lambda s: None, results=results, driver=driver)
    return [f"{at} {name}: {msg}" for at, name, mark, msg in results if mark == "FAIL"], results


def where(project: Path) -> Path:
    return project / ".sic" / "design"


def ui_hash(files: dict[str, str]) -> str:
    h = hashlib.sha256()
    for rel, text in sorted(files.items()):
        h.update(rel.encode() + b"\0" + text.encode() + b"\0")
    return h.hexdigest()


def load_ui(project: Path) -> sic_ui.UI:
    ui, problems = sic_ui.load(project)
    if ui is None or problems:
        raise SystemExit("the UI's map does not load: " + ("; ".join(f"{a} {c} {m}" for a, c, m in problems)
                                                         or "no ui in project.yaml"))
    return ui


def snapshot(d: Path) -> dict[str, str]:
    base = d / "base"
    return {f.relative_to(base).as_posix(): f.read_text(encoding="utf-8") for f in sorted(base.rglob("*")) if f.is_file()}


def begin(project: Path, ir: dict, request: str, out=print) -> int:
    ui = load_ui(project)
    d = where(project)
    if (d / "design.json").exists():
        meta = json.loads((d / "design.json").read_text(encoding="utf-8"))
        out(f"a change is already open ({meta['request']}): sic design {project} --accept or --discard first")
        return 1
    shutil.rmtree(d, ignore_errors=True)
    for rel, text in ui_files(ui.folder, ui.ignore).items():
        f = d / "base" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    (d / "brief.md").write_text(brief(project, ir, request, ui), encoding="utf-8")
    (d / "design.json").write_text(json.dumps({"request": request}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    base = ui.folder.relative_to(project).as_posix()
    out(f"open: {request}")
    out(f"  the brief: {(d / 'brief.md').relative_to(project)}")
    out(f"  change the files of {base}/, then: sic design {project} --check")
    return 0


@dataclass
class Outcome:
    status: str                      # passed, failed, unchanged
    seconds: float = 0
    changed: list[str] = field(default_factory=list)   # paths in the UI's folder
    problems: list[str] = field(default_factory=list)
    before: list[tuple] = field(default_factory=list)
    after: list[tuple] = field(default_factory=list)

    def lost(self) -> list[str]:
        was = {at for at, _, mark, _ in self.before if mark == "ok"}
        return [f"{at} {name}" for at, name, mark, _ in self.after if at in was and mark != "ok"]

    def gained(self) -> list[str]:
        was = {at for at, _, mark, _ in self.before if mark == "ok"}
        return [f"{at} {name}" for at, name, mark, _ in self.after if at not in was and mark == "ok"]


def check(project: Path, ir: dict, *, canvas: bool = False, out=print, driver: str | None = None) -> Outcome:
    started = time.time()
    d = where(project)
    if not (d / "design.json").exists():
        raise SystemExit(f"no change open: sic design {project} \"<request>\" opens one")
    meta = json.loads((d / "design.json").read_text(encoding="utf-8"))
    ui = load_ui(project)
    install(ui)
    original, current = snapshot(d), ui_files(ui.folder, ui.ignore)
    changed = sorted(p for p in set(original) | set(current) if original.get(p) != current.get(p))
    if not changed:
        out("nothing changed in the UI")
        return Outcome("unchanged")
    base = ui.folder.relative_to(project).as_posix()
    generated = [p for p in changed if any(p == g or p.startswith(g + "/") for g in ui.generated)]
    work = scratch(project, ui)
    folder = work / base
    try:
        out("the gate on the UI as it was...")
        write_ui(folder, original, current)
        _, before = gate(work, ir, driver)
        out("the check and the gate on the UI as it is...")
        write_ui(folder, current, original)
        problems, after = gate(work, ir, driver)
        problems = [f"{base}/{p} is generated: it cannot change by hand" for p in generated] + problems
        result = Outcome("failed" if problems else "passed", changed=changed, problems=problems,
                         before=before, after=after)
        if canvas and not problems:
            out("photographing the screens as they were and as they are...")
            pages = {}
            for which, files, other in (("now", original, current), ("new", current, original)):
                write_ui(folder, files, other)
                pages[which] = sic_canvas.run(work, ir, sic_ui.load(work)[0], out=lambda s: None, driver=driver)
            states, results = pages["new"]
            (d / "canvas.html").write_text(sic_canvas.page(
                ir, states, results, sic_ui.load(work)[0], baseline=pages["now"][0],
                changed=screens_changed(changed), request=meta["request"]), encoding="utf-8")
    finally:
        shutil.rmtree(work.parent, ignore_errors=True)
    meta["checked"] = ui_hash(current) if result.status == "passed" else None
    meta.update(changed=changed, lost=result.lost(), gained=result.gained())
    (d / "design.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    result.seconds = time.time() - started
    return result


def screens_changed(paths: list[str]) -> set[str]:
    """The screens a change touches, as far as the file names tell (src/screens/Room.tsx is
    Room); a change elsewhere touches them all."""
    names = {Path(p).stem for p in paths if p.startswith("src/screens/")}
    return names if len(names) == len(paths) else {"*"}


def accept(project: Path, out=print) -> int:
    d = where(project)
    if not (d / "design.json").exists():
        out(f"no change open: sic design {project} \"<request>\" opens one")
        return 1
    meta = json.loads((d / "design.json").read_text(encoding="utf-8"))
    ui = load_ui(project)
    if not meta.get("checked") or meta["checked"] != ui_hash(ui_files(ui.folder, ui.ignore)):
        out(f"the UI as it is has not passed sic design {project} --check: run it first")
        return 1
    shutil.rmtree(d)
    out(f"accepted: {', '.join(meta['changed'])} ({meta['request']})")
    return 0


def discard(project: Path, out=print) -> int:
    d = where(project)
    if not (d / "design.json").exists():
        out("no change open to discard")
        return 1
    meta = json.loads((d / "design.json").read_text(encoding="utf-8"))
    ui = load_ui(project)
    write_ui(ui.folder, snapshot(d), ui_files(ui.folder, ui.ignore))
    shutil.rmtree(d)
    out(f"discarded: the UI is as it was before {meta['request']!r}")
    return 0


def report(r: Outcome, project: Path, out=print) -> None:
    if r.status == "unchanged":
        return
    if r.status == "passed":
        out(f"passed: {', '.join(r.changed)} ({r.seconds:.0f}s)")
        for x in r.lost():
            out(f"  no longer reached through the screens: {x}")
        for x in r.gained():
            out(f"  now reached through the screens: {x}")
        canvas = where(project) / "canvas.html"
        if canvas.exists():
            out(f"  to look at: {canvas.relative_to(project)}")
        out(f"  then sic design {project} --accept, or --discard")
    else:
        out(f"failed: {', '.join(r.changed)}")
        for p in r.problems:
            out(f"  {p}")
