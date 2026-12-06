"""sic upgrade: a project moved to another version of a target pack (docs/upgrade.md).

A new toolchain (a major of the compiler, of a framework, of the language) is a new
version of the target pack, next to the old ones; the manifest names the version a
project builds with. Moving it:

  1. on a copy of the project, the manifest names the new version;
  2. every free-logic fragment of the lockfile for that pack is tried on the new version
     with its gate (as sic lock --check): if it passes it is carried over and only its
     header changes. If not, the upgrade stops there and says which: the AI working on
     the project writes it for the new version in .sic/upgrade/<pack>@<version>/fragments/
     (its brief is next to it), and sic upgrade, run again, takes it from there through
     the same gate. sic never calls a model;
  3. the verification gate (sic verify) runs on the copy, for that target;
  4. only if everything passes do the manifest and the lockfile go back to the project.
     Otherwise the project is untouched, and the copy stays for whoever looks into it.

The generated code is not kept (it never is): the diff between the two builds is
written for review, with the toolchain that changed.
"""

from __future__ import annotations

import difflib
import re
import shutil
from pathlib import Path


def toolchain(entry: dict, prefix: str = "") -> dict[str, str]:
    """A version's toolchain, flat: {"typescript": "7.0.2", "node": "26", ...}."""
    flat = {}
    for k, v in entry.items():
        if isinstance(v, dict):
            flat.update(toolchain(v, f"{prefix}{k}."))
        else:
            flat[prefix + k] = str(v)
    return flat


def generated_diff(old: dict[str, str], new: dict[str, str]) -> tuple[list[str], str]:
    """(one line per file that changed, the unified diff)."""
    summary, diff = [], []
    for rel in sorted(set(old) | set(new)):
        a, b = old.get(rel), new.get(rel)
        if a == b:
            continue
        lines = list(difflib.unified_diff((a or "").splitlines(keepends=True), (b or "").splitlines(keepends=True),
                                          f"a/{rel}", f"b/{rel}"))
        diff += lines
        plus = sum(1 for x in lines if x.startswith("+") and not x.startswith("+++"))
        minus = sum(1 for x in lines if x.startswith("-") and not x.startswith("---"))
        what = "new" if a is None else "removed" if b is None else f"+{plus} -{minus}"
        summary.append(f"{rel} ({what})")
    return summary, "".join(diff)


def upgrade(project: Path, ir: dict, wanted: str, *, n_cases: int, sessions: int, steps: int, seed: int,
            database: str | None,
            shrink_seconds: float, out=print) -> int:
    """0: upgraded (or already there); 1: the new version does not pass, the project is
    untouched; 2: it cannot start (unknown pack or version, manifest, lockfile)."""
    import sic
    import sic_lock as G
    import sic_verify as V

    target, _, version = wanted.partition("@")
    import sic_packs

    if target not in sic.EXT and target not in sic_packs.declared(project):
        out(f"sic upgrade: unknown target pack {target}; available: {', '.join(sorted(sic.EXT))}")
        return 2
    try:  # the version asked for, fetched if the pack comes from the index, not locked yet
        new_mod = sic.load_pack(target, version=version or None, project=project, lock=False)
    except SystemExit as e:
        out(f"sic upgrade: {e}")
        return 2
    version = version or new_mod.LATEST
    if version not in new_mod.VERSIONS:
        out(f"sic upgrade: the {target} pack has no version {version} "
            f"(known: {', '.join(target + '@' + v for v in new_mod.VERSIONS)})")
        return 2
    named = [v for v in (ir["project"].get("targets") or {}).values()
             if isinstance(v, str) and v.startswith(target + "@")]
    if not named:
        out(f"sic upgrade: the manifest does not name the {target} pack, so it builds with the latest; "
            f"name it under targets (for instance also: {target}@{new_mod.LATEST}) to pin a version")
        return 2
    old_mod = sic.load_pack(target, ir, project=project)
    old, new = old_mod.PACK, f"{target}@{version}"
    new_mod.use(version)
    if old == new:
        out(f"sic upgrade: {project} already builds with {new}")
        return 0
    old_fragments, problems = sic.read_lock(project, ir, target, old)
    if problems:
        out("\n".join(problems))
        out(f"sic upgrade: the lockfile is not current for {old}: run sic lock first")
        return 2

    where = project / ".sic" / "upgrade" / new
    work = where / "project"
    if work.exists():
        shutil.rmtree(work)
    written = where / "fragments"  # the AI's fragments for the new version, kept across runs
    shutil.rmtree(where / "briefs", ignore_errors=True)
    shutil.copytree(project, work, ignore=shutil.ignore_patterns(".sic", "node_modules", "target"))
    lines: list[str] = []

    def say(line: str = "", **_) -> None:
        lines.append(line)
        out(line)

    def finish(code: int) -> int:
        (where / "report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return code

    say(f"...  {old} -> {new}, on a copy: {work.relative_to(project)}")
    was, now = toolchain(old_mod.VERSIONS[old.split("@")[1]]), toolchain(new_mod.VERSIONS[version])
    changed = [f"{k} {was.get(k, '-')} -> {now.get(k, '-')}" for k in sorted(set(was) | set(now))
               if was.get(k) != now.get(k)]
    if changed:
        say("     toolchain: " + ", ".join(changed))

    # 1. the manifest
    manifest = work / "project.yaml"
    text, n = re.subn(rf"(^[ \t]*[\w-]+:[ \t]*){re.escape(old)}(?![\w.])", rf"\g<1>{new}", manifest.read_text(encoding="utf-8"),
                      flags=re.M)
    manifest.write_text(text, encoding="utf-8")
    a2, ir2 = sic.load(work)
    if ir2 is None or n == 0:
        say(f"sic upgrade: the manifest's copy does not name {new} after the change")
        return finish(2)

    # 2. the lockfile, fragment by fragment
    carried, rewritten, failing = [], [], []
    ext = sic.EXT[target]
    for name in sorted(ir2["logic"]):
        path = G.lock_path(work, target, name, ext)
        mine = written / f"{name}.{ext}"
        if mine.exists():
            say(f"...  {name}: the fragment written for {new} ({mine.relative_to(project)}), with its gate")
            path.write_text(G.body(mine.read_text(encoding="utf-8")), encoding="utf-8")
        else:
            text = path.read_text(encoding="utf-8").split("\n")
            for i, line in enumerate(text[:5]):  # the header: only its target changes
                if "sic-lock" in line:
                    text[i] = re.sub(rf"\btarget={re.escape(old)}(?=\s|$)", f"target={new}", line)
            path.write_text("\n".join(text), encoding="utf-8")
            say(f"...  {name}: the fragment for {old}, on {new} with its gate")
        if G.lock(work, ir2, [target], logic=[name], check=True, n_cases=n_cases, out=say) == 0:
            (rewritten if mine.exists() else carried).append(name)
            continue
        failing.append(name)
        brief = where / "briefs" / f"{name}.md"
        brief.parent.mkdir(parents=True, exist_ok=True)
        brief.write_text(G.brief_of(work, ir2, name, target, mine.relative_to(project),
                                    then=f"run sic upgrade {project} {new} again"), encoding="utf-8")
    if failing:
        say(f"NOT UPGRADED {', '.join(failing)} do not pass on {new}; the project is unchanged.")
        say(f"     Write each for {new} in {written.relative_to(project)}/<name>.{ext} (the brief: "
            f"{(where / 'briefs').relative_to(project)}/<name>.md), then run sic upgrade again.")
        return finish(1)

    # 3. the verification gate
    say(f"...  sic verify on {new}")
    if V.verify(work, ir2, [target], sessions=sessions, steps=steps, seed=seed, database=database,
                shrink_seconds=shrink_seconds, out=say) != 0:
        say(f"NOT UPGRADED {new} does not pass the verification gate; the project is unchanged")
        say(f"     the copy, to look into: {work.relative_to(project)}")
        return finish(1)

    # what the generated code becomes, for review
    new_fragments, _ = sic.read_lock(work, ir2, target, new)
    summary, diff = generated_diff(old_mod.generate(ir, old_fragments), new_mod.generate(ir2, new_fragments))
    (where / "generated.diff").write_text(diff, encoding="utf-8")
    say(f"     the generated code: {len(summary)} files change ({(where / 'generated.diff').relative_to(project)})")
    for s in summary[:12]:
        say(f"       {s}")
    if len(summary) > 12:
        say(f"       and {len(summary) - 12} more")

    # 4. back to the project
    shutil.copyfile(manifest, project / "project.yaml")
    for name in sorted(ir2["logic"]):
        dest = G.lock_path(project, target, name, ext)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(G.lock_path(work, target, name, ext), dest)
    frag = (f"; fragments: {len(carried)} carried over" + (f", {len(rewritten)} written again ({', '.join(rewritten)})"
                                                          if rewritten else "")) if carried or rewritten else ""
    say(f"UPGRADED {old} -> {new}{frag}. Review the diff of project.yaml and sic.lock, then release.")
    shutil.rmtree(written, ignore_errors=True)
    return finish(0)
