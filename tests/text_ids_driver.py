"""A driver with text ids, for tests/check_ids.py and tests/check_backend.py: it runs
another driver and gives its records ids like "t7" instead of 7, as a backend on a
database with UUID or text keys would. Every id in a request goes back to the inner driver's integers; every id in
an answer becomes text. The ready line says "ids": "text".

Usage: python text_ids_driver.py PROJECT TOOLS COMMAND...   (sic verify starts it)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

project, tools, cmd = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
sys.path.insert(0, str(tools))
import sic  # noqa: E402
import sic_verify as V  # noqa: E402

_, ir = sic.load(project)
ids = V.Ids(ir)
calls = {c["name"]: c for c in V.contract.calls(ir)}
allowed = {c["name"]: c for c in V.contract.allowed(ir)}
logics = {c["name"]: c for c in V.contract.logics(ir)}
FAR = 10**13  # an integer the inner driver has not given: where a text id it has not got goes
far: dict[str, int] = {}


def inner_id(entity, v):
    """A request's id -> the inner driver's: "t7" is 7; another text, an id nobody has; what
    is not text, something the inner driver rejects too."""
    if isinstance(v, str):
        if v.startswith("t") and v[1:].isdigit():
            return int(v[1:])
        return far.setdefault(v, FAR + len(far))
    return "not an id"


def text_id(entity, v):
    return f"t{v}" if isinstance(v, int) and not isinstance(v, bool) else v


def user(u):
    return inner_id("User", u) if isinstance(u, str) else u if u is None or isinstance(u, dict) else "not an id"


def request(m: dict) -> dict:
    m = dict(m)
    if "user" in m:
        m["user"] = user(m["user"])
    if isinstance(m.get("pin"), dict) and "user" in m["pin"]:
        m["pin"] = {**m["pin"], "user": user(m["pin"]["user"])}
    if m.get("seed") in ids.ents and isinstance(m.get("values"), dict):
        fields = ids.ents[m["seed"]]["fields"]
        m["values"] = {n: ids.walk(fields[n], x, inner_id) if n in fields else x for n, x in m["values"].items()}
    for kind, table in (("call", calls), ("allowed", allowed)):
        c = table.get(m.get(kind)) if kind in m else None
        if c and isinstance(m.get("input"), dict):
            m["input"] = {n: ids.walk(c["input"][n], x, inner_id) if n in c["input"] else x
                          for n, x in m["input"].items()}
    c = logics.get(m.get("logic")) if "logic" in m else None
    if c and isinstance(m.get("input"), dict):
        m["input"] = {n: ids.walk(c["input"][n], x, inner_id) if n in c["input"] else x for n, x in m["input"].items()}
    if isinstance(m.get("together"), list):
        m["together"] = [request(c) if isinstance(c, dict) else c for c in m["together"]]
    return m


def outer_id(entity, v):
    """An answer's id -> text: back to the one the request gave, if it was one nobody has."""
    back = {i: t for t, i in far.items()}
    return back.get(v, text_id(entity, v))


def answer(m: dict, a: dict) -> dict:
    if "ok" not in a or a["ok"] is None:
        return a
    if isinstance(m.get("together"), list) and isinstance(a["ok"], list):
        return {**a, "ok": [answer(c, x) if isinstance(c, dict) and isinstance(x, dict) else x
                            for c, x in zip(m["together"], a["ok"])]}
    if m.get("logic") in logics:
        return {**a, "ok": ids.walk(logics[m["logic"]]["output"], a["ok"], outer_id)}
    if "seed" in m:
        return {**a, "ok": text_id(m["seed"], a["ok"])}
    if "dump" in m and isinstance(a["ok"], dict):
        return {**a, "ok": {e: [ids.record(e, r, text_id) for r in rows] if e in ids.ents else rows
                            for e, rows in a["ok"].items()}}
    c = calls.get(m.get("call")) if "call" in m else None
    if c and c["output"]:
        return {**a, "ok": ids.walk(c["output"], a["ok"], text_id)}
    return a


env = {k: v for k, v in os.environ.items() if k != "SIC_DRIVER_OUT"}
inner = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env, bufsize=1)
fd = os.environ.get("SIC_DRIVER_OUT")
out = os.fdopen(int(fd), "w", buffering=1) if fd else sys.stdout
ready = json.loads(inner.stdout.readline())
out.write(json.dumps({**ready, "ids": "text"}) + "\n")
for line in sys.stdin:
    if not line.strip():
        continue
    try:
        m = json.loads(line)
    except ValueError:
        m = None
    if not isinstance(m, dict):
        inner.stdin.write(line if line.endswith("\n") else line + "\n")
        inner.stdin.flush()
        out.write(inner.stdout.readline())
        continue
    sent = request(m)
    inner.stdin.write(json.dumps(sent) + "\n")
    inner.stdin.flush()
    a = json.loads(inner.stdout.readline())
    out.write(json.dumps(answer(m, a)) + "\n")
inner.stdin.close()
inner.wait()
