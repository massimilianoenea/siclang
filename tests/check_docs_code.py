"""The documentation says what the code does.

tests/check_docs.py keeps the two languages in step; this check keeps the documentation in
step with the code. It reads every page in both languages and the two READMEs, except
docs/decisions.md and docs/plan.md, which record what was true when they were written, and
the skill that teaches an agent to use sic (skills/siclang), which must not teach what sic
does not do.

1. Specification blocks: every ```yaml sic and ```gherkin sic block is valid SicLang as
   far as a block on its own can be (the compiler's first checks, E0001 to E0008: YAML
   without aliases or tags, a declaration its schema accepts, examples in Gherkin with
   its steps). A block can stay short, but not wrong.
2. Error codes: every code a table of the documentation explains is one the compiler can
   give, and every code the compiler can give is explained in a table. Every code the
   skill names is one the compiler can give.
3. Commands: every `sic <command>` the documentation writes is a command of sic, with
   options that command has (as sic's own usage gives them); every command of sic is in
   the table of the in-brief page, in both languages.

Usage: python3 tests/check_docs_code.py   (needs uv: run it as tests/run_all.py does)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import sic  # noqa: E402
import validate_spec  # noqa: E402

DOCS = ROOT / "docs"
SKILL = ROOT / "skills" / "siclang"
LOGS = {"decisions.md", "plan.md"}
FENCE = re.compile(r"^\s*(```+|~~~+)(.*)$")
INLINE = re.compile(r"`([^`\n]+)`")
# `sic <command>`, not `sic-driver@0.1`, `tools/sic.py` or `siclang`
SIC = re.compile(r"(?<![\w./-])sic\s+([a-z][a-z-]*|--[a-z-]+)((?:\s+[^\s`]+)*)")
EMITTED = re.compile(r"""["']([EW]\d{4})\b""")
NAMED = re.compile(r"\b([EW]\d{4})\b")
SHELL = {"bash", "sh", "shell", "console", "text"}
TABLE_CODE = re.compile(r"^\|\s*`?([EW]\d{4})`?\s*\|")


def pages() -> list[Path]:
    found = [p for p in sorted(DOCS.glob("*.md")) + sorted((DOCS / "it").glob("*.md")) if p.name not in LOGS]
    return found + [ROOT / "README.md", ROOT / "README.it.md"] + skill()


def skill() -> list[Path]:
    return sorted(SKILL.rglob("*.md"))


def parts(text: str):
    """(kind, info, first line, text): code blocks with their info string, and prose."""
    lines = text.splitlines()
    i, prose, start = 0, [], 1
    while i < len(lines):
        m = FENCE.match(lines[i])
        if m:
            yield "prose", "", start, "\n".join(prose)
            fence, info, first = m.group(1), m.group(2).strip(), i + 2
            j = i + 1
            while j < len(lines) and not (lines[j].strip().startswith(fence) and not lines[j].strip()[len(fence):].strip()):
                j += 1
            yield "code", info, first, "\n".join(lines[i + 1:j])
            prose, start, i = [], j + 2, j + 1
            continue
        prose.append(lines[i])
        i += 1
    yield "prose", "", start, "\n".join(prose)


def rel(p: Path) -> str:
    return str(p.relative_to(ROOT))


def spec_blocks(bad: list[str]) -> int:
    n = 0
    for page in pages():
        for kind, info, first, text in parts(page.read_text(encoding="utf-8")):
            lang = info.split()[:2]
            if kind != "code" or lang not in (["yaml", "sic"], ["gherkin", "sic"]):
                continue
            n += 1
            report = validate_spec.Report()
            validate_spec.check_block(Path(rel(page)), first, text + "\n", report, [], lang[0])
            bad.extend(f"{e}  (a specification block in the documentation)" for e in report.errors)
    return n


def error_codes(bad: list[str]) -> int:
    emitted = set()
    for f in sorted((ROOT / "tools").glob("*.py")):
        emitted |= set(EMITTED.findall(f.read_text(encoding="utf-8")))
    explained: dict[str, str] = {}
    for page in pages():
        for i, line in enumerate(page.read_text(encoding="utf-8").splitlines(), 1):
            m = TABLE_CODE.match(line)
            if m:
                explained.setdefault(m.group(1), f"{rel(page)}:{i}")
    for page in skill():
        for code in sorted(set(NAMED.findall(page.read_text(encoding="utf-8"))) - emitted):
            bad.append(f"{rel(page)}: names {code}, which the compiler never gives")
    for code in sorted(set(explained) - emitted):
        bad.append(f"{explained[code]}: {code} is explained, but the compiler never gives it")
    for code in sorted(emitted - set(explained)):
        bad.append(f"tools/: the compiler can give {code}, but no table of the documentation explains it")
    return len(emitted)


def usage() -> dict[str, set[str]]:
    """The options of each command, from sic's usage (what `sic` prints), each one checked
    against the parsers in tools/sic.py."""
    source = (ROOT / "tools" / "sic.py").read_text(encoding="utf-8")
    options: dict[str, set[str]] = {c: set() for c in sic.COMMANDS}
    current = None
    for line in (sic.__doc__ or "").splitlines():
        m = re.match(r"\s{2}sic\.py (\w+)", line)
        if m:
            current = m.group(1)
        if current in options and (m or line.startswith(" " * 23)):
            options[current] |= set(re.findall(r"(?<![\w-])(--?[a-z][a-z-]*)", line.split("  ", 2)[-1] if not m else line))
    for c, opts in options.items():
        for o in opts:
            if f'"{o}"' not in source:
                raise SystemExit(f"tools/sic.py: the usage of sic {c} names {o}, which no parser in sic.py has")
    return options


def commands(bad: list[str]) -> int:
    options = usage()
    n = 0
    for page in pages():
        for kind, info, first, text in parts(page.read_text(encoding="utf-8")):
            if kind == "code" and info.split()[:1] and info.split()[0] not in SHELL:
                continue  # a diagram's labels or a file's content, not a command line
            spans = text.splitlines() if kind == "code" else INLINE.findall(text)
            for span in spans:
                for m in SIC.finditer(span):
                    n += 1
                    name, rest = m.group(1), m.group(2)
                    where = f"{rel(page)}: `{m.group(0).strip()}`"
                    if name == "--version":
                        continue
                    if name not in options:
                        gone = " (gone with the packs, D52)" if name in sic.GONE else ""
                        bad.append(f"{where}: sic has no command {name}{gone}")
                        continue
                    for opt in re.findall(r"(?<![\w-])(--?[a-z][a-z-]*)", rest):
                        if opt not in options[name]:
                            bad.append(f"{where}: sic {name} has no option {opt}")
    for index in (DOCS / "index.md", DOCS / "it" / "index.md"):
        text = index.read_text(encoding="utf-8")
        for c in sic.COMMANDS:
            if not re.search(rf"^\|\s*`sic {c}\b", text, re.M):
                bad.append(f"{rel(index)}: the table of the commands has no sic {c}")
    return n


def main() -> int:
    bad: list[str] = []
    blocks = spec_blocks(bad)
    codes = error_codes(bad)
    uses = commands(bad)
    for line in bad:
        print(f"FAIL {line}")
    print(f"{blocks} specification blocks, {codes} error codes, {uses} uses of sic: "
          + ("ok" if not bad else f"{len(bad)} problems"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
