"""The reference driver with one mistake a runtime written by hand easily makes, for
tests/check_edges.py: `sic verify` must catch each with its default options.

  overflow      an Integer that `+` or `-` computes is written without the check of its
                range: 2^53 and beyond end up in the data;
  case-merge    == on case-insensitive texts tells upper and lower case apart (AddItem's
                "same item" is no longer found);
  case-unique   a unique key with a case-insensitive text tells case apart;
  case-order    order_by on a case-insensitive text tells case apart;
  js-text       text as JavaScript's own functions see it: trim is String.prototype.trim
                (U+FEFF out, U+001C-U+001F and U+0085 kept), length counts UTF-16
                units, texts compare by UTF-16 units;
  loose-time    timestamps as JavaScript's Date.parse takes them: an offset
                (+01:00), more fraction digits, no seconds; days that do not exist are
                refused;
  late-shape    the input checked one field at a time, shape and constraints together
                (an earlier field's constraint wins over a later field's shape);
  allow-first   the permission checked before the input's records and constraints.

Usage: python mutant_driver.py TOOLS MODE   (the IR from $SIC_IR)
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

tools, mode = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, str(tools))
import sic_reference as R  # noqa: E402

run = R.run
EQUAL = run.equal


def sensitive(a, b) -> bool:
    """equal, with case-insensitive texts compared as written."""
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(sensitive(x, y) for x, y in zip(a, b))
    if isinstance(a, str) and isinstance(b, str):
        return str(a) == str(b)
    return EQUAL(a, b)


if mode == "overflow":
    run.MAX_INT = 2 ** 80  # the interpreter's check of what it writes; the wire keeps its own

elif mode == "case-merge":
    binary = run.Interpreter.binary

    def merge_binary(self, n, env):
        if n["op"] in ("==", "!="):
            a, b = self.ev(n["left"], env), self.ev(n["right"], env)
            return sensitive(a, b) == (n["op"] == "==")
        return binary(self, n, env)

    run.Interpreter.binary = merge_binary

elif mode == "case-unique":
    check = run.Interpreter.check_constraints

    def unique_check(self, written=None):
        run.equal = sensitive
        try:
            return check(self, written)
        finally:
            run.equal = EQUAL

    run.Interpreter.check_constraints = unique_check

elif mode == "case-order":
    def order_compare(a, b):
        if a is None or b is None:
            return (a is None) - (b is None)
        a, b = (str(a), str(b)) if isinstance(a, str) and isinstance(b, str) else (a, b)
        return (a > b) - (a < b)

    run.compare = order_compare

elif mode == "js-text":
    JS_SPACE = "\t\n\v\f\r    -     　﻿"
    constrain = run.Interpreter.constrain

    def units(s: str) -> str:
        return s.encode("utf-16-be").decode("latin-1")  # two characters per UTF-16 unit, in their order

    def js_constrain(self, value, c, where):
        if isinstance(value, str) and c:
            if c.get("trim"):
                value = re.sub(f"^[{JS_SPACE}]+|[{JS_SPACE}]+$", "", value)
                c = {k: v for k, v in c.items() if k != "trim"}
            if c.get("length"):
                n = len(units(value)) // 2
                length = c["length"]
                if ("min" in length and n < length["min"]) or ("max" in length and n > length["max"]):
                    raise run.SpecError("invalid_input", f"{where}: length")
                c = {k: v for k, v in c.items() if k != "length"}
        return constrain(self, value, c, where)

    def js_compare(a, b):
        if a is None or b is None:
            return (a is None) - (b is None)
        if isinstance(a, str) and isinstance(b, str):
            if isinstance(a, run.CIText) or isinstance(b, run.CIText):
                a, b = a.lower(), b.lower()
            a, b = units(a), units(b)
        return (a > b) - (a < b)

    run.Interpreter.constrain = js_constrain
    run.compare = js_compare

elif mode == "loose-time":
    LOOSE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$", re.ASCII)

    def loose_time(v, where):
        m = LOOSE.match(v) if isinstance(v, str) else None
        if not m:
            raise R.bad(where, "a timestamp")
        try:
            t = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            raise R.bad(where, "a timestamp")
        return t.astimezone(timezone.utc).replace(microsecond=t.microsecond // 1000 * 1000)

    R.parse_time = loose_time

elif mode == "late-shape":
    call = R.Driver.call

    def late_call(self, name, raw, user, now):
        c = self.calls.get(name)
        if c is not None and isinstance(raw, dict):
            self.who(user, now)
            op = self.ir["operations"][name]
            for p, spec in op["input"].items():  # each field whole, in order: its shape, then its constraints
                if p in raw:
                    one = R.decode_object({p: c["input"][p]}, {p: raw[p]}, "input")
                    if p in one:
                        coerce = self.it.coerce
                        run.located(spec.get("at"),
                                    lambda: coerce(spec["type"], one[p], spec.get("constraints"), f"input.{p}"))
        return call(self, name, raw, user, now)

    R.Driver.call = late_call

elif mode == "allow-first":
    call = run.Interpreter.call

    def allow_first(self, name, raw_inputs, me, now, view=None):
        op = self.ir["operations"][name]
        allow = op["allow"]
        if allow["kind"] in ("authenticated", "expr") and me is None:
            raise run.SpecError("forbidden", "no user", allow.get("at"))
        return call(self, name, raw_inputs, me, now, view)

    run.Interpreter.call = allow_first

else:
    raise SystemExit(f"no mode {mode}")

driver = R.Driver(json.loads(Path(os.environ["SIC_IR"]).read_text(encoding="utf-8")))
fd = os.environ.get("SIC_DRIVER_OUT")
out = os.fdopen(int(fd), "w", encoding="utf-8", buffering=1) if fd else sys.stdout
out.write(json.dumps({"ready": "sic-driver@0.1", "target": f"reference, mutant: {mode}"}) + "\n")
out.flush()
for line in sys.stdin:
    if line.strip():
        out.write(json.dumps(driver.line(line), ensure_ascii=False) + "\n")
        out.flush()
