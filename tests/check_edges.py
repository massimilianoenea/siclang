"""The edges of a spec in `sic verify` (#46): the random sessions aim at them
(tools/sic_edges.py) and the language's semantics are pinned down by a fixed list of
requests (tools/sic_semantics.py). A backend written by hand that gets one of them wrong
must fail the DEFAULT `sic verify` (3 sessions of 300 requests, seed 0; only the time
spent shrinking a failure is cut here, which changes what is printed, not what is found).

The backends here are the reference interpreter made wrong in one way: on an IR changed
on purpose (tools/sic_refdriver.py), or behind tests/backend/mutant_driver.py. On the two
examples' specs:

  - a comparison with now off by one on its edge (<= for <, < for <=, >= for >) in a
    schedule's where and in a require: only the random sessions can find it, running
    requests at the instant on the edge (a record written first when none is there);
  - an Integer sum written without its range check: sessions and semantics;
  - case-insensitive texts told apart in a merge, a unique key, an order;
  - the tie-break of a logic reversed (its cases), of an order_by dropped;
  - JavaScript's own trim, length and order of texts; Date.parse's timestamps; each
    input field checked whole in order; the permission before the input: the semantics.

The other mistakes must fail at least in the semantic phase, which is deterministic; the
sessions find most of them too, on most seeds, but that is not required here. And the
reference itself passes the semantics on both examples.

Usage: python3 tests/check_edges.py   (needs uv)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")

if "--inner" not in sys.argv:
    sys.exit(subprocess.run([UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with",
                             "cel-python", "--with", "gherkin-official", "python", __file__, "--inner"]).returncode)

sys.path.insert(0, str(TOOLS))
import sic_edges  # noqa: E402

PY = sys.executable
REF = [PY, str(TOOLS / "sic_refdriver.py")]
SESSIONS = "FAIL memory: random sessions"
ALLOW = "records and constraints before the permission"
SEMANTICS = "FAIL memory: the language's semantics"


def mutant(mode: str) -> list[str]:
    return [PY, str(ROOT / "tests" / "backend" / "mutant_driver.py"), str(TOOLS), mode]


def walk(node, fn):
    if isinstance(node, dict):
        fn(node)
        for v in node.values():
            walk(v, fn)
    elif isinstance(node, list):
        for v in node:
            walk(v, fn)


def flip(where, a: str, b: str):
    """An IR change: every comparison a under where(ir) becomes b."""
    def change(ir):
        walk(where(ir), lambda n: n.update(op=b) if n.get("k") == "binary" and n.get("op") == a else None)
        return ir
    return change


def drop_tie_break(ir):
    ir["operations"]["RoomsWithin"]["steps"][0]["read"]["order_by"].pop()  # [desc price, name] -> [desc price]
    return ir


SL, MR = "shopping-list", "meeting-rooms"
MUTANTS = [
    ("<= for < in item.bought_at < now - days(7)", SL, flip(lambda ir: ir["schedules"]["ArchiveBought"], "<", "<="),
     [SESSIONS, "its data after the request differs"]),
    ("< for <= in booking.starts_at <= now", MR,
     flip(lambda ir: ir["schedules"]["ExpireRequests"]["steps"][0], "<=", "<"), [SESSIONS]),
    ("<= for < in entry.at < now - days(30)", MR, flip(lambda ir: ir["schedules"]["PurgeLog"], "<", "<="), [SESSIONS]),
    (">= for > in input.booking.starts_at > now", MR,
     flip(lambda ir: ir["operations"]["ConfirmBooking"]["steps"][0], ">", ">="), [SESSIONS]),
    ("an Integer sum written unchecked", SL, "overflow", [SEMANTICS, "9007199254740"]),
    ("a case-sensitive merge", SL, "case-merge", [SEMANTICS, "AddItem.name: case-insensitive"]),
    ("a case-sensitive unique key", SL, "case-unique", [SEMANTICS, "Item.name: case-insensitive"]),
    ("a case-sensitive unique key", MR, "case-unique", [SEMANTICS, "CreateRoom.name: case-insensitive"]),
    ("a case-sensitive order", SL, "case-order", [SEMANTICS, "order of ItemsToBuy: by name"]),
    ("a case-sensitive order", MR, "case-order", [SEMANTICS, "order of RoomsWithin: by name"]),
    ("the tie-break of a logic reversed", SL,
     flip(lambda ir: ir["logic"]["OrderForShopping"]["guarantees"]["tie_break"], "<=", ">="),
     ["FAIL memory: logic OrderForShopping", "guarantees not met: tie_break"]),
    ("the tie-break of an order_by dropped", MR, drop_tie_break,
     [SEMANTICS, "order of RoomsWithin: by name, ties broken by the next keys"]),
    ("JavaScript's trim, length and order of texts", SL, "js-text", [SEMANTICS, "length in code points"]),
    ("JavaScript's trim, length and order of texts", MR, "js-text",
     [SEMANTICS, "trim: U+001C to U+001F and U+0085 are white space"]),
    ("Date.parse's timestamps", SL, "loose-time", [SEMANTICS, "now: four fraction digits"]),
    ("Date.parse's timestamps", MR, "loose-time", [SEMANTICS, "now: four fraction digits"]),
    ("each input field checked whole, in order", SL, "late-shape",
     [SEMANTICS, "the shape of the whole input before its records and constraints"]),
    ("each input field checked whole, in order", MR, "late-shape",
     [SEMANTICS, "the shape of the whole input before its records and constraints"]),
    ("the permission before the input", SL, "allow-first", [SEMANTICS, ALLOW]),
    ("the permission before the input", MR, "allow-first", [SEMANTICS, ALLOW]),
]

failures: list[str] = []


def expect(label: str, code: int, out: str, *needles: str, ok: bool = False) -> None:
    missing = [n for n in needles if n not in out]
    if (code == 0) != ok or missing:
        failures.append(f"{label}: exit {code}" + (f", missing {missing}" if missing else "") + f"\n{out[-4000:]}")
        print(f"FAIL {label}", flush=True)
    else:
        print(f"ok   {label}", flush=True)


def project(where: Path, name: str, example: str, driver: list[str]) -> Path:
    p = where / name
    shutil.copytree(ROOT / "examples" / example / "spec", p / "spec")
    (p / "project.yaml").write_text(f"name: {name}\nlanguage: 0.1\ntimezone: Europe/Rome\ntoolchain: sic@0.1.0\n"
                                    f"backend:\n  drivers:\n    memory: {json.dumps(driver)}\n", encoding="utf-8")
    return p


def sic(command: str, p: Path, *args: str) -> tuple[int, str]:
    r = subprocess.run([PY, str(TOOLS / "sic.py"), command, str(p), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900)
    return r.returncode, r.stdout + r.stderr


def ir_of(where: Path, example: str) -> dict:
    out = where / f"{example}.json"
    code, text = sic("ir", ROOT / "examples" / example, "-o", str(out))
    assert code == 0, text
    return json.loads(out.read_text(encoding="utf-8"))


def edges(irs: dict) -> None:
    """What the generator aims at, read from the examples' IRs."""
    sl, mr = sic_edges.edges(irs[SL]), sic_edges.edges(irs[MR])
    archive = sl.anchors.get(("schedule", "ArchiveBought"), [])
    got = {
        "a time anchor in ArchiveBought, 7 days before now": [str(a.offset) for a in archive] == ["-7 days, 0:00:00"],
        "a time anchor on the input in ConfirmBooking": [a.root for a in mr.anchors.get(("call", "ConfirmBooking"), [])]
        == ["input"],
        "the operands of existing.quantity + input.quantity": (sl.big_fields, sl.big_inputs)
        == ({("Item", "quantity")}, {("AddItem", "quantity")}),
        "the case-insensitive fields and inputs": (sl.ci_fields, mr.ci_inputs)
        == ({("Item", "name")}, {("CreateRoom", "name"), ("UpdateRoom", "name")}),
        "the fields an order or a logic sorts by": {("Item", "location"), ("Room", "price_per_hour")}
        <= sl.sort_fields | mr.sort_fields,
        "the spans the spec writes": sorted(str(s) for s in mr.spans)
        == ["30 days, 0:00:00", "7 days, 0:00:00", "8:00:00"],
        "an input compared with a field": ("Room", "price_per_hour")
        in mr.compared.get(("RoomsWithin", "max_price"), ()),
    }
    for label, ok in got.items():
        expect(f"edges: {label}", 0 if ok else 1, f"{label}: not found", ok=True)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="sic-edges-") as tmp:
        tmp = Path(tmp)
        irs = {ex: ir_of(tmp, ex) for ex in (SL, MR)}
        edges(irs)
        jobs = []
        for ex in (SL, MR):
            jobs.append((f"the reference passes the semantics on {ex}", project(tmp, f"ref-{ex}", ex, REF),
                         ["--sessions", "0"], ["OK   memory: the language's semantics ("], True))
        for k, (label, ex, change, needles) in enumerate(MUTANTS):
            if callable(change):
                path = tmp / f"mutant-{k}.json"
                path.write_text(json.dumps(change(json.loads(json.dumps(irs[ex])))), encoding="utf-8")
                driver = REF + [str(path)]
            else:
                driver = mutant(change)
            jobs.append((f"{label} ({ex}) fails the default sic verify", project(tmp, f"mutant-{k}", ex, driver),
                         ["--shrink-seconds", "5"], needles, False))
        with ThreadPoolExecutor(max_workers=max(2, min(8, os.cpu_count() or 2))) as pool:
            results = list(pool.map(lambda j: sic("verify", j[1], *j[2]), jobs))
        for (label, _, _, needles, ok), (code, out) in zip(jobs, results):
            expect(label, code, out, *needles, ok=ok)
    for f in failures:
        print(f"\n{f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
