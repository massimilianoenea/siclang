"""Where this project keeps the incidents of unexpected errors: a JSON file each, in the
folder INCIDENTS_DIR names (none: no incident is kept). sic fix reads them. Another
project could send them to an object store, a table or its error tracker; they hold
the users' data, so they go where that data may go. Under sic's gates (SIC_DRIVER set)
the requests are sic's own: nothing is kept."""
from __future__ import annotations

import itertools
import json
import os
import sys
import time

_N = itertools.count()


def report(incident: dict) -> None:
    if os.environ.get("SIC_DRIVER"):
        return
    folder = os.environ.get("INCIDENTS_DIR")
    if not folder:
        return
    path = os.path.join(folder, f"{int(time.time() * 1000)}-{next(_N)}.json")
    try:
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(incident, f, indent=1, ensure_ascii=False)
            f.write("\n")
        print(f"incident written: {path}", file=sys.stderr)
    except OSError as e:
        print(f"the incident could not be written: {e}", file=sys.stderr)
