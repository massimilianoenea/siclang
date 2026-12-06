"""The reference driver numbering its records another way, for tests/check_ids.py:

  per-entity  each entity numbered on its own, 103, 203, 303... (a User and an Item may
              both be 103), and an unlinkable entity's records at random (D40): ids the
              contract allows (sic verify must pass);
  wrong       the same, and an Item created with a list after the first written with
              the list before it: a real difference (sic verify must fail).

Usage: python ids_driver.py TOOLS MODE   (the IR from $SIC_IR)
"""
from __future__ import annotations

import json
import os
import random
import sys
from pathlib import Path

tools, mode = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, str(tools))
import sic_reference as R  # noqa: E402

Ref = R.run.Ref


class Store(R.run.Store):
    def __init__(self, unlinkable: set[str]):
        super().__init__()
        self.counters: dict[str, int] = {}
        self.unlinkable = unlinkable
        self.rnd = random.Random()

    def insert(self, entity, values):
        values = dict(values)
        rows = self.rows.setdefault(entity, {})
        if entity in self.unlinkable:
            i = self.rnd.randrange(1, 2**53)
            while i in rows:
                i = self.rnd.randrange(1, 2**53)
        else:
            n = self.counters[entity] = self.counters.get(entity, 0) + 1
            i = 100 * n + 3
        list_ = values.get("list")
        if mode == "wrong" and entity == "Item" and isinstance(list_, Ref) and list_.id > 103:
            values["list"] = Ref(list_.entity, list_.id - 100)
        rows[i] = values
        return Ref(entity, i)

    def snapshot(self):
        return (*super().snapshot(), dict(self.counters))

    def restore(self, snap):
        super().restore(snap[:2])
        self.counters = dict(snap[2])


ir = json.loads(Path(os.environ["SIC_IR"]).read_text(encoding="utf-8"))
driver = R.Driver(ir)
driver.it.store = Store({n for n, e in ir["entities"].items() if e.get("unlinkable")})
fd = os.environ.get("SIC_DRIVER_OUT")
out = os.fdopen(int(fd), "w", encoding="utf-8", buffering=1) if fd else sys.stdout
out.write(json.dumps({"ready": "sic-driver@0.1", "target": f"reference, ids: {mode}"}) + "\n")
out.flush()
for line in sys.stdin:
    if line.strip():
        out.write(json.dumps(driver.line(line), ensure_ascii=False) + "\n")
        out.flush()
