"""The meeting rooms: what each operation, query, reaction and schedule of the spec does
(spec/rooms.md, spec/bookings.md), on the project's runtime (siclang_rt.py). No line of
the spec is written here: every `at` comes from the IR, found by meaning (the require
of an error, the step of a unit)."""
from __future__ import annotations

import siclang_rt as rt

app = rt.App()


# --------------------------------------------------------------------------- Rooms

@app.operation("CreateRoom")
def create_room(tx, inp):
    return tx.create("Room", {k: inp[k] for k in ("name", "floor", "capacity", "price_per_hour", "active")})


@app.operation("GetRoom")
def get_room(tx, inp):
    return tx.get("Room", inp["record"])


@app.operation("UpdateRoom")
def update_room(tx, inp):
    record = tx.get("Room", inp["record"])
    tx.step("update")
    # a crud update changes only what arrives
    return tx.update(record, {k: v for k, v in inp.items() if k != "record" and v is not None})


@app.operation("DeleteRoom")
def delete_room(tx, inp):
    tx.step("delete")
    tx.delete(tx.get("Room", inp["record"]))


@app.operation("RoomsWithin")
def rooms_within(tx, inp):
    rooms = tx.all("Room", lambda r: r["active"] and r["price_per_hour"] <= inp["max_price"]
                   and (inp["floor"] is None or r["floor"] == inp["floor"]))
    return rt.order(rooms, (lambda r: r["price_per_hour"], "desc"), lambda r: r["name"])[0]


@app.operation("OutOfService")
def out_of_service(tx, inp):
    return rt.order(tx.all("Room", lambda r: not r["active"]), lambda r: r["name"])[0]


# --------------------------------------------------------------------------- Bookings

def organizes(tx, booking):
    return tx.get("Booking", booking)["organizer"] == tx.me


@app.operation("RequestBooking")
def request_booking(tx, inp):
    room = tx.get("Room", inp["room"])
    tx.require(room["active"], "room_out_of_service")
    at = tx.expr_at("require", error="bad_interval")
    tx.require(inp["ends_at"] > inp["starts_at"]
               and inp["ends_at"] <= rt.plus(inp["starts_at"], rt.hours(8, at), at), "bad_interval")
    tx.require(len(inp["attendees"]) < room["capacity"], "room_too_small")
    tx.require(tx.me not in inp["attendees"], "organizer_invited")
    tx.step("create", entity="Booking")
    return tx.create("Booking", {"room": inp["room"], "organizer": tx.me, "title": inp["title"],
                                 "starts_at": inp["starts_at"], "ends_at": inp["ends_at"],
                                 "attendees": inp["attendees"]})


@app.operation("Colleagues")
def colleagues(tx, inp):
    return rt.order(tx.all("User", lambda u: u["id"] != tx.me), lambda u: u["email"])[0]


for _name in ("ConfirmBooking", "CancelBooking", "ExtendBooking"):
    app.permission(_name)(lambda tx, inp: organizes(tx, inp["booking"]))


@app.operation("ConfirmBooking")
def confirm_booking(tx, inp):
    booking = tx.get("Booking", inp["booking"])
    tx.require(booking["starts_at"] > tx.now, "too_late")
    tx.step("let", name="clash")
    clash = tx.any("Booking", lambda o: o["room"] == booking["room"] and o["state"] == "confirmed"
                   and o["starts_at"] < booking["ends_at"] and booking["starts_at"] < o["ends_at"])
    tx.require(not clash, "room_busy")
    tx.step("apply", transition="confirm")
    tx.apply("confirm", booking)
    tx.emit("BookingConfirmed", booking=booking)
    return booking


@app.operation("CancelBooking")
def cancel_booking(tx, inp):
    booking = tx.get("Booking", inp["booking"])
    tx.step("apply", transition="cancel")
    tx.apply("cancel", booking)
    tx.emit("BookingCancelled", booking=booking)


@app.operation("ExtendBooking")
def extend_booking(tx, inp):
    booking = tx.get("Booking", inp["booking"])
    tx.require(booking["state"] == "requested", "not_a_request")
    at = tx.expr_at("require", error="bad_interval")
    tx.require(inp["by"] > rt.minutes(0, at)
               and rt.plus(booking["ends_at"], inp["by"], at) <= rt.plus(booking["starts_at"], rt.hours(8, at), at),
               "bad_interval")
    at = tx.expr_at("update")
    return tx.update(booking, {"ends_at": rt.plus(booking["ends_at"], inp["by"], at)})


@app.operation("MoveRequests")
def move_requests(tx, inp):
    tx.require(inp["from_room"] != inp["to_room"], "same_room")
    tx.step("update")
    for booking in tx.all("Booking", lambda b: b["room"] == inp["from_room"] and b["state"] == "requested"):
        tx.update(booking, {"room": inp["to_room"], "title": booking["title"] + " (spostata)"})


@app.reaction("LogConfirmation")
def log_confirmation(tx, event):
    tx.step("create", entity="LogEntry")
    tx.create("LogEntry", {"booking": event["booking"], "change": "confirmed", "at": tx.now})


@app.reaction("LogCancellation")
def log_cancellation(tx, event):
    tx.step("create", entity="LogEntry")
    tx.create("LogEntry", {"booking": event["booking"], "change": "cancelled", "at": tx.now})


@app.operation("MyAgenda")
def my_agenda(tx, inp):
    rows = tx.all("Booking", lambda b: b["state"] == "confirmed" and b["ends_at"] > inp["from"]
                  and (b["organizer"] == tx.me or tx.me in b["attendees"]))
    return rt.order(rows, lambda b: b["starts_at"], lambda b: b["title"])[0]


@app.operation("RoomBookings")
def room_bookings(tx, inp):
    rows = tx.all("Booking", lambda b: b["room"] == inp["room"])
    return rt.order(rows, (lambda b: b["confirmed_at"], "desc"), lambda b: b["title"], lambda b: b["starts_at"])[0]


@app.operation("ConfirmedCount")
def confirmed_count(tx, inp):
    return tx.count("Booking", lambda b: b["room"] == inp["room"] and b["state"] == "confirmed")


# --------------------------------------------------------------------------- cleaning up

@app.schedule("ExpireRequests")
def expire_requests(tx):
    tx.step("apply", transition="expire")
    tx.apply_all("expire", tx.all("Booking", lambda b: b["state"] == "requested" and b["starts_at"] <= tx.now))
    at = tx.expr_at("delete")
    for b in tx.all("Booking", lambda b: b["state"] == "expired"
                    and b["starts_at"] <= rt.minus(tx.now, rt.days(7, at), at)):
        tx.delete(b)


@app.schedule("PurgeLog")
def purge_log(tx):
    at = tx.expr_at("delete")
    for e in tx.all("LogEntry", lambda e: e["at"] < rt.minus(tx.now, rt.days(30, at), at)):
        tx.delete(e)
