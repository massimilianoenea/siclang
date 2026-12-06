"""The schedules of a spec, as the compiler takes them.

SicLang does not run schedules: it says when they run (a cron expression and a time
zone), and the driver's `schedule` request runs one now; the project picks its
scheduler, in its own code. Checks:

- the compiler allows only what cron says exactly (E0271): n minutes dividing the hour,
  n hours dividing the day, a day, a week, a time of day only for days and weeks; and a
  timezone of the tz database (E0272);
- each allowed `every`/`at` becomes the cron expression that says it, in the IR.

Usage: python3 tests/check_schedules.py   (needs uv)
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reference_backend as B  # noqa: E402

B.under_uv(__file__)
sys.path.insert(0, str(B.TOOLS))

import sic_ir  # noqa: E402

# (unit, n, at) -> the cron expression
CRON = [
    (("minute", 1, None), "* * * * *"), (("minute", 15, None), "*/15 * * * *"), (("minute", 30, None), "*/30 * * * *"),
    (("hour", 1, None), "0 * * * *"), (("hour", 6, None), "0 */6 * * *"),
    (("day", 1, None), "0 0 * * *"), (("day", 1, "03:00"), "0 3 * * *"), (("day", 1, "23:45"), "45 23 * * *"),
    (("week", 1, None), "0 0 * * 1"), (("week", 1, "09:30"), "30 9 * * 1"),
]
REFUSED = [("every: 7 minutes", "every 7 minutes"), ("every: 5 hours", "every 5 hours"),
           ("every: 2 days", "every 2 days"), ("every: 2 weeks", "every 2 weeks"),
           ('every: 15 minutes\nat: "03:00"', "a time of day on minutes"), ('every: day\nat: "25:00"', "25:00")]


def check(project: Path) -> str:
    r = B.sic("check", project)
    return r.stdout + r.stderr


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{path.name}: no {old!r}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def main() -> int:
    results: list[tuple[str, bool]] = []

    def expect(what: str, ok: bool, detail: str = "") -> None:
        results.append((what, ok))
        print(("OK  " if ok else "NO  ") + what + (f" | {detail[-900:]}" if detail and not ok else ""), flush=True)

    wrong = [(args, want, sic_ir.cron(args[1], args[0], args[2])) for args, want in CRON
             if sic_ir.cron(args[1], args[0], args[2]) != want]
    expect(f"{len(CRON)} forms of every/at become the cron expression that says them", not wrong, str(wrong))

    work = Path(tempfile.mkdtemp(prefix="sic-schedules-"))
    project = B.copy("shopping-list", work / "shop")
    lists = project / "spec" / "lists.md"
    every = 'every: day\nat: "03:00"'
    for text, what in REFUSED:
        edit(lists, every, text)
        out = check(project)
        expect(f"{what} is E0271", "E0271" in out, out)
        every = text
    edit(lists, every, "every: minute")
    edit(project / "project.yaml", "timezone: Europe/Rome", "timezone: Mars/Olympus")
    out = check(project)
    expect("a time zone the tz database does not know is E0272", "E0272" in out and "project.yaml" in out, out)
    edit(project / "project.yaml", "timezone: Mars/Olympus", "timezone: Europe/Rome")
    out = check(project)
    expect("every minute, in Europe/Rome: no error", "0 errors" in out, out)

    shutil.rmtree(work, ignore_errors=True)
    failed = [w for w, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
