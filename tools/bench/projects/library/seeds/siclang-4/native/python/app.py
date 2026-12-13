"""Runtime + application + store of the library. Standard library only."""
import copy
import datetime
import json
import os
import re

TS_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]{1,3}))?Z")
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+")
MAXINT = 2 ** 53 - 1


class Err(Exception):
    def __init__(self, code, at=None, detail=""):
        super().__init__(code)
        self.code, self.at, self.detail = code, at, detail or code


# ---------------------------------------------------------------- IR lookups
_IR = None


def ir():
    global _IR
    if _IR is None:
        _IR = {}
        p = os.environ.get("SIC_IR")
        if p and os.path.exists(p):
            with open(p) as f:
                _IR = json.load(f)
    return _IR


def _line(at):
    return at or None


def op_at(op):
    o = ir().get("operations", {}).get(op, {})
    return _line(o.get("at"))


def input_at(op, name):
    o = ir().get("operations", {}).get(op, {})
    return _line(o.get("input", {}).get(name, {}).get("at"))


def perm_at(op):
    o = ir().get("operations", {}).get(op, {})
    return _line((o.get("allow") or {}).get("at"))


def require_at(op, error):
    o = ir().get("operations", {}).get(op, {})
    for s in o.get("steps", []):
        if s.get("op") == "require" and s.get("error") == error:
            return _line(s.get("at"))
    return None


def field_at(entity, name):
    e = ir().get("entities", {}).get(entity, {})
    return _line(e.get("fields", {}).get(name, {}).get("at"))


def unique_at(entity):
    e = ir().get("entities", {}).get(entity, {})
    u = e.get("unique") or []
    return _line(u[0].get("at")) if u else None


# ---------------------------------------------------------------- values
def fmt_ts(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (dt.microsecond // 1000)


def parse_ts(s):
    """Return a normalized timestamp text or None."""
    if not isinstance(s, str):
        return None
    m = TS_RE.fullmatch(s)
    if not m or not s.isascii():
        return None
    y, mo, d, h, mi, se = (int(m.group(i)) for i in range(1, 7))
    ms = int((m.group(7) or "0").ljust(3, "0"))
    if y < 1:
        return None
    try:
        dt = datetime.datetime(y, mo, d, h, mi, se, ms * 1000)
    except ValueError:
        return None
    return fmt_ts(dt)


def parse_dt(s):
    return datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ")


def add_days(ts, n):
    return fmt_ts(parse_dt(ts) + datetime.timedelta(days=n))


def clock():
    return fmt_ts(datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None))


def as_int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if abs(v) <= MAXINT else None
    if isinstance(v, float) and v == v and v not in (float("inf"), float("-inf")) and v == int(v):
        return int(v) if abs(v) <= MAXINT else None
    return None


# Type specs: ("text", lo, hi, trim) | ("email",) | ("enum", values) | ("bool",) | ("ts",) | ("ref", Entity)
PERSON_NAME = ("text", 1, 60, True)
ITEM_TITLE = ("text", 1, 100, True)
ROLE = ("enum", ["member", "librarian"])

SCHEMA = {
    "User": {"email": (("email",), True)},
    "Person": {"user": (("ref", "User"), True), "name": (PERSON_NAME, True), "role": (ROLE, True)},
    "Item": {"title": (ITEM_TITLE, True), "available": (("bool",), False)},
    "Loan": {
        "item": (("ref", "Item"), True),
        "borrower": (("ref", "User"), True),
        "borrowed_at": (("ts",), True),
        "due_at": (("ts",), True),
        "returned_at": (("ts",), False),
    },
}
DEFAULTS = {"Item": {"available": True}}
STATES = {"Loan": (["open", "closed"], "open")}
ORDER = ["User", "Person", "Item", "Loan"]


def shape(t, v):
    """Phase 3: JSON type of a value. Returns the (coerced) value or raises invalid_input."""
    k = t[0]
    if k in ("text", "email"):
        ok = isinstance(v, str)
    elif k == "enum":
        ok = isinstance(v, str) and v in t[1]
    elif k == "bool":
        ok = isinstance(v, bool)
    elif k == "ts":
        n = parse_ts(v)
        if n is None:
            raise Err("invalid_input")
        return n
    elif k == "ref":
        n = as_int(v)
        if n is None:
            raise Err("invalid_input")
        return n
    else:
        ok = False
    if not ok:
        raise Err("invalid_input")
    return v


def constrain(t, v, at):
    """Phase 4: constraints of a value (not the lookup of references)."""
    if t[0] == "text":
        if t[3]:
            v = v.strip()
        if not (t[1] <= len(v) <= t[2]):
            raise Err("invalid_input", at)
    elif t[0] == "email":
        v = v.strip() if False else v
        if not EMAIL_RE.fullmatch(v):
            raise Err("invalid_input", at)
    return v


# ---------------------------------------------------------------- store
class Store:
    def __init__(self, path=None):
        self.path = path
        self.data = {e: [] for e in ORDER}
        self.next = {e: 1 for e in ORDER}
        if path and os.path.exists(path) and os.path.getsize(path):
            with open(path) as f:
                saved = json.load(f)
            self.data, self.next = saved["data"], saved["next"]
            for l in self.data["Loan"]:
                if "due_at" not in l:
                    l["due_at"] = fmt_ts(parse_dt(l["borrowed_at"]) + datetime.timedelta(days=14))

    def save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"data": self.data, "next": self.next}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    def snapshot(self):
        return copy.deepcopy((self.data, self.next))

    def restore(self, snap):
        self.data, self.next = snap

    def get(self, entity, id_):
        for r in self.data[entity]:
            if r["id"] == id_:
                return r
        return None

    def find(self, entity, pred):
        return [r for r in self.data[entity] if pred(r)]

    def insert(self, entity, values):
        r = {"id": self.next[entity]}
        self.next[entity] += 1
        r.update(values)
        self.data[entity].append(r)
        return r

    def user_by_email(self, email):
        e = email.lower()
        for r in self.data["User"]:
            if r["email"].lower() == e:
                return r
        return None

    def check_keys(self, entities):
        """End of transaction: unique keys of the entities written."""
        if "User" in entities:
            seen = set()
            for r in self.data["User"]:
                k = r["email"].lower()
                if k in seen:
                    raise Err("conflict", None)
                seen.add(k)
        if "Person" in entities:
            seen = set()
            for r in self.data["Person"]:
                if r["user"] in seen:
                    raise Err("conflict", unique_at("Person"))
                seen.add(r["user"])


def render(entity, r):
    out = {"id": r["id"]}
    for f in SCHEMA[entity]:
        out[f] = r.get(f)
    if entity in STATES:
        out["state"] = r["state"]
    return out


# ---------------------------------------------------------------- the application
class App:
    def __init__(self, store):
        self.s = store

    OPS = {
        "Register": {"inputs": {"name": PERSON_NAME, "role": ROLE}, "writes": {"Person"}},
        "AddItem": {"inputs": {"title": ITEM_TITLE}, "writes": {"Item"}},
        "ListItems": {"inputs": {}, "writes": set()},
        "Borrow": {"inputs": {"item": ("ref", "Item")}, "writes": {"Loan", "Item"}},
        "Return": {"inputs": {"loan": ("ref", "Loan")}, "writes": {"Loan", "Item"}},
        "MyLoans": {"inputs": {}, "writes": set()},
        "AllLoans": {"inputs": {}, "writes": set()},
    }

    def resolve_user(self, user):
        if user is None:
            return None
        if isinstance(user, dict):
            if set(user) != {"email"} or not isinstance(user["email"], str):
                raise Err("unauthenticated")
            r = self.s.user_by_email(user["email"])
        else:
            n = as_int(user)
            r = self.s.get("User", n) if n is not None else None
        if r is None:
            raise Err("unauthenticated")
        return r

    def call(self, name, input_, user, now):
        spec = self.OPS.get(name)
        if spec is None:
            raise Err("no_such_call")
        me = self.resolve_user(user)
        # 3. shape of the whole input
        if input_ is None:
            input_ = {}
        if not isinstance(input_, dict):
            raise Err("invalid_input")
        decl = spec["inputs"]
        if set(input_) - set(decl):
            raise Err("invalid_input")
        vals = {}
        for k, t in decl.items():
            if input_.get(k) is None:
                raise Err("invalid_input")
            vals[k] = shape(t, input_[k])
        # 4. each input
        for k, t in decl.items():
            vals[k] = constrain(t, vals[k], input_at(name, k))
            if t[0] == "ref" and self.s.get(t[1], vals[k]) is None:
                raise Err("not_found", input_at(name, k))
        if me is None:
            raise Err("forbidden", perm_at(name))
        snap = self.s.snapshot()
        try:
            out = getattr(self, "op_" + name)(me, vals, now)
            self.s.check_keys(spec["writes"])
        except BaseException:
            self.s.restore(snap)
            raise
        if spec["writes"]:
            self.s.save()
        return out

    def is_librarian(self, me):
        p = self.person_of(me)
        return bool(p and p["role"] == "librarian")

    def person_of(self, me):
        ps = self.s.find("Person", lambda p: p["user"] == me["id"])
        return ps[0] if ps else None

    # -- operations
    def op_Register(self, me, v, now):
        r = self.s.insert("Person", {"user": me["id"], "name": v["name"], "role": v["role"]})
        return render("Person", r)

    def op_AddItem(self, me, v, now):
        p = self.person_of(me)
        if p is None:
            raise Err("forbidden", perm_at("AddItem"))
        if p["role"] != "librarian":
            raise Err("forbidden", perm_at("AddItem"))
        r = self.s.insert("Item", {"title": v["title"], "available": True})
        return render("Item", r)

    def op_ListItems(self, me, v, now):
        items = sorted(self.s.data["Item"], key=lambda r: (r["title"].lower(), r["id"]))
        return [render("Item", r) for r in items]

    def op_Borrow(self, me, v, now):
        item = self.s.get("Item", v["item"])
        open_loans = self.s.find("Loan", lambda l: l["state"] == "open")
        if any(l["item"] == item["id"] for l in open_loans):
            raise Err("item_on_loan", require_at("Borrow", "item_on_loan"))
        mine = [l for l in open_loans if l["borrower"] == me["id"]]
        if any(l["due_at"] < now for l in mine):
            raise Err("has_overdue", require_at("Borrow", "has_overdue"))
        if len(mine) >= (10 if self.is_librarian(me) else 3):
            raise Err("too_many_loans", require_at("Borrow", "too_many_loans"))
        loan = self.s.insert("Loan", {"item": item["id"], "borrower": me["id"], "borrowed_at": now, "due_at": add_days(now, 14),
                                      "returned_at": None, "state": "open"})
        item["available"] = False
        return render("Loan", loan)

    def op_Return(self, me, v, now):
        loan = self.s.get("Loan", v["loan"])
        if loan["borrower"] != me["id"] and not self.is_librarian(me):
            raise Err("forbidden", perm_at("Return"))
        if loan["state"] != "open":
            raise Err("already_returned", require_at("Return", "already_returned"))
        loan["state"] = "closed"
        loan["returned_at"] = now
        self.s.get("Item", loan["item"])["available"] = True
        return render("Loan", loan)

    def op_MyLoans(self, me, v, now):
        ls = self.s.find("Loan", lambda l: l["state"] == "open" and l["borrower"] == me["id"])
        ls.sort(key=lambda l: (l["borrowed_at"], l["id"]))
        return [render("Loan", l) for l in ls]

    def op_AllLoans(self, me, v, now):
        if not self.is_librarian(me):
            raise Err("forbidden", perm_at("AllLoans"))
        ls = self.s.find("Loan", lambda l: l["state"] == "open")
        ls.sort(key=lambda l: (l["borrowed_at"], l["id"]))
        return [render("Loan", l) for l in ls]

    # -- permission alone
    def allowed(self, name, input_, user, now):
        spec = self.OPS.get(name)
        if spec is None:
            raise Err("no_such_call")
        me = self.resolve_user(user)
        if input_ is None:
            input_ = {}
        if not isinstance(input_, dict):
            raise Err("invalid_input")
        for k, t in spec["inputs"].items():
            if k in input_:
                shape(t, input_[k])
        if me is None:
            return False
        if name in ("AddItem", "AllLoans"):
            return self.is_librarian(me)
        if name == "Return":
            if "loan" not in input_:
                raise Err("invalid_input")
            loan = self.s.get("Loan", as_int(input_["loan"]))
            if loan is None:
                raise Err("not_found", input_at("Return", "loan"))
            return loan["borrower"] == me["id"] or self.is_librarian(me)
        return True

    # -- seed
    def seed(self, entity, values, state, now):
        sch = SCHEMA.get(entity)
        if sch is None:
            raise Err("invalid_input")
        if not isinstance(values, dict) or set(values) - set(sch):
            raise Err("invalid_input")
        vals = {}
        for f, (t, required) in sch.items():
            v = values.get(f)
            if v is None:
                if f in DEFAULTS.get(entity, {}):
                    vals[f] = DEFAULTS[entity][f]
                elif required:
                    raise Err("invalid_input")
                else:
                    vals[f] = None
                continue
            vals[f] = shape(t, v)
        st = None
        if entity in STATES:
            st = STATES[entity][1] if state is None else state
            if st not in STATES[entity][0]:
                raise Err("invalid_input")
        elif state is not None:
            raise Err("invalid_input")
        snap = self.s.snapshot()
        try:
            for f, (t, _) in sch.items():
                if vals[f] is not None:
                    vals[f] = constrain(t, vals[f], field_at(entity, f))
                    if t[0] == "ref" and self.s.get(t[1], vals[f]) is None:
                        raise Err("not_found", field_at(entity, f))
            if st is not None:
                vals["state"] = st
            r = self.s.insert(entity, vals)
            self.s.check_keys({entity})
        except BaseException:
            self.s.restore(snap)
            raise
        self.s.save()
        return r["id"]

    def dump(self):
        return {e: [render(e, r) for r in self.s.data[e]] for e in ORDER}


def json_loads(line):
    def bad(c):
        raise ValueError(c)
    return json.loads(line, parse_constant=bad)
