"""Examples and fixtures are written in Gherkin (D61): a ```gherkin sic block holds one
Feature whose Scenarios are the examples, and whose Scenarios tagged @fixture are the
fixtures. The established Gherkin parser reads the block; each Scenario becomes the
example (or fixture) document the rest of sic works on, so everything after the parse is
the same. The steps are fixed; each document starts on its Scenario's line, so errors
point near the step that caused them.

    Scenario: <example name>
      Given the scenario "<other example>"          starts as a copy of it (like)
      Given the fixture <name>                        the fixture's records
      Given these <Type> exist:                       one record per row; the column `as`
        | as | field | ... |                          names it, an empty cell leaves the
        | anna | ... |                                 field unset
      Given this <Type> exists:                       the same, one row
      Given I am <name>                               the caller (me)
      Given it is <instant>                           the time (now)
      When I call <Operation> [with { ... }]          a call, its inputs as YAML flow data
      When the schedule <Name> runs                   a scheduled task
      When it is called with { ... }                  changes inputs of the copied call
      Then it fails with <error>                      the expected error
      Then there are <n> <Type> [as x] [where <expr>]   (or: there is 1 <Type>)
      Then a <Type> exists [as x] [where <expr>]
      Then no <Type> exists [as x] [where <expr>]
      Then <expression>                               a CEL expression that must be true

    @fixture
    Scenario: <fixture name>
      Given ...                                       only the fixture and records steps
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime

from gherkin.errors import CompositeParserException, ParserException
from gherkin.parser import Parser
from gherkin.token_scanner import TokenScanner

STEPS = __doc__.split("    Scenario: <example name>\n", 1)[1]
SIMPLE = re.compile(r"[\w.+:@-]+")
YAML11_TRAPS = re.compile(r"^(y|Y|yes|Yes|YES|n|N|no|No|NO|on|On|ON|off|Off|OFF|[0-9]+(:[0-5][0-9])+)$")


class GherkinError(Exception):
    """E0008: a block that does not parse as Gherkin, or a step that is none of the steps."""

    def __init__(self, line: int, msg: str):
        super().__init__(msg)
        self.line = line


def _q(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def _cell(cell: str) -> str:
    """A table cell as a YAML flow value: data written as it is, a plain word unquoted."""
    if cell[:1] in "{[\"'":
        return cell
    return cell if SIMPLE.fullmatch(cell) and not YAML11_TRAPS.match(cell) else _q(cell)


def _check(text: str) -> dict:
    m = re.fullmatch(r"it fails with (\w+)", text)
    if m:
        return {"error": m.group(1)}
    m = re.fullmatch(r"there (?:are|is) (\d+) (\w+)(?: as (\w+))?(?: where (.+))?", text)
    if m:
        c = {"count": m.group(2), "equals": int(m.group(1))}
    else:
        m = re.fullmatch(r"(a|an|no) (\w+) exists(?: as (\w+))?(?: where (.+))?", text)
        if not m:
            return {"expect": text}
        c = {"none" if m.group(1) == "no" else "exists": m.group(2)}
    if m.group(3):
        c["as"] = m.group(3)
    if m.group(4):
        c["where"] = m.group(4)
    return c


def _records(st: dict, ln: int, typ: str) -> list[tuple[int, str]]:
    rows = (st.get("dataTable") or {}).get("rows") or []
    if len(rows) < 2:
        raise GherkinError(ln, "a table follows, with a header row and one row per record")
    head = [c["value"] for c in rows[0]["cells"]]
    if "as" not in head:
        raise GherkinError(ln, "the table needs an `as` column, the record's name")
    out = []
    for r in rows[1:]:
        vals = dict(zip(head, (c["value"] for c in r["cells"])))
        fields = ", ".join(f"{k}: {_cell(v)}" for k, v in vals.items() if k != "as" and v != "")
        out.append((r["location"]["line"], f"  - {{ create: {typ}, as: {vals['as']}, set: {{ {fields} }} }}"))
    return out


def scenario(sc: dict, fixture: bool) -> list[tuple[int, str]]:
    """The YAML lines of one example or fixture, each with the block line it belongs to."""
    line0 = sc["location"]["line"]
    name = sc["name"].strip()
    if fixture and not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        raise GherkinError(line0, f"a fixture's name is a snake_case name, got {name!r}")
    out = [(line0, f"fixture: {name}" if fixture else f"example: {_q(name)}")]
    given: list[tuple[int, str]] = []
    top: list[tuple[int, str]] = []
    checks: list[tuple[int, str]] = []
    stage = "Given"
    for st in sc["steps"]:
        kw, text, ln = st["keyword"].strip(), st["text"].strip(), st["location"]["line"]
        if kw in ("Given", "When", "Then"):
            stage = kw
        elif kw not in ("And", "But", "*"):
            raise GherkinError(ln, f"unknown keyword {kw!r}")
        if fixture and stage != "Given":
            raise GherkinError(ln, "a fixture only has Given steps: the fixtures and records it creates")
        if stage == "Given":
            if m := re.fullmatch(r"the fixture (\w+)", text):
                given.append((ln, f"  - fixture: {m.group(1)}"))
            elif m := re.fullmatch(r"(?:these (\w+) exist|this (\w+) exists):", text):
                given += _records(st, ln, m.group(1) or m.group(2))
            elif fixture:
                raise GherkinError(ln, f"unknown fixture step {text!r}: a fixture has `the fixture <name>`, "
                                       "`these <Type> exist:` and `this <Type> exists:`")
            elif m := re.fullmatch(r'the scenario "(.+)"', text):
                top.append((ln, f"like: {_q(m.group(1))}"))
            elif m := re.fullmatch(r"I am (\w+)", text):
                top.append((ln, f"actor: {m.group(1)}"))
            elif m := re.fullmatch(r"it is (\S+)", text):
                top.append((ln, f"now: {_q(m.group(1))}"))
            else:
                raise GherkinError(ln, f"unknown Given step {text!r}; the steps are:\n{STEPS}")
        elif stage == "When":
            if m := re.fullmatch(r"I call (\w+)(?: with (\{.*\}))?", text):
                top.append((ln, f"when: {{ call: {m.group(1)}" + (f", with: {m.group(2)}" if m.group(2) else "") + " }"))
            elif m := re.fullmatch(r"the schedule (\w+) runs", text):
                top.append((ln, f"when: {{ schedule: {m.group(1)} }}"))
            elif m := re.fullmatch(r"it is called with (\{.*\})", text):
                top.append((ln, f"with: {m.group(1)}"))
            else:
                raise GherkinError(ln, f"unknown When step {text!r}; the steps are:\n{STEPS}")
        else:
            c = _check(text)
            if "error" in c:
                top.append((ln, f"then: {{ error: {c['error']} }}"))
            else:
                checks.append((ln, "  - { " + ", ".join(
                    f"{k}: {v if isinstance(v, int) or k in ('count', 'exists', 'none', 'as') else _q(v)}"
                    for k, v in c.items()) + " }"))
    if fixture and not given:
        raise GherkinError(line0, "a fixture has at least one Given step")
    if given:
        out.append((given[0][0], "given:"))
        out += given
    out += top
    if checks:
        out.append((checks[0][0], "then:"))
        out += checks
    return out


def to_yaml(text: str) -> str:
    """The text of a ```gherkin sic block as the YAML documents it stands for, each line
    on the block line it came from where it can (blank lines are free in YAML)."""
    try:
        doc = Parser().parse(TokenScanner(text))
    except (CompositeParserException, ParserException) as e:
        first = str(e).splitlines()[0]
        m = re.match(r"\((\d+):\d+\): (.*)", first)
        raise GherkinError(int(m.group(1)) if m else 1, m.group(2) if m else first) from None
    feature = doc.get("feature")
    if not feature:
        raise GherkinError(1, "a gherkin sic block holds one Feature with its Scenarios")
    lines: list[str] = []
    for child in feature["children"]:
        sc = child.get("scenario")
        if not sc:
            raise GherkinError(1, "a gherkin sic block holds only Scenarios: no Background, no Rule")
        tags = [t["name"] for t in sc.get("tags") or []]
        if any(t != "@fixture" for t in tags):
            raise GherkinError(sc["location"]["line"], f"the only tag is @fixture, got {' '.join(tags)}")
        if sc.get("examples") or sc["keyword"].strip() not in ("Scenario", "Example"):
            raise GherkinError(sc["location"]["line"], "no Scenario Outline: one Scenario for each example")
        if lines:
            lines.append("---")
        for ln, t in scenario(sc, bool(tags)):
            while len(lines) + 1 < ln:
                lines.append("")
            lines.append(t)
    return "\n".join(lines) + "\n"


# Writing Gherkin from example documents: for sic verify, which proposes an example.

def _flow(v) -> str:
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k}: {_flow(x)}" for k, x in v.items()) + " }"
    if isinstance(v, list):
        return "[" + ", ".join(_flow(x) for x in v) + "]"
    if isinstance(v, bool):
        return str(v).lower()
    if v is None:
        return "null"
    if isinstance(v, datetime):
        ms = v.microsecond // 1000
        return v.strftime("%Y-%m-%dT%H:%M:%S") + (f".{ms:03d}" if ms else "") + "Z"
    if isinstance(v, date):
        return v.isoformat()
    s = str(v)
    if isinstance(v, (int, float)):
        return s
    if not SIMPLE.fullmatch(s) or YAML11_TRAPS.match(s) or re.fullmatch(r"[-+]?[0-9][0-9_.eE+-]*|true|false|null|~", s):
        return _q(s)
    return s


def render(doc: dict) -> str:
    """One example or fixture document as its Gherkin Scenario, indented for a Feature."""
    fixture = "fixture" in doc
    out = (["  @fixture", f"  Scenario: {doc['fixture']}"] if fixture else [f"  Scenario: {doc['example']}"])
    kw = iter(["Given"] + ["And"] * 9999)
    if "like" in doc:
        out.append(f'    {next(kw)} the scenario "{doc["like"]}"')
    given = doc.get("given") or []
    i = 0
    while i < len(given):
        g = given[i]
        if "fixture" in g:
            out.append(f"    {next(kw)} the fixture {g['fixture']}")
            i += 1
            continue
        typ, rows = g["create"], []
        while i < len(given) and given[i].get("create") == typ:
            rows.append({"as": given[i]["as"], **(given[i].get("set") or {})})
            i += 1
        cols = list(dict.fromkeys(k for r in rows for k in r))
        many = len(rows) > 1
        out.append(f"    {next(kw)} {'these' if many else 'this'} {typ} {'exist' if many else 'exists'}:")
        table = [cols] + [[_flow(r[c]).replace("|", "\\|") if c in r else "" for c in cols] for r in rows]
        width = [max(len(row[j]) for row in table) for j in range(len(cols))]
        for row in table:
            out.append("      | " + " | ".join(c.ljust(w) for c, w in zip(row, width)) + " |")
    if "actor" in doc:
        out.append(f"    {next(kw)} I am {doc['actor']}")
    if "now" in doc:
        out.append(f"    {next(kw)} it is {_flow(doc['now'])}")
    w = doc.get("when")
    if isinstance(w, dict) and "call" in w:
        out.append(f"    When I call {w['call']}" + (f" with {_flow(w['with'])}" if w.get("with") else ""))
    elif isinstance(w, dict) and "schedule" in w:
        out.append(f"    When the schedule {w['schedule']} runs")
    if "with" in doc:
        out.append(f"    {'And' if w else 'When'} it is called with {_flow(doc['with'])}")
    then = doc.get("then")
    tk = iter(["Then"] + ["And"] * 9999)
    if isinstance(then, dict):
        out.append(f"    Then it fails with {then['error']}")
    for t in then if isinstance(then, list) else []:
        k = next(tk)
        if "expect" in t:
            out.append(f"    {k} {t['expect']}")
            continue
        a = f" as {t['as']}" if "as" in t else ""
        wh = f" where {t['where']}" if "where" in t else ""
        if "count" in t:
            out.append(f"    {k} there {'is' if t['equals'] == 1 else 'are'} {t['equals']} {t['count']}{a}{wh}")
        else:
            key = "none" if "none" in t else "exists"
            art = "no" if key == "none" else ("an" if t[key][0] in "AEIOU" else "a")
            out.append(f"    {k} {art} {t[key]} exists{a}{wh}")
    return "\n".join(out)


def feature(name: str, docs: list[dict]) -> str:
    """A ```gherkin sic block's text: a Feature holding these examples and fixtures."""
    return f"Feature: {name}\n\n" + "\n\n".join(render(d) for d in docs) + "\n"
