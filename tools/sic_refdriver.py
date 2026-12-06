"""The reference interpreter as a process that speaks sic-driver@0.1, for sic's own tests.

    python tools/sic_refdriver.py [IR.json]      (default: the file $SIC_IR names)

It answers every request of the contract (targets/driver/contract.py), `logic` and
`together` included, as tools/sic_reference.py does inside sic. tests/check_backend.py
declares it as a project's backend to test `sic verify` itself: on the project's IR it
must pass, and on an IR changed on purpose (a rule removed, a guarantee broken, a wrong
line) it must fail with the right message.

It is not a backend: it is the oracle sic compares backends with, and a project that
declared it would verify nothing. A project's backend is its own code (docs/native.md).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sic_reference as R  # noqa: E402

READY = {"ready": R.contract.PACK, "target": "sic reference interpreter (sic's own tests; not a backend)"}


def main(argv: list[str]) -> int:
    path = argv[1] if len(argv) > 1 else os.environ.get("SIC_IR")
    if not path:
        print("usage: sic_refdriver.py IR.json (or SIC_IR)", file=sys.stderr)
        return 2
    driver = R.Driver(json.loads(Path(path).read_text(encoding="utf-8")))
    fd = os.environ.get("SIC_DRIVER_OUT")
    out = os.fdopen(int(fd), "w", encoding="utf-8", buffering=1) if fd else sys.stdout
    out.write(json.dumps(READY) + "\n")
    out.flush()
    for line in sys.stdin:
        if line.strip():
            out.write(json.dumps(driver.line(line), ensure_ascii=False) + "\n")
            out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
