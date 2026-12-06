"""The project's own code, tested on its own (python3 -m unittest, in this folder): the
login, the scheduler's clock, the incidents, the SQLite store across restarts. What the
spec says is tested by sic through the driver, not here. It needs the IR (SIC_IR, or the
project's .sic/ir.json that `sic ir` writes)."""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import siclang_rt as rt  # noqa: E402
from app import app  # noqa: E402
from authenticate import identity, sign  # noqa: E402
from schedules import next_run  # noqa: E402
from stores import MemoryStore, SqliteStore  # noqa: E402

KEY = b"a key for this test only"


def seeded(store):
    service = rt.Service(app, store)
    anna = service.seed("User", {"email": "anna@example.com"})
    return service, anna


class Login(unittest.TestCase):
    def token(self, **claims):
        return "Bearer " + sign({"email": "anna@example.com", "exp": time.time() + 60, **claims}, KEY)

    def test_a_token_names_the_user_by_its_email(self):
        service, anna = seeded(MemoryStore(app.spec))
        who = identity(self.token(iss="https://id.example"), KEY, issuer="https://id.example")
        self.assertEqual(who, {"email": "anna@example.com"})
        self.assertEqual(service.call("Colleagues", {}, who), [])
        stranger = identity(self.token(email="zoe@example.com"), KEY)
        with self.assertRaises(rt.SpecError) as e:
            service.call("Colleagues", {}, stranger)
        self.assertEqual(e.exception.code, "unauthenticated")

    def test_a_wrong_token_is_nobody(self):
        good = self.token()
        self.assertIsNone(identity(None, KEY))
        self.assertIsNone(identity(good[:-2] + "xx", KEY))  # tampered
        self.assertIsNone(identity(good, b"another key"))
        self.assertIsNone(identity(self.token(exp=time.time() - 1), KEY))  # expired
        self.assertIsNone(identity(self.token(iss="https://other.example"), KEY, issuer="https://id.example"))
        self.assertIsNone(identity(self.token(aud="other"), KEY, audience="meeting-rooms"))
        self.assertIsNone(identity(self.token(email_verified=False), KEY))


class Scheduler(unittest.TestCase):
    def test_at_two_in_rome(self):
        summer = next_run("0 2 * * *", "Europe/Rome", datetime(2026, 7, 1, 10, 0, tzinfo=timezone.utc))
        self.assertEqual(summer, datetime(2026, 7, 2, 0, 0, tzinfo=timezone.utc))
        winter = next_run("0 2 * * *", "Europe/Rome", datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc))
        self.assertEqual(winter, datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc))

    def test_every_hour(self):
        self.assertEqual(next_run("0 * * * *", "Europe/Rome", datetime(2026, 7, 1, 10, 0, tzinfo=timezone.utc)),
                         datetime(2026, 7, 1, 11, 0, tzinfo=timezone.utc))


class Incidents(unittest.TestCase):
    def test_an_unexpected_error_reports_what_it_read(self):
        kept = []
        service = rt.Service(app, MemoryStore(app.spec), target="python", report=kept.append)
        anna = service.seed("User", {"email": "anna@example.com"})
        blue = service.seed("Room", {"name": "Sala Blu", "floor": "first", "capacity": 8, "price_per_hour": 30})
        service.seed("Room", {"name": "Sala Rossa", "floor": "ground", "capacity": 4, "price_per_hour": 12})
        real = app.handlers["GetRoom"]

        def broken(tx, inp):
            tx.get("Room", inp["record"])
            raise RuntimeError("a bug")
        app.handlers["GetRoom"] = broken
        try:
            with self.assertRaises(rt.SpecError) as e:
                service.call("GetRoom", {"record": blue}, anna, "2026-01-01T00:00:00Z")
        finally:
            app.handlers["GetRoom"] = real
        self.assertEqual(e.exception.code, "internal")
        (incident,) = kept
        self.assertEqual(incident["incident"], "sic-incident/0.1")
        self.assertEqual(incident["at"], app.spec.ops["GetRoom"]["at"])
        self.assertEqual(incident["request"], {"kind": "call", "name": "GetRoom", "user": anna,
                                               "now": "2026-01-01T00:00:00.000Z", "input": {"record": blue}})
        self.assertEqual([r["id"] for r in incident["data"]["Room"]], [blue])  # not the other room
        self.assertEqual([r["id"] for r in incident["data"]["User"]], [anna])


class Sqlite(unittest.TestCase):
    def test_the_data_stays_across_restarts(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "data.sqlite")
            store = SqliteStore(app.spec, path)
            service, anna = seeded(store)
            room = service.call("CreateRoom", {"name": "Sala Blu", "floor": "first", "capacity": 8, "price_per_hour": 30.5},
                                anna)
            store.close()
            store = SqliteStore(app.spec, path)
            service = rt.Service(app, store)
            self.assertEqual(service.call("GetRoom", {"record": room["id"]}, anna), room)
            with self.assertRaises(rt.SpecError) as e:  # the same name, another case
                service.call("CreateRoom", {"name": "sala blu", "floor": "first", "capacity": 2, "price_per_hour": 1}, anna)
            self.assertEqual(e.exception.code, "conflict")
            store.close()


if __name__ == "__main__":
    unittest.main()
