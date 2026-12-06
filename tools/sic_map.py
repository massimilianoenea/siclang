"""The source map of a build, and `sic explain` (docs/observability.md).

Every target pack writes the spec line a piece of code comes from as a comment before
it: `// spec/lists.md:88: operation AddItem` before a declaration, `// spec/lists.md:95`
before a step. The map collects them, whatever the language, into `sic.map.json` next
to the generated files:

  {"version": 1, "files": {"app.ts": [[line, "spec/lists.md:95", null],
                                      [line, "spec/lists.md:88", "operation AddItem"], ...]}}

A line of generated code comes from the closest marker above it; the closest marker
with a label names the declaration around it. `explain` reads text (a stack trace, a
panic, a log) and turns every `<generated file>:<line>` in it into the spec line.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

MAP = "sic.map.json"
MARKER = re.compile(r"^\s*// (spec/[^\s:]+:\d+)(?::\s*(.+?))?\s*$")
CODE = re.compile(r"([\w./\\:-]*?([\w.-]+\.(?:ts|rs))):(\d+)(?::\d+)?")


def source_map(files: dict[str, str]) -> dict:
    out = {}
    for rel, content in sorted(files.items()):
        if not rel.endswith((".ts", ".rs")):
            continue
        marks = []
        for n, line in enumerate(content.splitlines(), 1):
            m = MARKER.match(line)
            if m:
                marks.append([n, m.group(1), m.group(2)])
        if marks:
            out[rel] = marks
    return {"version": 1, "files": out}


def with_map(files: dict[str, str]) -> dict[str, str]:
    """The generated files, plus their source map."""
    return {**files, MAP: json.dumps(source_map(files), indent=1) + "\n"}


def lookup(smap: dict, rel: str, line: int) -> tuple[str, str | None, str | None] | None:
    """(spec line, declaration, the declaration's spec line) of a line of a generated file."""
    marks = smap["files"].get(rel)
    if not marks:
        return None
    above = [m for m in marks if m[0] <= line]
    if not above:
        return None
    decl = next((m for m in reversed(above) if m[2]), None)
    return above[-1][1], decl[2] if decl else None, decl[1] if decl else None


def resolve(smap: dict, path: str) -> str | None:
    """The generated file a path in a trace names: app.ts, /x/.sic/build/rust/src/app.rs..."""
    path = path.replace("\\", "/")
    best = None
    for rel in smap["files"]:
        if path == rel or path.endswith("/" + rel):
            if best is None or len(rel) > len(best):
                best = rel
    return best


def explain(project: Path, smap: dict, text: str) -> list[str]:
    out, seen = [], set()
    for m in CODE.finditer(text):
        rel = resolve(smap, m.group(1))
        if rel is None:
            continue
        line = int(m.group(3))
        hit = lookup(smap, rel, line)
        if hit is None or (rel, line) in seen:
            continue
        seen.add((rel, line))
        at, decl, decl_at = hit
        where = f"  ({decl}, {decl_at})" if decl and decl_at != at else (f"  ({decl})" if decl else "")
        out.append(f"{rel}:{line} -> {at}{where}")
        source = spec_line(project, at)
        if source:
            out.append(f"    {source}")
    return out


def spec_line(project: Path, at: str) -> str | None:
    file, _, n = at.rpartition(":")
    p = project / file
    try:
        return p.read_text(encoding="utf-8").splitlines()[int(n) - 1].strip()
    except (OSError, IndexError, ValueError):
        return None
