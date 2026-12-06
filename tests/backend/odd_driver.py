"""The reference driver with another way of running calls `together`, for
tests/check_backend.py:

  reverse      the last call first: a serial order other than the requests', which the
               contract allows (sic verify must pass);
  retry        the last call given up (retry, nothing written), the others in order
               (sic verify must pass);
  own-ids      calls together in order, and each entity numbered on its own (103, 203,
               ...), so an id the interpreter reads, written 1.0, must be paired too
               (sic verify must pass);
  lost-update  every call on the data as it was before the batch, and only the last
               one's writes kept: answers no serial order gives (sic verify must fail).

Usage: python odd_driver.py TOOLS MODE   (the IR from $SIC_IR)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

tools, mode = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, str(tools))
import sic_reference as R  # noqa: E402


class OwnIds(R.run.Store):
    """Each entity numbered on its own, 103, 203, 303...: ids the contract allows."""

    def __init__(self):
        super().__init__()
        self.counters: dict[str, int] = {}

    def insert(self, entity, values):
        n = self.counters[entity] = self.counters.get(entity, 0) + 1
        ref = R.run.Ref(entity, 100 * n + 3)
        self.rows.setdefault(entity, {})[ref.id] = dict(values)
        return ref

    def snapshot(self):
        return (*super().snapshot(), dict(self.counters))

    def restore(self, snap):
        super().restore(snap[:2])
        self.counters = dict(snap[2])


class Odd(R.Driver):
    def __init__(self, ir):
        super().__init__(ir)
        if mode == "own-ids":
            self.it.store = OwnIds()

    def together(self, calls) -> list:
        if not isinstance(calls, list) or not all(isinstance(c, dict) and isinstance(c.get("call"), str)
                                                  for c in calls):
            raise R.bad("together", "a list of call requests")
        if mode == "reverse":
            return [self.handle(c) for c in reversed(calls)][::-1]
        if mode == "own-ids":
            return [self.handle(c) for c in calls]
        if mode == "retry":
            return [self.handle(c) for c in calls[:-1]] + [
                {"error": "retry", "detail": "given up for another call", "at": None}] * bool(calls)
        store = self.it.store
        before = store.snapshot()
        answers = []
        for c in calls:
            store.restore(before)
            answers.append(self.handle(c))
        return answers


driver = Odd(json.loads(Path(os.environ["SIC_IR"]).read_text(encoding="utf-8")))
fd = os.environ.get("SIC_DRIVER_OUT")
out = os.fdopen(int(fd), "w", encoding="utf-8", buffering=1) if fd else sys.stdout
out.write(json.dumps({"ready": "sic-driver@0.1", "target": f"reference, together: {mode}"}) + "\n")
out.flush()
for line in sys.stdin:
    if line.strip():
        out.write(json.dumps(driver.line(line), ensure_ascii=False) + "\n")
        out.flush()
