"""The scheduler of this project: a thread per schedule waits for the next minute its
cron expression (in the IR, with the manifest's time zone, by zoneinfo) names, and runs
it on the service. Enough for one process; with several instances another project picks
a scheduler that runs each task once (system cron, a Kubernetes CronJob calling a
command, a job queue)."""
from __future__ import annotations

import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def _field(text: str, lo: int, hi: int) -> set[int]:
    """One field of a cron expression: *, */n, n, a-b, lists of them."""
    out = set()
    for part in text.split(","):
        rng, _, step = part.partition("/")
        start, end = (lo, hi) if rng == "*" else (int(rng.split("-")[0]), int(rng.split("-")[-1]))
        out.update(range(start, end + 1, int(step or 1)))
    return out


def next_run(cron: str, tz: str, after: datetime) -> datetime:
    """The first minute after `after` (UTC) whose local time the expression names
    (minute hour day-of-month month day-of-week, Sunday 0)."""
    minute, hour, dom, month, dow = cron.split()
    fields = (_field(minute, 0, 59), _field(hour, 0, 23), _field(dom, 1, 31), _field(month, 1, 12), _field(dow, 0, 6))
    zone = ZoneInfo(tz)
    t = after.astimezone(timezone.utc).replace(second=0, microsecond=0) + timedelta(minutes=1)
    for _ in range(366 * 24 * 60):
        local = t.astimezone(zone)
        if (local.minute in fields[0] and local.hour in fields[1] and local.day in fields[2]
                and local.month in fields[3] and (local.weekday() + 1) % 7 in fields[4]):
            return t
        t += timedelta(minutes=1)
    raise ValueError(f"{cron} never runs")


def start_schedules(service) -> list[threading.Thread]:
    tz = service.spec.timezone or "UTC"
    threads = []
    for name, s in service.spec.schedules.items():
        def loop(name=name, cron=s["cron"]):
            while True:
                when = next_run(cron, tz, datetime.now(timezone.utc))
                time.sleep(max(0.0, (when - datetime.now(timezone.utc)).total_seconds()))
                try:
                    service.schedule(name)
                except Exception as e:  # noqa: BLE001 - the error is logged, the next run comes
                    print(f"schedule {name}: {e}", file=sys.stderr)
        t = threading.Thread(target=loop, name=f"schedule {name}", daemon=True)
        t.start()
        threads.append(t)
    return threads
