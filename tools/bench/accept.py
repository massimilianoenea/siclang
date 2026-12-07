"""The hidden acceptance tests of the benchmark: black-box, through the HTTP API the briefs
fix, the same for both arms and never shown to the agent.

    python3 tools/bench/accept.py <workspace> <last step> [-o result.json]

Starts the application with its ./start.sh (PORT, DATA_FILE), a fresh data file for each
step's group, and runs the tests of steps 1 to <last step>. Prints one line per failing
test and the counts; -o writes them as JSON. Standard library only.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

T0 = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def at(**kw) -> str:
    t = T0 + timedelta(**kw)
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


# Each group gets a fresh application. Users and items are made inside each test.

def users(app: App, prefix: str, roles=("member", "member", "librarian")) -> list[str]:
    out = []
    for i, role in enumerate(roles):
        email = f"{prefix}{i}@office.com"
        app.req("POST", "/users", {"email": email, "name": f"{prefix} {i}", "role": role})
        out.append(email)
    return out


def item(app: App, lib: str, title: str) -> int:
    s, b = app.req("POST", "/items", {"title": title}, lib)
    return b["id"] if s == 201 and isinstance(b, dict) else -1


def borrow(app: App, user: str, item_id: int, now: str | None = None):
    return app.req("POST", "/loans", {"item_id": item_id}, user, now)


def step1(app: App, c: Check):
    s, b = app.req("POST", "/users", {"email": "ana@office.com", "name": "Ana", "role": "member"})
    c.eq("register answers 201", s, 201)
    c.eq("register answers the user", {k: b.get(k) for k in ("email", "name", "role")} if isinstance(b, dict) else b,
         {"email": "ana@office.com", "name": "Ana", "role": "member"})
    c.eq("register gives an id", isinstance(b, dict) and isinstance(b.get("id"), int), True)
    c.eq("an email in another case is taken",
         app.req("POST", "/users", {"email": "ANA@office.com", "name": "Ana 2", "role": "member"}), (409, err("email_taken")))
    c.eq("a blank name is invalid", app.req("POST", "/users", {"email": "b1@office.com", "name": "   ", "role": "member"})[0], 400)
    c.eq("a name of 61 characters is invalid",
         app.req("POST", "/users", {"email": "b2@office.com", "name": "x" * 61, "role": "member"})[0], 400)
    c.eq("a name of 60 characters is fine",
         app.req("POST", "/users", {"email": "b3@office.com", "name": "x" * 60, "role": "member"})[0], 201)
    c.eq("an unknown role is invalid", app.req("POST", "/users", {"email": "b4@office.com", "name": "B", "role": "boss"})[0], 400)
    c.eq("a missing email is invalid", app.req("POST", "/users", {"name": "B", "role": "member"})[0], 400)

    m1, m2, lib = users(app, "s1u")
    c.eq("no X-User is 401", app.req("GET", "/items"), (401, err("unauthenticated")))
    c.eq("an unknown X-User is 401", app.req("GET", "/items", user="nobody@office.com"), (401, err("unauthenticated")))
    c.eq("a member cannot add items", app.req("POST", "/items", {"title": "Drill"}, m1), (403, err("forbidden")))
    c.eq("a title of 101 characters is invalid", app.req("POST", "/items", {"title": "x" * 101}, lib)[0], 400)
    c.eq("a blank title is invalid", app.req("POST", "/items", {"title": "  "}, lib)[0], 400)
    s, b = app.req("POST", "/items", {"title": "banana"}, lib)
    c.eq("adding an item answers 201 and available", (s, isinstance(b, dict) and b.get("available")), (201, True))
    banana = b.get("id") if isinstance(b, dict) else -1
    apple = item(app, lib, "Apple")
    cherry = item(app, lib, "cherry")
    apple2 = item(app, lib, "apple")
    s, b = app.req("GET", "/items", user=m1)
    c.eq("items by title ignoring case, then id",
         [x.get("id") for x in b] if isinstance(b, list) else b, [apple, apple2, banana, cherry])

    s, b = borrow(app, m1, apple, at())
    c.eq("borrowing answers 201", s, 201)
    c.eq("a loan answers item_id and borrowed_at",
         {k: b.get(k) for k in ("item_id", "borrowed_at")} if isinstance(b, dict) else b,
         {"item_id": apple, "borrowed_at": at()})
    loan = b.get("id") if isinstance(b, dict) else -1
    c.eq("a borrowed item is not available",
         [x.get("available") for x in app.req("GET", "/items", user=m1)[1] if x.get("id") == apple], [False])
    c.eq("an item on loan cannot be borrowed", borrow(app, m2, apple), (409, err("item_on_loan")))
    c.eq("a missing item is 404", borrow(app, m2, 99999), (404, err("not_found")))
    c.eq("someone else cannot return it", app.req("POST", f"/loans/{loan}/return", None, m2), (403, err("forbidden")))
    c.eq("a missing loan is 404", app.req("POST", "/loans/99999/return", None, m1), (404, err("not_found")))
    s, b = app.req("POST", f"/loans/{loan}/return", None, m1, at(hours=1))
    c.eq("the borrower returns it", (s, b.get("returned_at") if isinstance(b, dict) else b), (200, at(hours=1)))
    c.eq("a loan cannot be returned twice", app.req("POST", f"/loans/{loan}/return", None, m1), (409, err("already_returned")))
    c.eq("a returned item is available again",
         [x.get("available") for x in app.req("GET", "/items", user=m1)[1] if x.get("id") == apple], [True])

    ids = [item(app, lib, f"Book {i}") for i in range(4)]
    later, earlier = borrow(app, m2, ids[0], at(hours=5)), borrow(app, m2, ids[1], at(hours=2))
    borrow(app, m2, ids[2], at(hours=3))
    c.eq("a fourth item is too many", borrow(app, m2, ids[3], at(hours=4)), (409, err("too_many_loans")))
    s, b = app.req("GET", "/loans/mine", user=m2)
    c.eq("my loans, oldest first", [x.get("item_id") for x in b] if isinstance(b, list) else b,
         [ids[1], ids[2], ids[0]])
    c.eq("my loans: only mine", [x.get("item_id") for x in app.req("GET", "/loans/mine", user=m1)[1]], [])
    first = later[1].get("id") if isinstance(later[1], dict) else -1
    app.req("POST", f"/loans/{first}/return", None, m2, at(hours=6))
    c.eq("a returned loan does not count", borrow(app, m2, ids[3], at(hours=7))[0], 201)


def step2(app: App, c: Check):
    m1, m2, lib = users(app, "s2u")
    a, b_, x, y = (item(app, lib, t) for t in ("A", "B", "C", "D"))
    s, b = borrow(app, m1, a, at())
    c.eq("a loan is due 14 days later", b.get("due_at") if isinstance(b, dict) else b, at(days=14))
    c.eq("my loans show the due date",
         [l.get("due_at") for l in app.req("GET", "/loans/mine", user=m1)[1]], [at(days=14)])
    c.eq("at the due instant a loan is not overdue", borrow(app, m1, b_, at(days=14))[0], 201)
    c.eq("one millisecond later it is", borrow(app, m1, x, at(days=14, milliseconds=1)), (409, err("has_overdue")))
    borrow(app, m1, x, at(days=1))  # a third loan (backdated): overdue too, by then
    c.eq("overdue counts before too many", borrow(app, m1, y, at(days=20)), (409, err("has_overdue")))
    for l in app.req("GET", "/loans/mine", user=m1)[1]:
        app.req("POST", f"/loans/{l['id']}/return", None, m1, at(days=21))
    c.eq("once returned, they borrow again", borrow(app, m1, y, at(days=21))[0], 201)
    c.eq("others are not held back", borrow(app, m2, a, at(days=30))[0], 201)


def step3(app: App, c: Check):
    m1, m2, lib = users(app, "s3u")
    a, b_ = item(app, lib, "A"), item(app, lib, "B")
    la = borrow(app, m1, a, at(hours=2))[1]
    lb = borrow(app, m2, b_, at(hours=1))[1]
    s, b = app.req("GET", "/loans", user=lib)
    c.eq("librarians see every loan, oldest first",
         [(x.get("item_id"), x.get("user")) for x in b] if isinstance(b, list) else (s, b), [(b_, m2), (a, m1)])
    c.eq("members cannot see every loan", app.req("GET", "/loans", user=m1), (403, err("forbidden")))
    c.eq("a member still cannot return another's loan",
         app.req("POST", f"/loans/{lb['id']}/return", None, m1), (403, err("forbidden")))
    c.eq("a librarian returns anyone's loan", app.req("POST", f"/loans/{la['id']}/return", None, lib, at(hours=3))[0], 200)
    c.eq("the item is available again",
         [x.get("available") for x in app.req("GET", "/items", user=m1)[1] if x.get("id") == a], [True])


def step4(app: App, c: Check):
    m1, m2, lib = users(app, "s4u")
    ids = [item(app, lib, f"T{i:02d}") for i in range(12)]
    got = [borrow(app, lib, i, at(minutes=k))[0] for k, i in enumerate(ids[:10])]
    c.eq("a librarian borrows 10", got, [201] * 10)
    c.eq("the 11th is too many", borrow(app, lib, ids[10], at(minutes=11)), (409, err("too_many_loans")))
    m_items = [item(app, lib, f"M{i}") for i in range(4)]
    got = [borrow(app, m1, i, at(minutes=k))[0] for k, i in enumerate(m_items[:3])]
    c.eq("members still borrow 3", got, [201] * 3)
    c.eq("a member's 4th is still too many", borrow(app, m1, m_items[3], at(minutes=5)), (409, err("too_many_loans")))


def step5(app: App, c: Check):
    m1, m2, lib = users(app, "s5u")
    m3 = users(app, "s5v", ("member",))[0]
    a, b_ = item(app, lib, "A"), item(app, lib, "B")
    c.eq("an available item cannot be reserved", app.req("POST", f"/items/{a}/reserve", None, m2), (409, err("item_available")))
    c.eq("a missing item cannot be reserved", app.req("POST", "/items/99999/reserve", None, m2), (404, err("not_found")))
    loan = borrow(app, m1, a, at())[1]
    c.eq("one cannot reserve one's own loan", app.req("POST", f"/items/{a}/reserve", None, m1), (409, err("own_loan")))
    s, b = app.req("POST", f"/items/{a}/reserve", None, m2, at(hours=1))
    c.eq("reserving answers 201", (s, {k: b.get(k) for k in ("item_id", "user", "reserved_at")} if isinstance(b, dict) else b),
         (201, {"item_id": a, "user": m2, "reserved_at": at(hours=1)}))
    c.eq("one reservation at a time", app.req("POST", f"/items/{a}/reserve", None, m3), (409, err("already_reserved")))
    c.eq("items show who reserved",
         [(x.get("id"), x.get("reserved_by")) for x in app.req("GET", "/items", user=m3)[1]], [(a, m2), (b_, None)])
    app.req("POST", f"/loans/{loan['id']}/return", None, m1, at(days=1))
    c.eq("at exactly 48 hours it is still reserved", borrow(app, m3, a, at(days=3)), (409, err("reserved")))
    c.eq("after 48 hours anyone borrows it", borrow(app, m3, a, at(days=3, milliseconds=1))[0], 201)
    c.eq("and the reservation is gone",
         [x.get("reserved_by") for x in app.req("GET", "/items", user=m3)[1] if x.get("id") == a], [None])
    # the reserver borrows it within the 48 hours
    loan = borrow(app, m1, b_, at(days=4))[1]
    app.req("POST", f"/items/{b_}/reserve", None, m2, at(days=4, hours=1))
    app.req("POST", f"/loans/{loan['id']}/return", None, m1, at(days=5))
    c.eq("others cannot borrow it meanwhile", borrow(app, m3, b_, at(days=5, hours=1)), (409, err("reserved")))
    c.eq("the reserver borrows it", borrow(app, m2, b_, at(days=6))[0], 201)
    c.eq("which ends the reservation",
         [x.get("reserved_by") for x in app.req("GET", "/items", user=m3)[1] if x.get("id") == b_], [None])


def step6(app: App, c: Check):
    lib = users(app, "s6u", ("librarian",))[0]
    s, _ = app.req("POST", "/users", {"email": "Marco.Rossi@office.com", "name": "Marco", "role": "member"})
    c.eq("a mixed-case email registers", s, 201)
    a, b_, x, y = (item(app, lib, t) for t in ("Drill", "Book", "Saw", "Lamp"))
    me = "marco.rossi@office.com"
    c.eq("X-User in another case is the same person", app.req("GET", "/items", user=me)[0], 200)
    c.eq("they borrow with it", borrow(app, me, a, at())[0], 201)
    borrow(app, "MARCO.ROSSI@office.com", b_, at(minutes=1))
    borrow(app, me, x, at(minutes=2))
    c.eq("my loans in any case of my email",
         len(app.req("GET", "/loans/mine", user="Marco.Rossi@OFFICE.com")[1] or []), 3)
    drill = app.req("GET", "/loans/mine", user=me)[1][0]["id"]
    c.eq("returning in another case", app.req("POST", f"/loans/{drill}/return", None, "MARCO.rossi@office.com", at(hours=1))[0], 200)
    c.eq("after a return the count goes down", borrow(app, me, y, at(hours=2))[0], 201)


STEPS = [step1, step2, step3, step4, step5, step6]


def run(workspace: Path, last: int) -> dict:
    out = {"steps": {}}
    for n, fn in enumerate(STEPS[:last], 1):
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


def main(argv: list[str]) -> int:
    workspace, last = Path(argv[1]).resolve(), int(argv[2])
    res = run(workspace, last)
    for n, s in res["steps"].items():
        print(f"step {n}: {s['passed']}/{s['total']}")
        for f in s["failing"]:
            print(f"  FAIL {f}")
    print(f"{res['passed']}/{res['total']} passed")
    if "-o" in argv:
        Path(argv[argv.index("-o") + 1]).write_text(json.dumps(res, indent=1), encoding="utf-8")
    return 0 if res["passed"] == res["total"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
