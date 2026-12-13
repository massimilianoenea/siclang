import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import App, Err, Store, clock, json_loads, parse_ts


def main():
    out = os.fdopen(int(os.environ["SIC_DRIVER_OUT"]), "w", encoding="utf-8") if os.environ.get("SIC_DRIVER_OUT") else sys.stdout
    app = App(Store())

    def send(o):
        out.write(json.dumps(o, ensure_ascii=False) + "\n")
        out.flush()

    send({"ready": "sic-driver@0.1", "target": "python"})
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", "surrogatepass").rstrip("\n")
        try:
            send({"ok": handle(app, line)})
        except Err as e:
            send({"error": e.code, "detail": e.detail, "at": e.at})
        except Exception as e:  # unexpected
            send({"error": "internal", "detail": repr(e), "at": None})


KEYS = {"call", "allowed", "seed", "dump", "schedule", "logic", "together", "pin", "serve", "session"}


def when(req):
    if req.get("now") is None:
        return clock()
    n = parse_ts(req["now"])
    if n is None:
        raise Err("invalid_input")
    return n


def handle(app, line):
    try:
        req = json_loads(line)
    except ValueError:
        raise Err("invalid_input")
    if not isinstance(req, dict):
        raise Err("invalid_input")
    return dispatch(app, req)


def dispatch(app, req):
    keys = [k for k in req if k in KEYS]
    if len(keys) != 1 or any(k not in KEYS | {"input", "user", "now", "values", "state"} for k in req):
        raise Err("no_such_call")
    k = keys[0]
    if k in ("call", "allowed"):
        if not isinstance(req[k], str):
            raise Err("no_such_call")
        now = when(req)
        if k == "call":
            return app.call(req[k], req.get("input"), req.get("user"), now)
        return app.allowed(req[k], req.get("input"), req.get("user"), now)
    if k == "seed":
        if not isinstance(req[k], str):
            raise Err("no_such_call")
        return app.seed(req[k], req.get("values"), req.get("state"), when(req))
    if k == "dump":
        return app.dump()
    if k == "together":
        if not isinstance(req[k], list):
            raise Err("invalid_input")
        res = []
        for c in req[k]:
            try:
                res.append({"ok": dispatch(app, c) if isinstance(c, dict) else (_ for _ in ()).throw(Err("invalid_input"))})
            except Err as e:
                res.append({"error": e.code, "detail": e.detail, "at": e.at})
        return res
    raise Err("no_such_call")


main()
