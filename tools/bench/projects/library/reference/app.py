"""A reference implementation of the benchmark's application after all six steps, to check
the acceptance tests themselves (tools/bench/projects/library/accept.py). Not shown to the agents. Keeps
its data in memory: the tests start each group on a fresh application."""

import json
import os
import re
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LIMIT = {"member": 3, "librarian": 10}
users, items, loans, reservations = {}, {}, {}, {}
seq = {"user": 0, "item": 0, "loan": 0}


def show(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def parse(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


class Fail(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


def text(body, key, n):
    v = body.get(key) if isinstance(body, dict) else None
    if not isinstance(v, str) or not 1 <= len(v.strip()) <= n:
        raise Fail(400, "invalid_input")
    return v.strip()


def loan_view(l, who=False):
    v = {"id": l["id"], "item_id": l["item"], "borrowed_at": show(l["at"]), "due_at": show(l["at"] + timedelta(days=14))}
    if l.get("returned"):
        v["returned_at"] = show(l["returned"])
    if who:
        v["user"] = users[l["user"]]["email"]
    return v


def active(item_id):
    return next((l for l in loans.values() if l["item"] == item_id and not l.get("returned")), None)


def reservation(item_id, now):
    r = reservations.get(item_id)
    if r and r.get("freed") and now > r["freed"] + timedelta(hours=48):
        del reservations[item_id]
        return None
    return r


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def handle_any(self, method):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n)) if n else None
        except ValueError:
            return self.send(400, {"error": "invalid_input"})
        now = parse(self.headers["X-Now"]) if self.headers.get("X-Now") else datetime.now(timezone.utc)
        try:
            self.send(*self.route(method, self.path, body, now))
        except Fail as f:
            self.send(f.status, {"error": f.code})

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")

    def me(self):
        email = (self.headers.get("X-User") or "").lower()
        u = next((u for u in users.values() if u["email"].lower() == email), None)
        if not u:
            raise Fail(401, "unauthenticated")
        return u

    def route(self, method, path, body, now):
        if method == "POST" and path == "/users":
            email = text(body, "email", 200)
            name = text(body, "name", 60)
            role = body.get("role")
            if role not in LIMIT or "@" not in email:
                raise Fail(400, "invalid_input")
            if any(u["email"].lower() == email.lower() for u in users.values()):
                raise Fail(409, "email_taken")
            seq["user"] += 1
            users[seq["user"]] = u = {"id": seq["user"], "email": email, "name": name, "role": role}
            return 201, u
        me = self.me()
        if method == "POST" and path == "/items":
            title = text(body, "title", 100)
            if me["role"] != "librarian":
                raise Fail(403, "forbidden")
            seq["item"] += 1
            items[seq["item"]] = {"id": seq["item"], "title": title}
            return 201, {"id": seq["item"], "title": title, "available": True}
        if method == "GET" and path == "/items":
            out = []
            for i in sorted(items.values(), key=lambda i: (i["title"].lower(), i["id"])):
                r = reservation(i["id"], now)
                out.append({"id": i["id"], "title": i["title"], "available": active(i["id"]) is None,
                            "reserved_by": users[r["user"]]["email"] if r else None})
            return 200, out
        if method == "POST" and path == "/loans":
            iid = body.get("item_id") if isinstance(body, dict) else None
            if not isinstance(iid, int) or isinstance(iid, bool):
                raise Fail(400, "invalid_input")
            if iid not in items:
                raise Fail(404, "not_found")
            if active(iid):
                raise Fail(409, "item_on_loan")
            mine = [l for l in loans.values() if l["user"] == me["id"] and not l.get("returned")]
            if any(now > l["at"] + timedelta(days=14) for l in mine):
                raise Fail(409, "has_overdue")
            if len(mine) >= LIMIT[me["role"]]:
                raise Fail(409, "too_many_loans")
            r = reservation(iid, now)
            if r and r["user"] != me["id"]:
                raise Fail(409, "reserved")
            if r:
                del reservations[iid]
            seq["loan"] += 1
            loans[seq["loan"]] = l = {"id": seq["loan"], "item": iid, "user": me["id"], "at": now}
            return 201, loan_view(l)
        m = re.fullmatch(r"/loans/(\d+)/return", path)
        if method == "POST" and m:
            l = loans.get(int(m.group(1)))
            if not l:
                raise Fail(404, "not_found")
            if l["user"] != me["id"] and me["role"] != "librarian":
                raise Fail(403, "forbidden")
            if l.get("returned"):
                raise Fail(409, "already_returned")
            l["returned"] = now
            r = reservations.get(l["item"])
            if r:
                r["freed"] = now
            return 200, loan_view(l)
        if method == "GET" and path == "/loans/mine":
            mine = [l for l in loans.values() if l["user"] == me["id"] and not l.get("returned")]
            return 200, [loan_view(l) for l in sorted(mine, key=lambda l: (l["at"], l["id"]))]
        if method == "GET" and path == "/loans":
            if me["role"] != "librarian":
                raise Fail(403, "forbidden")
            act = [l for l in loans.values() if not l.get("returned")]
            return 200, [loan_view(l, True) for l in sorted(act, key=lambda l: (l["at"], l["id"]))]
        m = re.fullmatch(r"/items/(\d+)/reserve", path)
        if method == "POST" and m:
            iid = int(m.group(1))
            if iid not in items:
                raise Fail(404, "not_found")
            l = active(iid)
            if not l:
                raise Fail(409, "item_available")
            if l["user"] == me["id"]:
                raise Fail(409, "own_loan")
            if reservation(iid, now):
                raise Fail(409, "already_reserved")
            reservations[iid] = {"user": me["id"], "at": now}
            return 201, {"item_id": iid, "user": me["email"], "reserved_at": show(now)}
        raise Fail(404, "not_found")


ThreadingHTTPServer(("127.0.0.1", int(os.environ["PORT"])), H).serve_forever()
