"""A reference implementation of the workshop after all six steps, to check the acceptance
tests themselves (tools/bench/projects/workshop/accept.py). Not shown to the agents. Keeps its
data in memory: the tests start each group on a fresh application."""

import json
import math
import os
import re
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

users, machines, bookings, maintenances, trainings = {}, {}, {}, [], {}
seq = {"user": 0, "machine": 0, "booking": 0}
INSTANT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z")


def show(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def parse(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


class Fail(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


def field(body, key):
    if not isinstance(body, dict) or key not in body:
        raise Fail(400, "invalid_input")
    return body[key]


def text(body, key, n):
    v = field(body, key)
    if not isinstance(v, str) or not 1 <= len(v.strip()) <= n:
        raise Fail(400, "invalid_input")
    return v.strip()


def integer(body, key, lo, hi):
    v = field(body, key)
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise Fail(400, "invalid_input")
    return v


def instant(body, key):
    v = field(body, key)
    if not isinstance(v, str) or not INSTANT.fullmatch(v):
        raise Fail(400, "invalid_input")
    try:
        return parse(v)
    except ValueError:
        raise Fail(400, "invalid_input") from None


def slot(body):
    s, e = instant(body, "starts_at"), instant(body, "ends_at")
    if any(t.minute % 15 or t.second or t.microsecond for t in (s, e)) or e <= s:
        raise Fail(409, "bad_slot")
    return s, e


def user_view(u):
    return {k: u[k] for k in ("id", "email", "name", "role", "credits")}


def machine_view(m):
    return {k: m[k] for k in ("id", "name", "rate", "max_hours", "training")}


def booking_view(b):
    v = {"id": b["id"], "machine_id": b["machine"], "user": users[b["user"]]["email"], "starts_at": show(b["start"]),
         "ends_at": show(b["end"]), "cost": b["cost"]}
    if b.get("cancelled"):
        v["cancelled_at"], v["refund"] = show(b["cancelled"]), b["refund"]
    return v


def overlaps(a0, a1, b0, b1):
    return a0 < b1 and b0 < a1


def cost(rate, s, e):
    quarters = 0
    t = s
    while t < e:
        quarters += 2 if t.weekday() < 5 and 17 <= t.hour < 21 else 1
        t += timedelta(minutes=15)
    return math.ceil(rate * quarters / 4)


def live():
    return [b for b in bookings.values() if not b.get("cancelled")]


def week(t):
    d = t.replace(hour=0, minute=0, second=0, microsecond=0)
    return d - timedelta(days=d.weekday())


def cancel(b, now, refund):
    b["cancelled"], b["refund"] = now, refund
    users[b["user"]]["credits"] += refund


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
            email, name, role = text(body, "email", 200), text(body, "name", 60), field(body, "role")
            if role not in ("member", "staff") or "@" not in email:
                raise Fail(400, "invalid_input")
            if any(u["email"].lower() == email.lower() for u in users.values()):
                raise Fail(409, "email_taken")
            seq["user"] += 1
            users[seq["user"]] = u = {"id": seq["user"], "email": email, "name": name, "role": role, "credits": 0}
            return 201, user_view(u)
        me = self.me()
        staff = me["role"] == "staff"
        if method == "GET" and path == "/me":
            return 200, user_view(me)
        m = re.fullmatch(r"/users/(\d+)/(credits|training)", path)
        if method == "POST" and m:
            if not staff:
                raise Fail(403, "forbidden")
            u = users.get(int(m.group(1)))
            if m.group(2) == "credits":
                amount = integer(body, "amount", 1, 10000)
                if not u:
                    raise Fail(404, "not_found")
                u["credits"] += amount
                return 200, user_view(u)
            mid = integer(body, "machine_id", -2**63, 2**63)
            if not u or mid not in machines:
                raise Fail(404, "not_found")
            trainings[(u["id"], mid)] = until = now + timedelta(days=365)
            return 201, {"user_id": u["id"], "machine_id": mid, "valid_until": show(until)}
        if method == "POST" and path == "/machines":
            name, rate, hours = text(body, "name", 60), integer(body, "rate", 1, 1000), integer(body, "max_hours", 1, 8)
            training = body.get("training", False)
            if not isinstance(training, bool):
                raise Fail(400, "invalid_input")
            if not staff:
                raise Fail(403, "forbidden")
            seq["machine"] += 1
            machines[seq["machine"]] = mm = {"id": seq["machine"], "name": name, "rate": rate, "max_hours": hours,
                                              "training": training}
            return 201, machine_view(mm)
        if method == "GET" and path == "/machines":
            return 200, [machine_view(x) for x in sorted(machines.values(), key=lambda x: (x["name"].lower(), x["id"]))]
        m = re.fullmatch(r"/machines/(\d+)/maintenance", path)
        if method == "POST" and m:
            if not staff:
                raise Fail(403, "forbidden")
            mid = int(m.group(1))
            if mid not in machines:
                raise Fail(404, "not_found")
            s, e = slot(body)
            hit = sorted((b for b in live() if b["machine"] == mid and overlaps(s, e, b["start"], b["end"])),
                         key=lambda b: b["id"])
            for b in hit:
                cancel(b, now, b["cost"])
            maintenances.append((mid, s, e))
            return 201, {"machine_id": mid, "starts_at": show(s), "ends_at": show(e), "cancelled": [b["id"] for b in hit]}
        if method == "POST" and path == "/bookings":
            mid = integer(body, "machine_id", -2**63, 2**63)
            s, e = instant(body, "starts_at"), instant(body, "ends_at")
            mm = machines.get(mid)
            if not mm:
                raise Fail(404, "not_found")
            s, e = slot(body)
            if e - s > timedelta(hours=mm["max_hours"]):
                raise Fail(409, "too_long")
            if s <= now:
                raise Fail(409, "in_the_past")
            if mm["training"] and not staff:
                until = trainings.get((me["id"], mid))
                if not until or e > until:
                    raise Fail(409, "not_trained")
            if any(x == mid and overlaps(s, e, a, b) for x, a, b in maintenances):
                raise Fail(409, "maintenance")
            if any(b["machine"] == mid and overlaps(s, e, b["start"], b["end"]) for b in live()):
                raise Fail(409, "machine_busy")
            if any(b["user"] == me["id"] and overlaps(s, e, b["start"], b["end"]) for b in live()):
                raise Fail(409, "you_are_busy")
            if not staff:
                held = sum((b["end"] - b["start"] for b in live() if b["user"] == me["id"] and week(b["start"]) == week(s)),
                           timedelta())
                if held + (e - s) > timedelta(hours=10):
                    raise Fail(409, "weekly_limit")
            c = cost(mm["rate"], s, e)
            if me["credits"] < c:
                raise Fail(409, "insufficient_credits")
            me["credits"] -= c
            seq["booking"] += 1
            bookings[seq["booking"]] = b = {"id": seq["booking"], "machine": mid, "user": me["id"], "start": s, "end": e,
                                            "cost": c}
            return 201, booking_view(b)
        if method == "GET" and path == "/bookings/mine":
            mine = [b for b in live() if b["user"] == me["id"] and b["end"] > now]
            return 200, [booking_view(b) for b in sorted(mine, key=lambda b: (b["start"], b["id"]))]
        m = re.fullmatch(r"/bookings/(\d+)/cancel", path)
        if method == "POST" and m:
            b = bookings.get(int(m.group(1)))
            if not b:
                raise Fail(404, "not_found")
            if b["user"] != me["id"] and not staff:
                raise Fail(403, "forbidden")
            if b.get("cancelled"):
                raise Fail(409, "already_cancelled")
            if staff:
                if b["end"] <= now:
                    raise Fail(409, "already_ended")
                cancel(b, now, b["cost"])
                return 200, booking_view(b)
            if b["start"] <= now:
                raise Fail(409, "already_started")
            notice = b["start"] - now
            refund = b["cost"] if notice >= timedelta(hours=24) else b["cost"] // 2 if notice >= timedelta(hours=2) else 0
            cancel(b, now, refund)
            return 200, booking_view(b)
        raise Fail(404, "not_found")


ThreadingHTTPServer(("127.0.0.1", int(os.environ["PORT"])), H).serve_forever()
