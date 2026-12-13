"""Validate the sic blocks of a project against the language 0.1 rules.

Checks, in order:
  1. every ```yaml sic block parses as YAML 1.2, with no anchors, aliases,
     explicit tags or duplicate keys;
  2. plain scalars that YAML 1.1 parsers would read differently (no, on, 03:00 ...)
     are reported, so the spec reads the same in every editor;
  3. every document matches docs/sic.schema.json for its declaration kind;
  4. every expression parses as CEL (skipped if cel-python is not installed);
  5. project rules: one module per file, declared first; unique declaration
     names; `uses` points to existing modules;
  6. semantics (tools/sic_check.py): names across modules, types of the
     expressions, compiler errors E0101-E0261 and W0108.

Usage:
  uv run --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official \
      python tools/validate_spec.py examples/shopping-list
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
import sys
from dataclasses import dataclass, field
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from ruamel.yaml.events import (AliasEvent, CollectionEndEvent, MappingStartEvent,
                                ScalarEvent, SequenceStartEvent)

try:
    import celpy
    from celpy.celparser import CELParseError
except ImportError:  # CEL checks are optional
    celpy = None

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "docs" / "sic.schema.json").read_text(encoding="utf-8"))
MANIFEST_SCHEMA = json.loads((ROOT / "docs" / "project.schema.json").read_text(encoding="utf-8"))
KINDS = [
    "module", "type", "entity", "crud", "rule", "operation", "query", "event",
    "reaction", "schedule", "logic", "integration", "fixture", "example",
]
FENCE_OPEN = re.compile(r"^```(yaml|gherkin)\s+sic\s*$")
FENCE_CLOSE = re.compile(r"^```\s*$")
FENCE_ANY = re.compile(r"^```\S")  # a fence with an info string: a block opening
YAML11_TRAPS = re.compile(
    r"^(y|Y|yes|Yes|YES|n|N|no|No|NO|on|On|ON|off|Off|OFF|[0-9]+(:[0-5][0-9])+)$"
)
SELECTION_KEYS = ("one", "all", "count", "exists")


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    expressions: int = 0

    def error(self, where: str, msg: str) -> None:
        line = f"{where}: error: {msg}"
        if line not in self.errors:  # the same mistake found twice is one to fix
            self.errors.append(line)

    def warn(self, where: str, msg: str) -> None:
        line = f"{where}: warning: {msg}"
        if line not in self.warnings:
            self.warnings.append(line)


@dataclass
class Decl:
    kind: str
    name: str
    doc: object
    file: Path
    line: int
    node: object = None


def blocks(md: Path, report: "Report | None" = None):
    """Yield (first_line_number, text, lang) for each sic block, 1-based lines; lang is
    yaml (declarations) or gherkin (examples and fixtures, D61). A block left open, with
    another fence opening inside it or the file ending first, is E0009 in the report: an
    edit that adds a block often forgets to close the one before."""
    lines = md.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        m = FENCE_OPEN.match(lines[i])
        if m:
            start = i + 1
            j = start
            while j < len(lines) and not FENCE_CLOSE.match(lines[j]) and not FENCE_ANY.match(lines[j]):
                j += 1
            if report is not None and j == len(lines):
                report.error(f"{md}:{i + 1}", f"E0009 the {m.group(1)} sic block opened here is never closed: "
                                              "end it with a line ```")
            elif report is not None and not FENCE_CLOSE.match(lines[j]):
                report.error(f"{md}:{j + 1}", f"E0009 a block opens here inside the {m.group(1)} sic block of line "
                                              f"{i + 1}: close that block with a line ``` before this one")
            yield start + 1, "\n".join(lines[start:j]) + "\n", m.group(1)
            i = j if j < len(lines) and FENCE_CLOSE.match(lines[j]) else j - 1
        i += 1


def line_of(node, path) -> int:
    """0-based line of the deepest node along path that carries position info."""
    line = getattr(getattr(node, "lc", None), "line", 0) or 0
    for key in path:
        lc = getattr(node, "lc", None)
        try:
            if isinstance(node, dict) and lc is not None:
                line = lc.key(key)[0]
            elif isinstance(node, list) and lc is not None:
                line = lc.item(key)[0]
            node = node[key]
        except (KeyError, IndexError, TypeError):
            break
    return line


def resolved(schema: dict) -> dict:
    while isinstance(schema, dict) and "$ref" in schema:
        schema = SCHEMA["$defs"][schema["$ref"].rsplit("/", 1)[-1]]
    return schema


def one_of_forms(err) -> str | None:
    """For a mapping that fits none of a oneOf's forms and has the required keys of none of
    them, the forms it may take: jsonschema's best guess names one form's missing key,
    which misleads when the mapping meant another (an `update:` in `given`)."""
    if err.validator != "oneOf" or not isinstance(err.instance, dict):
        return None
    forms = [resolved(f) for f in err.validator_value]
    if not all(isinstance(f, dict) and f.get("type") == "object" and f.get("required") for f in forms):
        return None
    meant = [f for f in forms if f["required"][0] in err.instance]
    if len(meant) == 1:
        # it names that form (by its first key): what is wrong inside it says more
        wrong = [e for e in err.context if e.relative_schema_path[0] == forms.index(meant[0])]
        return best_match(wrong).message if wrong else None
    known = {k for f in forms for k in f.get("properties", {})}
    unknown = [k for k in err.instance if k not in known]
    either = " or ".join("{" + ", ".join(f["required"]) + "}" for f in forms)
    return (f"{', '.join(map(repr, unknown))} {'is' if len(unknown) == 1 else 'are'} not allowed here; " if unknown
            else "") + f"it takes one of these forms: {either}"


def plain(node):
    """ruamel round-trip types -> plain Python types for jsonschema."""
    if isinstance(node, dict):
        return {str(k): plain(v) for k, v in node.items()}
    if isinstance(node, list):
        return [plain(v) for v in node]
    if isinstance(node, bool):
        return bool(node)
    if isinstance(node, int):
        return int(node)
    if isinstance(node, float):
        return float(node)
    if isinstance(node, str):
        return str(node)
    if isinstance(node, datetime):
        # An instant written without quotes: the text the spec means, in UTC.
        ms = node.microsecond // 1000
        text = (node.astimezone(timezone.utc) if node.tzinfo else node).strftime("%Y-%m-%dT%H:%M:%S")
        return text + (f".{ms:03d}" if ms else "") + "Z"
    if isinstance(node, date):
        return node.isoformat()  # a Date written without quotes: 2026-12-05
    return node


def to_cel(value) -> str:
    """An expression position holds a CEL string, a number, a boolean or a list."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return "[" + ", ".join(to_cel(v) for v in value) + "]"
    return str(value)


# Expression positions, per declaration kind.

def step_exprs(steps, path):
    for i, step in enumerate(steps or []):
        p = path + [i]
        if not isinstance(step, dict):
            continue
        if "let" in step:
            if "value" in step:
                yield p + ["value"], step["value"]
            yield from selection_exprs(step, p)
        for key in ("require", "if"):
            if key in step:
                yield p + [key], step[key]
        for key in ("update", "to"):
            if key in step:
                if isinstance(step[key], dict):  # a set of records: update all, apply to all
                    yield from selection_exprs(step[key], p + [key])
                else:
                    yield p + [key], step[key]
        for key in ("set", "with"):
            if isinstance(step.get(key), dict):
                for k, v in step[key].items():
                    yield p + [key, k], v
        for key in ("then", "else"):
            if isinstance(step.get(key), list):
                yield from step_exprs(step[key], p + [key])
        for key in ("delete", "return"):
            if key in step:
                value = step[key]
                if isinstance(value, dict):
                    yield from selection_exprs(value, p + [key])
                else:
                    yield p + [key], value


def selection_exprs(sel, path):
    if "where" in sel:
        yield path + ["where"], sel["where"]
    for i, key in enumerate(sel.get("order_by") or []):
        if isinstance(key, dict):
            yield path + ["order_by", i, "desc"], key.get("desc")
        else:
            yield path + ["order_by", i], key


def decl_exprs(kind, doc):
    if kind in ("crud", "operation", "query") and doc.get("allow") not in (
        None, "anyone", "authenticated",
    ):
        yield ["allow"], doc["allow"]
    if kind in ("operation", "query", "reaction", "schedule"):
        yield from step_exprs(doc.get("steps"), ["steps"])
    if kind == "rule":
        yield ["expr"], doc.get("expr")
    if kind == "entity":
        transitions = (doc.get("states") or {}).get("transitions") or {}
        for t, spec in transitions.items():
            for k, v in (spec.get("set") or {}).items():
                yield ["states", "transitions", t, "set", k], v
        for i, u in enumerate(doc.get("unique") or []):
            if "where" in u:
                yield ["unique", i, "where"], u["where"]
        for k, v in (doc.get("invariants") or {}).items():
            yield ["invariants", k], v
    if kind == "logic":
        for section in ("requires", "guarantees"):
            for k, v in (doc.get(section) or {}).items():
                yield [section, k], v
    if kind == "integration" and isinstance(doc.get("on_failure"), dict):
        if "return" in doc["on_failure"]:
            yield ["on_failure", "return"], doc["on_failure"]["return"]
    if kind == "example" and isinstance(doc.get("then"), list):
        for i, check in enumerate(doc["then"]):
            for key in ("expect", "where"):
                if key in check:
                    yield ["then", i, key], check[key]


def documents(text: str):
    """Split a block on `---` lines: yield (0-based line offset, document text)."""
    lines = text.splitlines()
    start = 0
    for i, line in enumerate(lines + ["---"]):
        if line.rstrip() == "---":
            chunk = lines[start:i]
            if any(l.strip() and not l.lstrip().startswith("#") for l in chunk):
                yield start, "\n".join(chunk) + "\n"
            start = i + 1


def yaml_problem(exc: YAMLError) -> tuple[int, str]:
    mark = getattr(exc, "problem_mark", None)
    problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
    return (mark.line if mark else 0), problem


def split_flow_values(text: str) -> list[tuple[int, str]]:
    """Keys without a value inside a flow mapping, as in `{ name: Rossi, Mario }`: YAML
    reads `Mario` as a second key, so the value was cut at the comma.
    -> [(0-based line, key)]."""
    found, stack = [], []  # per open collection: {map, flow, key (expecting one), last}
    for ev in YAML().parse(text):
        if isinstance(ev, CollectionEndEvent):
            stack.pop()
            continue
        if not isinstance(ev, (ScalarEvent, AliasEvent, MappingStartEvent, SequenceStartEvent)):
            continue
        top = stack[-1] if stack else None
        if top is not None and top["map"]:
            if top["key"]:
                top["last"] = ev.value if isinstance(ev, ScalarEvent) else None
            elif (top["flow"] and isinstance(ev, ScalarEvent) and ev.value == "" and ev.style is None
                  and ev.start_mark.index == ev.end_mark.index and top["last"]):
                found.append((ev.start_mark.line, top["last"]))
            top["key"] = not top["key"]
        if isinstance(ev, (MappingStartEvent, SequenceStartEvent)):
            stack.append({"map": isinstance(ev, MappingStartEvent), "flow": bool(ev.flow_style),
                          "key": True, "last": None})
    return found


def check_block(md: Path, start: int, text: str, report: Report, decls: list[Decl],
                lang: str = "yaml"):
    """A ```gherkin sic block is read as the example and fixture documents it stands for
    (tools/sic_gherkin.py); examples and fixtures go nowhere else (E0007)."""
    if lang == "gherkin":
        import sic_gherkin
        try:
            text = sic_gherkin.to_yaml(text)
        except sic_gherkin.GherkinError as e:
            report.error(f"{md}:{start + e.line - 1}", f"E0008 {e}")
            return
    for offset, doc_text in documents(text):
        check_document(md, start + offset, doc_text, report, decls, lang == "gherkin")


def check_document(md: Path, start: int, text: str, report: Report, decls: list[Decl],
                   gherkin: bool = False):
    """start is the 1-based Markdown line of the document's first line."""

    # 1-2. YAML events: aliases, anchors, tags, YAML 1.1 traps.
    try:
        for ev in YAML().parse(text):
            mark = getattr(ev, "start_mark", None)
            at = f"{md}:{start + (mark.line if mark else 0)}"
            if isinstance(ev, AliasEvent):
                report.error(at, "E0002 aliases (*name) are not allowed")
            elif getattr(ev, "anchor", None):
                report.error(at, "E0002 anchors (&name) are not allowed")
            elif getattr(ev, "tag", None) and not (
                isinstance(ev, ScalarEvent) and ev.implicit[0]
            ):
                report.error(at, f"E0002 explicit tags ({ev.tag}) are not allowed")
            if (
                isinstance(ev, ScalarEvent)
                and ev.style is None
                and YAML11_TRAPS.match(ev.value)
            ):
                report.warn(
                    at,
                    f"plain '{ev.value}' is read differently by YAML 1.1 parsers; quote it",
                )
    except YAMLError as exc:
        line, problem = yaml_problem(exc)
        report.error(f"{md}:{start + line}", f"E0001 invalid YAML: {problem}")
        return
    split = split_flow_values(text)
    for line, key in split:
        report.error(f"{md}:{start + line}",
                     f"E0001 '{key}' has no value: a comma inside {{ ... }} ends the value before it; "
                     "quote a value that contains a comma")
    if split:
        return

    yaml = YAML(typ="rt")
    yaml.allow_duplicate_keys = False
    try:
        doc = yaml.load(text)
    except YAMLError as exc:
        line, problem = yaml_problem(exc)
        report.error(f"{md}:{start + line}", f"E0001 invalid YAML: {problem}")
        return

    if doc is None:
        return
    at = f"{md}:{start}"
    if not isinstance(doc, dict) or not doc:
        report.error(at, "E0003 a declaration must be a mapping")
        return
    kind = next(iter(doc))
    if kind not in KINDS:
        report.error(at, f"E0003 the first key must name the declaration kind, got '{kind}'")
        return
    if kind in ("example", "fixture") and not gherkin:
        report.error(at, f"E0007 {kind}s are written in a ```gherkin sic block, as Scenarios (D61)")
        return

    # 3. Schema.
    data = plain(doc)
    validator = Draft202012Validator({"$ref": f"#/$defs/{kind}", "$defs": SCHEMA["$defs"]})
    errors = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
    for err in errors:
        shown = best_match(err.context) if err.context else err
        path = list(shown.path) if err.context else list(err.path)
        message = shown.message
        forms = one_of_forms(err)
        if forms:
            path, message = list(err.path), forms
        loc = "/".join(str(p) for p in path) or kind
        report.error(
            f"{md}:{start + line_of(doc, path)}",
            f"E0004 {kind} {data.get(kind)!r}, at {loc}: {message}",
        )
    if errors:
        return

    decls.append(Decl(kind, str(data[kind]), data, md, start, doc))

    # 4. CEL.
    for path, value in decl_exprs(kind, data):
        if value is None:
            continue
        report.expressions += 1
        if celpy is None:
            continue
        try:
            celpy.Environment().compile(to_cel(value))
        except CELParseError as exc:
            first = str(exc).strip().splitlines()[0]
            report.error(
                f"{md}:{start + line_of(doc, path)}",
                f"E0005 CEL does not parse at {'/'.join(map(str, path))}: {first}",
            )


def check_manifest(project: Path, report: Report) -> None:
    """The manifest: YAML, a map that docs/project.schema.json accepts (E0270), and a
    timezone of the tz database (the schedules run in it, E0272)."""
    manifest = project / "project.yaml"
    if not manifest.exists():
        report.error(f"{manifest}:1", "E0270 the project has no project.yaml (name, language, backend)")
        return
    text = manifest.read_text(encoding="utf-8")
    from ruamel.yaml import YAML
    from ruamel.yaml.error import YAMLError

    try:
        data = YAML(typ="safe").load(text)
    except YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        report.error(f"{manifest}:{mark.line + 1 if mark else 1}", f"E0270 project.yaml is not YAML: {getattr(e, 'problem', e)}")
        return
    if not isinstance(data, dict):
        report.error(f"{manifest}:1", "E0270 project.yaml is a map: name, language, backend ...")
        return
    import sic_backend

    # a key gone with the packs (targets, packs) gets its own message below, saying what to write instead
    shape = {k: v for k, v in data.items() if k not in sic_backend.RETIRED}
    for err in sorted(Draft202012Validator(MANIFEST_SCHEMA).iter_errors(shape), key=lambda e: list(e.path)):
        key = next((str(p) for p in err.path), None) or (err.message.split("'")[1] if "'" in err.message else None)
        found = re.search(rf"^\s*{re.escape(key)}\s*:", text, re.M) if key else None
        line = text[: found.start()].count("\n") + 1 if found else 1
        where = "/".join(map(str, err.path)) or "project.yaml"
        report.error(f"{manifest}:{line}", f"E0270 {where}: {err.message}")
    for path, message in sic_backend.problems(data):
        # the line of the key: each key of the path searched after the one before it
        start = 0
        for key in path:
            found = re.compile(rf"^[ \t]*['\"]?{re.escape(key)}['\"]?[ \t]*:", re.M).search(text, start)
            start = found.start() if found else start
        report.error(f"{manifest}:{text[:start].count(chr(10)) + 1}", f"E0270 {'/'.join(path)}: {message}")
    m = re.search(r"^timezone:[ \t]*['\"]?([^'\"#\s]*)", text, re.M)
    if m is None:
        return
    import zoneinfo

    line = text[: m.start()].count("\n") + 1
    try:
        zoneinfo.ZoneInfo(m.group(1))
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        report.error(f"{manifest}:{line}",
                     f"E0272 timezone '{m.group(1)}' is not a zone of the tz database (Europe/Rome, America/New_York, UTC ...)")


def check_project(project: Path, report: Report, decls: list[Decl]):
    check_manifest(project, report)
    by_file: dict[Path, list[Decl]] = {}
    for d in decls:
        by_file.setdefault(d.file, []).append(d)
    modules = {d.name for d in decls if d.kind == "module"}

    for md, items in by_file.items():
        mods = [d for d in items if d.kind == "module"]
        if len(mods) != 1 or items[0].kind != "module":
            report.error(f"{md}:1", "E0006 each file declares exactly one module, first")
        for m in mods:
            for used in m.doc.get("uses", []):
                if used not in modules:
                    report.error(f"{md}:{m.line}", f"E0101 unknown module '{used}' in uses")

    seen: dict[tuple[str, str], Decl] = {}
    for d in decls:
        # Examples are named by their sentence; everything else shares one namespace
        # per kind family (types and entities share one, since both are types).
        family = {"entity": "type", "event": "type"}.get(d.kind, d.kind)
        if d.kind == "crud":
            continue
        key = (family, d.name)
        if key in seen:
            first = seen[key]
            report.error(
                f"{d.file}:{d.line}",
                f"E0107 {d.kind} '{d.name}' already declared at {first.file}:{first.line}",
            )
        else:
            seen[key] = d


def likes(decls: list[Decl], report: Report) -> None:
    """An example written `like: <another example>` starts as a copy of it: its own
    `given` comes after the other's, its `actor`, `now`, `when` and `then` replace the
    other's, and `with` changes only those inputs of the other's call. Resolved here, so
    every later check and the IR see a whole example (E0112: no such example, or a loop)."""
    import copy

    examples = {d.name: d for d in decls if d.kind == "example"}

    def whole(d: Decl, seen: tuple) -> dict | None:
        doc = d.doc
        if "like" not in doc:
            if "with" in doc:
                report.error(f"{d.file}:{d.line}", f"E0112 example '{d.name}': `it is called with` changes the call of the "
                                                    "scenario it copies, and it copies none (`Given the scenario \"...\"`)")
                return None
            return doc
        base = examples.get(doc["like"])
        if base is None:
            report.error(f"{d.file}:{d.line + line_of(d.node, ['like'])}",
                         f"E0112 example '{d.name}' copies the scenario '{doc['like']}', which is no example")
            return None
        if base.name in seen:
            report.error(f"{d.file}:{d.line}", f"E0112 example '{d.name}': the copies go round in a loop "
                                               f"({' -> '.join([*seen, base.name])})")
            return None
        start = whole(base, (*seen, base.name))
        if start is None:
            return None
        out = copy.deepcopy({k: v for k, v in start.items() if k != "example"})
        out = {"example": doc["example"], **out}
        out["given"] = list(out.get("given") or []) + copy.deepcopy(list(doc.get("given") or []))
        if not out["given"]:
            out.pop("given")
        for k in ("actor", "now", "when", "then"):
            if k in doc:
                out[k] = copy.deepcopy(doc[k])
        if "with" in doc:
            when = out.get("when") or {}
            if "call" not in when:
                report.error(f"{d.file}:{d.line + line_of(d.node, ['with'])}",
                             f"E0112 example '{d.name}': `it is called with` changes the inputs of a call, and "
                             f"'{base.name}' runs no call")
                return None
            out["when"] = {**when, "with": {**(when.get("with") or {}), **doc["with"]}}
        return out

    for d in list(examples.values()):
        if "like" in d.doc or "with" in d.doc:
            resolved = whole(d, (d.name,))
            if resolved is not None:
                d.doc = resolved


@dataclass
class Analysis:
    project: Path
    report: Report
    decls: list[Decl]
    files: list[Path]
    blocks: int
    model: object = None  # sic_check.Project, when the semantic checks ran
    semantic: str = "skipped"


def analyse(project: Path) -> Analysis:
    """Run checks 1-6 on a project and return what they found."""
    spec_dir = project / "spec"
    files = sorted(p.resolve() for p in spec_dir.rglob("*.md"))
    report = Report()
    decls: list[Decl] = []
    block_count = 0
    for md in files:
        for start, text, lang in blocks(md, report):
            block_count += 1
            check_block(md, start, text, report, decls, lang)
    check_project(project, report, decls)
    likes(decls, report)
    a = Analysis(project, report, decls, files, block_count)

    # 6. Semantics: names, types, compiler errors. Only on a structurally valid spec.
    if celpy is None:
        a.semantic = "skipped (pip install cel-python)"
    elif report.errors:
        a.semantic = "skipped: fix the errors above first"
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import sic_check

        a.model = sic_check.check(decls, report, line_of)
        a.semantic = "done"
    return a


def print_report(a: Analysis, extra: list[str] = ()) -> None:
    prefix = f"{a.project.resolve()}/"
    for line in a.report.errors + a.report.warnings:
        print(line.replace(prefix, "").replace(f"{a.project}/", ""))
    counts: dict[str, int] = {}
    for d in a.decls:
        counts[d.kind] = counts.get(d.kind, 0) + 1
    summary = ", ".join(f"{n} {k}" for k, n in sorted(counts.items()))
    cel = (
        f"{a.report.expressions} CEL expressions parsed"
        if celpy
        else f"{a.report.expressions} expressions found, CEL check skipped (pip install cel-python)"
    )
    print(f"\n{len(a.files)} files, {a.blocks} blocks, {len(a.decls)} declarations ({summary})")
    print(cel)
    print(f"semantic checks {a.semantic}")
    for line in extra:
        print(line)
    print(f"{len(a.report.errors)} errors, {len(a.report.warnings)} warnings")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    project = Path(argv[1])
    if not any((project / "spec").rglob("*.md")):
        print(f"no Markdown files in {project / 'spec'}")
        return 2
    a = analyse(project)
    print_report(a)
    return 1 if a.report.errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
