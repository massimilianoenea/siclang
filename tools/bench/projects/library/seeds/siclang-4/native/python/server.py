import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import EMAIL_RE, PERSON_NAME, ROLE, App, Err, Store, clock, constrain, json_loads, parse_ts, shape

STATUS = {"invalid_input": 400, "unauthenticated": 401, "forbidden": 403, "not_found": 404}
app = App(Store(os.environ.get("DATA_FILE")))
if app.s.path and not os.path.exists(app.s.path):
    app.s.save()


def status_of(code):
    return STATUS.get(code, 409)  # every other declared error is a conflict with the state


def loan_view(l, returned=False):
    out = {"id": l["id"], "item_id": l["item"], "borrowed_at": l["borrowed_at"]}
    if not returned:
        out["due_at"] = l["due_at"]
    if returned:
        out["returned_at"] = l["returned_at"]
    return out


def register(body):
    if not isinstance(body, dict):
        raise Err("invalid_input")
    email = body.get("email")
    if not isinstance(email, str) or not EMAIL_RE.fullmatch(email):
        raise Err("invalid_input")
    name = constrain(PERSON_NAME, shape(PERSON_NAME, body.get("name")), None)
    role = shape(ROLE, body.get("role"))
    if app.s.user_by_email(email):
        raise Err("email_taken")
    snap = app.s.snapshot()
    try:
        u = app.s.insert("User", {"email": email})
        p = app.call("Register", {"name": name, "role": role}, u["id"], clock())
    except BaseException:
        app.s.restore(snap)
        raise
    app.s.save()
    return 201, {"id": u["id"], "email": email, "name": p["name"], "role": p["role"]}


def route(method, path, headers, body_fn):
    now = headers.get("X-Now")
    if now is None:
        now = clock()
    else:
        now = parse_ts(now)
        if now is None:
            raise Err("invalid_input")
    parts = [p for p in path.split("?")[0].split("/") if p]
    if parts == ["users"] and method == "POST":
        return register(body_fn())
    email = headers.get("X-User")
    user = app.s.user_by_email(email) if email else None
    if user is None:
        raise Err("unauthenticated")
    uid = user["id"]

    def call(name, inp=None):
        return app.call(name, inp, uid, now)

    if parts == ["items"] and method == "POST":
        b = body_fn()
        if not isinstance(b, dict):
            raise Err("invalid_input")
        return 201, call("AddItem", {"title": b.get("title")})
    if parts == ["items"] and method == "GET":
        return 200, [{"id": i["id"], "title": i["title"], "available": i["available"]}
                     for i in call("ListItems")]
    if parts == ["loans"] and method == "POST":
        b = body_fn()
        if not isinstance(b, dict):
            raise Err("invalid_input")
        return 201, loan_view(call("Borrow", {"item": b.get("item_id")}))
    if parts == ["loans", "mine"] and method == "GET":
        return 200, [loan_view(l) for l in call("MyLoans")]
    if parts == ["loans"] and method == "GET":
        out = []
        for l in call("AllLoans"):
            v = loan_view(l)
            v["user"] = app.s.get("User", l["borrower"])["email"]
            out.append(v)
        return 200, out
    if len(parts) == 3 and parts[0] == "loans" and parts[2] == "return" and method == "POST":
        if not parts[1].isascii() or not parts[1].isdigit():
            raise Err("not_found")
        return 200, loan_view(call("Return", {"loan": int(parts[1])}), True)
    if parts and parts[0] in ("users", "items", "loans"):
        return 405, {"error": "method_not_allowed"}
    raise Err("not_found")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def handle_any(self, method):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""

        def body():
            try:
                return json_loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise Err("invalid_input")

        try:
            code, payload = route(method, self.path, self.headers, body)
        except Err as e:
            code, payload = status_of(e.code), {"error": e.code}
        except Exception:
            code, payload = 500, {"error": "internal"}
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")

    def do_PUT(self):
        self.handle_any("PUT")

    def do_DELETE(self):
        self.handle_any("DELETE")


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", int(os.environ.get("PORT", "8000"))), Handler).serve_forever()
