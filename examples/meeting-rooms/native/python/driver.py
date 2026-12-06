"""python3 native/python/driver.py --store memory|sqlite: the sic-driver@0.1 of this
project (docs/driver.md), on a new store: in memory, or in a SQLite file of its own,
deleted at the end. The integrations are not wired (the spec has none). It also answers
`serve` (the project's transport, serve.py, on the same service) and `session` (what the
browser needs to be a user for the project's login, session.py), for the screens' gate."""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import siclang_rt as rt  # noqa: E402
from app import app  # noqa: E402
from incidents import report  # noqa: E402
from serve import serve  # noqa: E402
from session import session  # noqa: E402
from stores import MemoryStore, SqliteStore  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--store", choices=["memory", "sqlite"], default="memory")
    store_name = p.parse_args().store
    missing = app.missing()
    if missing:
        sys.exit(f"driver: not written: {', '.join(missing)}")
    folder = None
    if store_name == "sqlite":
        folder = tempfile.mkdtemp(prefix="meeting-rooms-")
        store = SqliteStore(app.spec, os.path.join(folder, "data.sqlite"))
    else:
        store = MemoryStore(app.spec)
    try:
        service = rt.Service(app, store, target=f"python/{store_name}", report=report)
        rt.Driver(service, f"python/{store_name}", {"serve": serve, "session": session}).run()
    finally:
        store.close()
        if folder:
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
