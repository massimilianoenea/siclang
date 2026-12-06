"""The documentation is in two languages and stays in step (D49).

English in docs/<name>.md, Italian in docs/it/<name>.md, README.md and README.it.md. For
every pair the check compares what a translation must keep: the same headings at the
same levels, the same table rows, the same code blocks with the same info strings, and no
link from one language into the other. Then it builds the site of each language with
Zensical in strict mode, so a broken link or anchor fails here and not on the site.

Usage: python3 tests/check_docs.py [--no-build]
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
IT = DOCS / "it"
ZENSICAL = "zensical==0.1.5"
CONFIGS = ["zensical.toml", "zensical.it.toml"]  # English first: the Italian site goes inside it

FENCE = re.compile(r"^(```+|~~~+)(.*)$")


def shape(text: str) -> dict[str, list]:
    """What a translation keeps: heading levels in order, table rows, code-block info strings."""
    headings, tables, fences = [], 0, []
    inside = None
    for line in text.splitlines():
        m = FENCE.match(line.strip())
        if inside:
            if m and m.group(1).startswith(inside) and not m.group(2).strip():
                inside = None
            continue
        if m:
            inside = m.group(1)
            fences.append(m.group(2).strip())
            continue
        h = re.match(r"^(#{1,6}) ", line)
        if h:
            headings.append(len(h.group(1)))
        elif line.lstrip().startswith("|"):
            tables += 1
    return {"heading levels": headings, "table rows": [tables], "code blocks": fences}


def pairs() -> list[tuple[Path, Path]]:
    out = [(ROOT / "README.md", ROOT / "README.it.md")]
    en = {p.name for p in DOCS.glob("*.md")}
    it = {p.name for p in IT.glob("*.md")}
    for name in sorted(en - it):
        problems.append(f"docs/{name} has no Italian version in docs/it/")
    for name in sorted(it - en):
        problems.append(f"docs/it/{name} has no English version in docs/")
    out += [(DOCS / n, IT / n) for n in sorted(en & it)]
    return out


def compare(en: Path, it: Path) -> None:
    a, b = shape(en.read_text()), shape(it.read_text())
    for what in a:
        if a[what] != b[what]:
            problems.append(f"{en.relative_to(ROOT)} and {it.relative_to(ROOT)} differ in {what}: "
                            f"{a[what]} / {b[what]}")
    for line_no, line in enumerate(en.read_text().splitlines(), 1):
        if re.search(r"\]\((\.\./)*(docs/)?it/", line) and en.name != "README.md":
            problems.append(f"{en.relative_to(ROOT)}:{line_no}: an English page links into docs/it/")


def build() -> None:
    """Both sites, strict, into a temporary folder: the repository is left as it was."""
    uvx = shutil.which("uvx")
    if not uvx:
        problems.append("uvx not found: the site was not built")
        return
    with tempfile.TemporaryDirectory() as tmp:
        # Zensical wants docs_dir inside the folder of its configuration: a copy of both
        shutil.copytree(DOCS, Path(tmp) / "docs")
        for name in CONFIGS:
            config = Path(tmp) / name
            shutil.copy(ROOT / name, config)
            run = subprocess.run([uvx, "--from", ZENSICAL, "zensical", "build", "-s", "-f", str(config)],
                                 cwd=tmp, capture_output=True, text=True)
            out = re.sub(r"\x1b\[[0-9;]*m", "", run.stdout + run.stderr)
            if run.returncode != 0:
                problems.append(f"the site of {name} does not build in strict mode:\n{out}")
                continue
            print(f"site of {name}: built")
        for page in ("index.html", "syntax/index.html", "it/index.html", "it/syntax/index.html"):
            if not (Path(tmp) / "site" / page).exists():
                problems.append(f"the site has no {page}")


problems: list[str] = []
for en, it in pairs():
    compare(en, it)
print(f"{len(list(DOCS.glob('*.md')))} pages in English, {len(list(IT.glob('*.md')))} in Italian")
if "--no-build" not in sys.argv:
    build()
for p in problems:
    print("FAIL", p)
print("ok" if not problems else f"{len(problems)} problems")
sys.exit(1 if problems else 0)
