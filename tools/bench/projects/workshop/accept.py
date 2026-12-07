"""The hidden acceptance tests of the workshop: black-box, through the HTTP API the steps fix,
the same for both arms and never shown to the agent.

    python3 tools/bench/projects/workshop/accept.py <workspace> <last step> [-o result.json]

Each step's group runs on a fresh application, and the groups of every step so far run after
each step: a later change must not break an earlier rule. The tests of a step use values that
later steps leave alone (morning bookings before step 2, few hours a week before step 5).
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from http_tests import App, Check, err, instant, main  # noqa: E402


def t(day: int, hh: int, mm: int = 0, ms: int = 0, month: int = 3, year: int = 2026) -> str:
    """An instant in March 2026 by default: the 2nd is a Monday, the 7th a Saturday."""
    return instant(datetime(year, month, day, hh, mm, 0, ms * 1000, tzinfo=timezone.utc))


NOW = t(2, 9)


def register(app: App, email: str, role: str = "member") -> int:
    s, b = app.req("POST", "/users", {"email": email, "name": email.split("@")[0], "role": role})
    return b["id"] if s == 201 and isinstance(b, dict) else -1


def people(app: App, prefix: str, members: int = 2, credits: int = 1000) -> tuple[str, list[str], dict[str, int]]:
    """A staff member and some members, all with the same credits."""
    staff = f"{prefix}-staff@shop.com"
    names = [f"{prefix}-m{i}@shop.com" for i in range(members)]
    ids = {staff: register(app, staff, "staff")}
    ids.update({m: register(app, m) for m in names})
    for u in ids.values():
        if credits:
            app.req("POST", f"/users/{u}/credits", {"amount": credits}, staff)
    return staff, names, ids


def machine(app: App, staff: str, name: str, rate: int = 10, max_hours: int = 8, **extra) -> int:
    s, b = app.req("POST", "/machines", {"name": name, "rate": rate, "max_hours": max_hours, **extra}, staff)
    return b["id"] if s == 201 and isinstance(b, dict) else -1


def book(app: App, user: str, mid: int, start: str, end: str, now: str = NOW):
    return app.req("POST", "/bookings", {"machine_id": mid, "starts_at": start, "ends_at": end}, user, now)


def bid(answer) -> int:
    s, b = answer
    return b["id"] if s == 201 and isinstance(b, dict) else -1


def cost(answer):
    s, b = answer
    return b.get("cost") if s == 201 and isinstance(b, dict) else (s, b)


def credits(app: App, user: str):
    s, b = app.req("GET", "/me", user=user)
    return b.get("credits") if s == 200 and isinstance(b, dict) else (s, b)


def cancel(app: App, user: str, booking: int, now: str):
    return app.req("POST", f"/bookings/{booking}/cancel", None, user, now)


def refund(answer):
    s, b = answer
    return b.get("refund") if s == 200 and isinstance(b, dict) else (s, b)


def step1(app: App, c: Check):
    s, b = app.req("POST", "/users", {"email": "ana@shop.com", "name": " Ana ", "role": "member"})
    c.eq("register answers 201 and the user with no credits",
         (s, {k: b.get(k) for k in ("email", "name", "role", "credits")} if isinstance(b, dict) else b),
         (201, {"email": "ana@shop.com", "name": "Ana", "role": "member", "credits": 0}))
    c.eq("an email in another case is taken",
         app.req("POST", "/users", {"email": "ANA@shop.com", "name": "Ana", "role": "member"}), (409, err("email_taken")))
    c.eq("a blank name is invalid", app.req("POST", "/users", {"email": "b@shop.com", "name": "  ", "role": "member"})[0], 400)
    c.eq("an unknown role is invalid", app.req("POST", "/users", {"email": "c@shop.com", "name": "C", "role": "boss"})[0], 400)
    c.eq("no X-User is 401", app.req("GET", "/me"), (401, err("unauthenticated")))
    c.eq("me shows the caller", (app.req("GET", "/me", user="ana@shop.com")[1] or {}).get("email"), "ana@shop.com")

    staff, (m1, m2, m3), ids = people(app, "s1", members=3, credits=0)
    c.eq("a member cannot top up", app.req("POST", f"/users/{ids[m1]}/credits", {"amount": 5}, m2), (403, err("forbidden")))
    c.eq("topping up a missing user is 404", app.req("POST", "/users/99999/credits", {"amount": 5}, staff),
         (404, err("not_found")))
    c.eq("an amount of 0 is invalid", app.req("POST", f"/users/{ids[m1]}/credits", {"amount": 0}, staff)[0], 400)
    c.eq("an amount of 10001 is invalid", app.req("POST", f"/users/{ids[m1]}/credits", {"amount": 10001}, staff)[0], 400)
    s, b = app.req("POST", f"/users/{ids[m1]}/credits", {"amount": 100}, staff)
    c.eq("staff top up and get the user", (s, b.get("credits") if isinstance(b, dict) else b), (200, 100))
    app.req("POST", f"/users/{ids[m2]}/credits", {"amount": 100}, staff)
    c.eq("me shows the credits", credits(app, m1), 100)

    c.eq("a member cannot add machines", app.req("POST", "/machines", {"name": "X", "rate": 1, "max_hours": 1}, m1),
         (403, err("forbidden")))
    c.eq("a rate of 0 is invalid", app.req("POST", "/machines", {"name": "X", "rate": 0, "max_hours": 1}, staff)[0], 400)
    c.eq("max_hours of 9 is invalid", app.req("POST", "/machines", {"name": "X", "rate": 1, "max_hours": 9}, staff)[0], 400)
    s, b = app.req("POST", "/machines", {"name": "laser", "rate": 10, "max_hours": 2}, staff)
    c.eq("adding a machine answers it", (s, {k: b.get(k) for k in ("name", "rate", "max_hours")} if isinstance(b, dict) else b),
         (201, {"name": "laser", "rate": 10, "max_hours": 2}))
    laser = b.get("id") if isinstance(b, dict) else -1
    lathe = machine(app, staff, "Lathe", rate=7, max_hours=4)
    drill = machine(app, staff, "drill", rate=4)
    c.eq("machines by name ignoring case, then id",
         [x.get("id") for x in app.req("GET", "/machines", user=m1)[1] or []], [drill, laser, lathe])

    c.eq("a missing machine is 404", book(app, m1, 99999, t(3, 10), t(3, 11)), (404, err("not_found")))
    c.eq("not_found comes before bad_slot", book(app, m1, 99999, t(3, 10, 5), t(3, 11)), (404, err("not_found")))
    c.eq("a start off the quarter hour is bad_slot", book(app, m1, laser, t(3, 10, 10), t(3, 11)), (409, err("bad_slot")))
    c.eq("a millisecond off is bad_slot", book(app, m1, laser, t(3, 10, 0, 1), t(3, 11)), (409, err("bad_slot")))
    c.eq("an end equal to the start is bad_slot", book(app, m1, laser, t(3, 10), t(3, 10)), (409, err("bad_slot")))
    c.eq("a malformed instant is invalid", book(app, m1, laser, "tomorrow", t(3, 11))[0], 400)
    c.eq("longer than max_hours is too_long", book(app, m1, laser, t(3, 10), t(3, 12, 15)), (409, err("too_long")))
    c.eq("a start equal to now is in_the_past", book(app, m1, laser, NOW, t(2, 10)), (409, err("in_the_past")))

    s, b = book(app, m1, laser, t(3, 10), t(3, 10, 45))
    c.eq("booking answers 201 with the cost rounded up once (7.5 -> 8)",
         (s, {k: b.get(k) for k in ("machine_id", "user", "starts_at", "ends_at", "cost")} if isinstance(b, dict) else b),
         (201, {"machine_id": laser, "user": m1, "starts_at": t(3, 10), "ends_at": t(3, 10, 45), "cost": 8}))
    first = b.get("id") if isinstance(b, dict) else -1
    c.eq("the cost is taken at once", credits(app, m1), 92)
    c.eq("an overlapping booking of the machine is machine_busy", book(app, m2, laser, t(3, 10, 30), t(3, 11)),
         (409, err("machine_busy")))
    touching = book(app, m2, laser, t(3, 10, 45), t(3, 11, 15))
    c.eq("bookings that touch do not overlap", touching[0], 201)
    c.eq("a booker cannot be on two machines at once", book(app, m1, lathe, t(3, 10, 15), t(3, 10, 30)),
         (409, err("you_are_busy")))
    c.eq("their own touching booking is fine", cost(book(app, m1, lathe, t(3, 10, 45), t(3, 11, 30))), 6)  # 5.25 -> 6
    c.eq("machine_busy comes before you_are_busy", book(app, m1, laser, t(3, 11), t(3, 11, 15)), (409, err("machine_busy")))
    c.eq("exactly max_hours is fine", cost(book(app, m2, laser, t(4, 9), t(4, 11))), 20)
    c.eq("no credits is insufficient_credits", book(app, m3, drill, t(3, 9), t(3, 10)), (409, err("insufficient_credits")))
    app.req("POST", f"/users/{ids[m3]}/credits", {"amount": 4}, staff)
    c.eq("exactly enough credits is fine", cost(book(app, m3, drill, t(3, 9), t(3, 10))), 4)
    c.eq("and leaves none", credits(app, m3), 0)

    c.eq("my bookings by start", [x.get("starts_at") for x in app.req("GET", "/bookings/mine", user=m1, now=NOW)[1] or []],
         [t(3, 10), t(3, 10, 45)])
    c.eq("ended bookings are not listed",
         [x.get("starts_at") for x in app.req("GET", "/bookings/mine", user=m1, now=t(3, 10, 45))[1] or []], [t(3, 10, 45)])

    c.eq("cancelling a missing booking is 404", cancel(app, m1, 99999, NOW), (404, err("not_found")))
    c.eq("someone else cannot cancel it", cancel(app, m2, first, NOW), (403, err("forbidden")))
    c.eq("a started booking cannot be cancelled", cancel(app, m1, first, t(3, 10)), (409, err("already_started")))
    s, b = cancel(app, m1, first, t(2, 10))
    c.eq("exactly 24 hours before refunds the whole cost",
         (s, {k: b.get(k) for k in ("cancelled_at", "refund")} if isinstance(b, dict) else b),
         (200, {"cancelled_at": t(2, 10), "refund": 8}))
    c.eq("the refund goes back to the credits", credits(app, m1), 92 - 6 + 8)
    c.eq("a booking cannot be cancelled twice", cancel(app, m1, first, t(2, 11)), (409, err("already_cancelled")))
    c.eq("a cancelled booking is not listed",
         [x.get("starts_at") for x in app.req("GET", "/bookings/mine", user=m1, now=NOW)[1] or []], [t(3, 10, 45)])
    c.eq("a cancelled booking frees the machine", book(app, m2, laser, t(3, 10), t(3, 10, 30))[0], 201)
    late = bid(book(app, m1, lathe, t(5, 9), t(5, 10)))  # 7
    c.eq("less than 24 hours before refunds half, rounded down", refund(cancel(app, m1, late, t(4, 9, 0, 1))), 3)


def step2(app: App, c: Check):
    staff, (m1, m2), _ = people(app, "s2")
    laser = machine(app, staff, "Laser")
    slow = machine(app, staff, "Slow", rate=3)
    c.eq("16:45 to 17:30 on a Tuesday costs 13", cost(book(app, m1, laser, t(3, 16, 45), t(3, 17, 30))), 13)
    c.eq("17:00 to 18:00 on a Wednesday costs 20", cost(book(app, m1, laser, t(4, 17), t(4, 18))), 20)
    c.eq("16:00 to 17:00 costs 10: the quarter starting at 16:45 is not evening",
         cost(book(app, m2, laser, t(2, 16), t(2, 17))), 10)
    c.eq("20:45 to 21:15 on a Friday costs 8 (7.5 rounded up)", cost(book(app, m1, laser, t(6, 20, 45), t(6, 21, 15))), 8)
    c.eq("Saturday evening is not evening price", cost(book(app, m2, laser, t(7, 17), t(7, 18))), 10)
    c.eq("Sunday evening neither", cost(book(app, m2, laser, t(8, 18), t(8, 19))), 10)
    c.eq("a quarter at a low rate is rounded up once (1.5 -> 2)", cost(book(app, m1, slow, t(5, 17), t(5, 17, 15))), 2)
    c.eq("the credits show the evening cost", credits(app, m1), 1000 - 13 - 20 - 8 - 2)
    late = bid(book(app, m2, laser, t(4, 20), t(4, 21)))  # 20
    c.eq("half of an evening cost comes back late", refund(cancel(app, m2, late, t(4, 10))), 10)


def step3(app: App, c: Check):
    staff, (m1, m2), _ = people(app, "s3")
    laser, lathe = machine(app, staff, "Laser"), machine(app, staff, "Lathe")
    a = bid(book(app, m1, laser, t(3, 10), t(3, 11)))  # 10
    c.eq("staff refund the whole cost even an hour before", refund(cancel(app, staff, a, t(3, 9))), 10)
    c.eq("the booker gets it back", credits(app, m1), 1000)
    b = bid(book(app, m1, laser, t(3, 12), t(3, 13)))
    c.eq("staff cancel a booking that has started", refund(cancel(app, staff, b, t(3, 12, 30))), 10)
    e = bid(book(app, m2, lathe, t(3, 9), t(3, 10)))
    c.eq("staff cannot cancel a booking that has ended", cancel(app, staff, e, t(3, 10)), (409, err("already_ended")))
    c.eq("a member still cannot cancel another's", cancel(app, m1, e, NOW), (403, err("forbidden")))

    x = bid(book(app, m1, laser, t(4, 9), t(4, 10)))
    y = bid(book(app, m2, laser, t(4, 11), t(4, 12)))
    z = bid(book(app, m2, laser, t(4, 12), t(4, 13)))
    other = bid(book(app, m1, lathe, t(4, 10, 30), t(4, 11)))
    body = {"starts_at": t(4, 9, 45), "ends_at": t(4, 12)}
    c.eq("members cannot close a machine", app.req("POST", f"/machines/{laser}/maintenance", body, m1), (403, err("forbidden")))
    c.eq("closing a missing machine is 404", app.req("POST", "/machines/99999/maintenance", body, staff), (404, err("not_found")))
    c.eq("a maintenance off the quarter hour is bad_slot",
         app.req("POST", f"/machines/{laser}/maintenance", {"starts_at": t(4, 9, 50), "ends_at": t(4, 12)}, staff),
         (409, err("bad_slot")))
    before = credits(app, m2)
    s, ans = app.req("POST", f"/machines/{laser}/maintenance", body, staff, NOW)
    c.eq("a maintenance cancels the overlapping bookings, in id order",
         (s, ans if not isinstance(ans, dict) else {k: ans.get(k) for k in ("machine_id", "starts_at", "ends_at", "cancelled")}),
         (201, {"machine_id": laser, "starts_at": t(4, 9, 45), "ends_at": t(4, 12), "cancelled": sorted([x, y])}))
    c.eq("with the whole cost back", credits(app, m2) - before if isinstance(before, int) else before, 10)
    c.eq("the booking touching it and the other machine's stay",
         [b_.get("id") for b_ in app.req("GET", "/bookings/mine", user=m2, now=NOW)[1] or []], [e, z])
    c.eq("other machines' bookings stay",
         [b_.get("id") for b_ in app.req("GET", "/bookings/mine", user=m1, now=NOW)[1] or []], [other])
    c.eq("a new booking during maintenance is refused", book(app, m1, laser, t(4, 10), t(4, 10, 30)),
         (409, err("maintenance")))
    c.eq("maintenance comes before machine_busy", book(app, m1, laser, t(4, 11, 45), t(4, 12, 15)),
         (409, err("maintenance")))
    c.eq("a booking touching the maintenance is fine", book(app, m1, laser, t(4, 9, 30), t(4, 9, 45))[0], 201)


def step4(app: App, c: Check):
    staff, (m1, m2), ids = people(app, "s4")
    s, b = app.req("POST", "/machines", {"name": "Saw", "rate": 10, "max_hours": 4, "training": True}, staff)
    c.eq("a machine can need training", (s, b.get("training") if isinstance(b, dict) else b), (201, True))
    saw = b.get("id") if isinstance(b, dict) else -1
    plain = machine(app, staff, "Printer")
    c.eq("machines show whether they need it",
         [(x.get("id"), x.get("training")) for x in app.req("GET", "/machines", user=m1)[1] or []],
         [(plain, False), (saw, True)])
    c.eq("an untrained member cannot book it", book(app, m1, saw, t(3, 10), t(3, 11)), (409, err("not_trained")))
    c.eq("in_the_past comes before not_trained", book(app, m1, saw, NOW, t(2, 10)), (409, err("in_the_past")))
    c.eq("a machine with no training needs none", book(app, m1, plain, t(3, 10), t(3, 11))[0], 201)
    c.eq("members cannot record training",
         app.req("POST", f"/users/{ids[m2]}/training", {"machine_id": saw}, m1), (403, err("forbidden")))
    c.eq("training for a missing user is 404",
         app.req("POST", "/users/99999/training", {"machine_id": saw}, staff), (404, err("not_found")))
    c.eq("training on a missing machine is 404",
         app.req("POST", f"/users/{ids[m1]}/training", {"machine_id": 99999}, staff), (404, err("not_found")))
    s, b = app.req("POST", f"/users/{ids[m1]}/training", {"machine_id": saw}, staff, NOW)
    c.eq("training is valid 365 days", (s, b if not isinstance(b, dict) else {k: b.get(k) for k in ("user_id", "machine_id", "valid_until")}),
         (201, {"user_id": ids[m1], "machine_id": saw, "valid_until": t(2, 9, year=2027)}))
    c.eq("trained, they book it", book(app, m1, saw, t(4, 10), t(4, 11))[0], 201)
    c.eq("a booking ending exactly when the training does is fine",
         book(app, m1, saw, t(2, 8, year=2027), t(2, 9, year=2027))[0], 201)
    c.eq("one ending after it is not_trained",
         book(app, m1, saw, t(2, 9, year=2027), t(2, 9, 15, year=2027)), (409, err("not_trained")))
    app.req("POST", f"/users/{ids[m1]}/training", {"machine_id": saw}, staff, t(12, 9))
    c.eq("recording it again renews it", book(app, m1, saw, t(2, 9, year=2027), t(2, 9, 15, year=2027))[0], 201)
    c.eq("not_trained comes before machine_busy", book(app, m2, saw, t(4, 10), t(4, 11)), (409, err("not_trained")))
    app.req("POST", f"/users/{ids[m2]}/training", {"machine_id": plain}, staff)
    c.eq("training on another machine does not count", book(app, m2, saw, t(5, 10), t(5, 11)), (409, err("not_trained")))
    c.eq("staff need no training", book(app, staff, saw, t(5, 10), t(5, 11))[0], 201)


def step5(app: App, c: Check):
    staff, (m1, m2, m3), _ = people(app, "s5", members=3)
    big = machine(app, staff, "Big", rate=1)
    other = machine(app, staff, "Other", rate=1)
    got = [book(app, m1, big, t(9, 8), t(9, 12))[0], book(app, m1, other, t(10, 8), t(10, 12))[0],
           book(app, m1, big, t(11, 8), t(11, 10))[0]]
    c.eq("a member holds 10 hours in a week", got, [201, 201, 201])
    c.eq("a quarter more is weekly_limit", book(app, m1, big, t(15, 8), t(15, 8, 15)), (409, err("weekly_limit")))
    c.eq("the next week starts on Monday at 00:00", book(app, m1, big, t(16, 0), t(16, 1))[0], 201)
    c.eq("staff have no limit",
         [book(app, staff, other, t(d, 8), t(d, 14))[0] for d in (12, 13)], [201, 201])
    book(app, m2, big, t(12, 8), t(12, 16))
    book(app, m2, big, t(13, 8), t(13, 9))
    c.eq("a booking counts in the week it starts, whole",
         book(app, m2, other, t(15, 23), t(16, 1, 15)), (409, err("weekly_limit")))
    c.eq("one starting at Monday 00:00 counts in the next", book(app, m2, other, t(16, 2), t(16, 9))[0], 201)
    third, dear = machine(app, staff, "Third", rate=1), machine(app, staff, "Dear", rate=1000)
    book(app, m3, third, t(9, 8), t(9, 16))
    c.eq("weekly_limit comes before insufficient_credits", book(app, m3, dear, t(10, 8), t(10, 11)),
         (409, err("weekly_limit")))

    a = bid(book(app, m3, other, t(3, 12), t(3, 14)))
    c.eq("less than 2 hours before refunds nothing", refund(cancel(app, m3, a, t(3, 10, 0, 1))), 0)
    b = bid(book(app, m3, other, t(4, 12), t(4, 14)))
    c.eq("exactly 2 hours before still refunds half", refund(cancel(app, m3, b, t(4, 10))), 1)
    d = bid(book(app, m3, other, t(5, 12), t(5, 14)))
    c.eq("staff still refund the whole cost", refund(cancel(app, staff, d, t(5, 11, 59))), 2)


def step6(app: App, c: Check):
    staff, (m1, m2), _ = people(app, "s6")
    laser, lathe, printer = (machine(app, staff, n) for n in ("Laser", "Lathe", "Printer"))
    week = [bid(book(app, m1, laser, t(d, 8), t(d, 12))) for d in (9, 10, 11)]  # 12 hours asked, 10 allowed
    c.eq("the third 4 hours went beyond the limit", week[2], -1)
    cancel(app, m1, week[1], NOW)
    c.eq("a booking the member cancelled does not count", book(app, m1, laser, t(12, 8), t(12, 12))[0], 201)
    staff_cancelled = bid(book(app, m2, lathe, t(9, 8), t(9, 16)))
    book(app, m2, lathe, t(10, 8), t(10, 10))
    cancel(app, staff, staff_cancelled, NOW)
    c.eq("one the staff cancelled does not count", book(app, m2, lathe, t(11, 8), t(11, 16))[0], 201)
    app.req("POST", f"/machines/{lathe}/maintenance", {"starts_at": t(11, 0), "ends_at": t(12, 0)}, staff, NOW)
    c.eq("one maintenance cancelled does not count", book(app, m2, printer, t(12, 8), t(12, 15))[0], 201)
    c.eq("nor makes the booker busy", book(app, m2, laser, t(11, 9), t(11, 10))[0], 201)
    c.eq("a staff cancellation frees the machine", book(app, m1, lathe, t(9, 13), t(9, 14))[0], 201)
    c.eq("16:45 to 17:30 on a Thursday costs 13", cost(book(app, m1, printer, t(5, 16, 45), t(5, 17, 30))), 13)
    c.eq("20:30 to 21:30 on a Wednesday costs 15", cost(book(app, m1, printer, t(4, 20, 30), t(4, 21, 30))), 15)


STEPS = [step1, step2, step3, step4, step5, step6]


if __name__ == "__main__":
    sys.exit(main(sys.argv, STEPS))
