"""The transport of this project: HTTP with the standard library's http.server, a thread
per request, on the service. The spec says what each call does; how the screens reach it
is this project's choice (another project could speak WebSocket, gRPC or a queue). The
UI is typed from ui/openapi.json, which describes these routes.

  POST /operations/<Name>, POST /queries/<Name>   the input as the JSON body: 200 with
                                                  the output, 204 when there is none
  POST /allowed/<Name>                            the permission alone:
                                                  {"allowed": true|false}

An error is {"error": code, "detail": text}, with a status by its code. Who makes a
request: authenticate.py. The driver calls serve() for the screens' gate, which pins
the example's actor and time on the service (docs/driver.md)."""
from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from authenticate import LoginNotConfigured, authenticate
from siclang_rt import SpecError


def status(code: str, someone: bool) -> int:
    """The status of an error: those the spec declares are 422; forbidden with nobody, 401."""
    if code == "forbidden" and not someone:
        return 401
    return {"invalid_input": 400, "unauthenticated": 401, "forbidden": 403, "not_found": 404,
            "no_such_call": 404, "conflict": 409, "invalid_transition": 409, "restricted": 409,
            "internal": 500, "invalid_output": 500,
            # given up for a call that ran at the same time: nothing written, the client may retry
            "retry": 503}.get(code, 422)


def _not_json(c):
    raise ValueError(f"{c} is not JSON")


class Handler(BaseHTTPRequestHandler):
    service = None  # set by serve()
    protocol_version = "HTTP/1.1"

    def _send(self, code: int, body=None):
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(code)
        if body is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _error(self, code: str, detail: str, someone: bool):
        self._send(status(code, someone), {"error": code, "detail": "see the server's log" if code == "internal" else detail})

    def do_GET(self):  # noqa: N802
        self._error("no_such_call", f"no route GET {self.path}", False)

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        parts = self.path.split("?")[0].strip("/").split("/")
        service = self.service
        ops = service.spec.ops
        if len(parts) != 2 or parts[1] not in ops or not (
                parts[0] == "allowed" or (parts[0], ops[parts[1]]["kind"]) in (("operations", "operation"), ("queries", "query"))):
            return self._error("no_such_call", f"no route POST {self.path}", False)
        prefix, name = parts
        try:
            user = authenticate(self.headers)
        except LoginNotConfigured as e:
            print(f"authenticate: {e}", file=sys.stderr)
            return self._error("internal", "", False)
        someone = user is not None
        try:
            text = body.decode("utf-8")
            data = json.loads(text, parse_constant=_not_json) if text.strip() else {}
        except ValueError:
            return self._error("invalid_input", "the body is not JSON", someone)
        try:
            if prefix == "allowed":
                return self._send(200, {"allowed": service.allowed(name, data, user)})
            out = service.call(name, data, user)
        except SpecError as e:
            return self._error(e.code, e.detail, someone)
        except Exception as e:  # noqa: BLE001
            print(f"serve: {name}: {e!r}", file=sys.stderr)
            return self._error("internal", "", someone)
        self._send(204) if out is None else self._send(200, out)

    def log_message(self, format, *args):  # noqa: A002 - the project's log: stderr
        print(f"{self.address_string()} {format % args}", file=sys.stderr)


def serve(service, port: int) -> str:
    """Listens on port (0: any free one), on threads of its own; the address."""
    host = os.environ.get("HOST", "127.0.0.1")
    handler = type("ServiceHandler", (Handler,), {"service": service})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://{host}:{server.server_address[1]}"
