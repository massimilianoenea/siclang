"""What the hidden acceptance tests of every benchmark project share: starting the application
with its ./start.sh (PORT, DATA_FILE) on a free port and a fresh data file, requests to its
HTTP API, and the checks with their results. Standard library only.

A project's accept.py defines STEPS (one function per step, taking the App and a Check) and
calls main(sys.argv, STEPS).
"""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path


def instant(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


class App:
    def __init__(self, workspace: Path):
        self.workspace = workspace
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.data = tempfile.mkdtemp(prefix="bench-data-")
        env = {**os.environ, "PORT": str(self.port), "DATA_FILE": os.path.join(self.data, "data.db")}
        self.log = open(os.path.join(self.data, "server.log"), "w", encoding="utf-8")
        self.proc = subprocess.Popen(["./start.sh"], cwd=workspace, env=env, stdout=self.log, stderr=self.log,
                                     start_new_session=True)
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=1):
                    return
            except OSError:
                if self.proc.poll() is not None:
                    break
                time.sleep(0.2)
        self.stop()
        raise RuntimeError("the application did not start")

    def stop(self):
        try:
            os.killpg(self.proc.pid, signal.SIGTERM)
            self.proc.wait(timeout=10)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.log.close()

    def req(self, method: str, path: str, body=None, user: str | None = None, now: str | None = None):
        data = None if body is None else json.dumps(body).encode()
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method)
        r.add_header("Content-Type", "application/json")
        if user is not None:
            r.add_header("X-User", user)
        if now is not None:
            r.add_header("X-Now", now)
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                status, raw = resp.status, resp.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        try:
            return status, json.loads(raw) if raw else None
        except ValueError:
            return status, raw.decode(errors="replace")[:200]


class Check:
    def __init__(self):
        self.results: list[tuple[str, bool, str]] = []

    def eq(self, name: str, got, want):
        ok = got == want
        self.results.append((name, ok, "" if ok else f"got {got!r}, want {want!r}"[:300]))
        return ok


def err(code: str):
    return {"error": code}


def run(workspace: Path, steps: list, last: int) -> dict:
    out = {"steps": {}}
    for n, fn in enumerate(steps[:last], 1):
        c = Check()
        try:
            app = App(workspace)
        except RuntimeError as e:
            out["steps"][n] = {"passed": 0, "total": None, "failing": [str(e)]}
            continue
        try:
            fn(app, c)
        except Exception as e:  # noqa: BLE001: a crash of the test is a failure of the app's answers
            c.results.append((f"{fn.__name__} stopped", False, f"{type(e).__name__}: {e}"[:300]))
        finally:
            app.stop()
        out["steps"][n] = {"passed": sum(ok for _, ok, _ in c.results), "total": len(c.results),
                           "failing": [f"{name}: {why}" for name, ok, why in c.results if not ok]}
    out["passed"] = sum(s["passed"] for s in out["steps"].values())
    out["total"] = sum(s["total"] or 0 for s in out["steps"].values())
    return out


def main(argv: list[str], steps: list) -> int:
    workspace, last = Path(argv[1]).resolve(), int(argv[2])
    res = run(workspace, steps, last)
    for n, s in res["steps"].items():
        print(f"step {n}: {s['passed']}/{s['total']}")
        for f in s["failing"]:
            print(f"  FAIL {f}")
    print(f"{res['passed']}/{res['total']} passed")
    if "-o" in argv:
        Path(argv[argv.index("-o") + 1]).write_text(json.dumps(res, indent=1), encoding="utf-8")
    return 0 if res["passed"] == res["total"] else 1
