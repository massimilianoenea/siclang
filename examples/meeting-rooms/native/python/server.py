"""python3 native/python/server.py: this project's server. The spec's calls (app.py on
siclang_rt.py) behind this project's transport (serve.py) and login (authenticate.py),
with its scheduler (schedules.py) and its incidents (incidents.py).

DATABASE_PATH: the SQLite file of the data (created if missing); without it, the data
is in memory and ends with the process. PORT (8080) and HOST (127.0.0.1): where it
listens. SIC_IR: the IR (without it, the project's .sic/ir.json, which `sic ir` writes)."""
from __future__ import annotations

import os
import signal
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import siclang_rt as rt  # noqa: E402
from app import app  # noqa: E402
from incidents import report  # noqa: E402
from schedules import start_schedules  # noqa: E402
from serve import serve  # noqa: E402
from stores import MemoryStore, SqliteStore  # noqa: E402


def main() -> None:
    missing = app.missing()
    if missing:
        sys.exit(f"server: not written: {', '.join(missing)}")
    path = os.environ.get("DATABASE_PATH")
    store = SqliteStore(app.spec, path) if path else MemoryStore(app.spec)
    service = rt.Service(app, store, target="python", report=report)
    address = serve(service, int(os.environ.get("PORT", "8080")))
    print(f"listening on {address}", flush=True)
    start_schedules(service)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    stop.wait()
    with service.lock:  # the call running ends first
        store.close()


if __name__ == "__main__":
    main()
