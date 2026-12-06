"""The stores this project chose for its records: in memory, or in a SQLite file.

Both keep any entity of the IR, so nothing here is about meeting rooms. A store only
keeps records; the language's rules (types, references, `unique`, `on_delete`, the
transaction's working copy) are the runtime's (siclang_rt.Tx). The interface:

  begin()                     a transaction starts (the runtime holds its lock)
  get(entity, id)             the committed record, a fresh dict, or None
  scan(entity)                every committed record of the entity, in id order
  new_id(entity)              an id never given before for the entity
  commit(puts, deletes)       writes the records and removes the ids, all or nothing
  rollback()                  the transaction ends with nothing written

Records are dicts {"id", <fields>, "state"?} in the runtime's own values: an instant or
a duration is an int of milliseconds, a reference an int, a text a str.
"""
from __future__ import annotations

import json
import sqlite3


def _copy(v):
    if isinstance(v, list):
        return [_copy(x) for x in v]
    if isinstance(v, dict):
        return {k: _copy(x) for k, x in v.items()}
    if isinstance(v, str) and type(v) is not str:  # a text subclass (case-insensitive)
        return str(v)
    return v


class MemoryStore:
    """Dicts in this process: the data ends with it."""

    name = "memory"

    def __init__(self, spec):
        self.data = {e: {} for e in spec.entities}
        self.ids = {e: 0 for e in spec.entities}

    def begin(self):
        pass

    def get(self, entity, id_):
        r = self.data[entity].get(id_)
        return None if r is None else _copy(r)

    def scan(self, entity):
        return [_copy(r) for _, r in sorted(self.data[entity].items())]

    def new_id(self, entity):
        self.ids[entity] += 1
        return self.ids[entity]

    def commit(self, puts, deletes):
        for entity, rec in puts:
            self.data[entity][rec["id"]] = _copy(dict(rec))
        for entity, id_ in deletes:
            self.data[entity].pop(id_, None)

    def rollback(self):
        pass

    def close(self):
        pass


class SqliteStore:
    """A SQLite database (the standard library's sqlite3): a table per entity, a column
    per field. Texts, enums, dates and states are TEXT; integers, instants, durations,
    booleans and references INTEGER; a Decimal is TEXT holding its JSON number, so that
    it comes back exactly as it went in; lists and structs are TEXT holding JSON. The
    references are not foreign keys: `on_delete` is the runtime's. The ids of each
    entity come from the table _ids, inside the transaction."""

    name = "sqlite"

    def __init__(self, spec, path):
        self.spec = spec
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.columns = {}
        self.db.execute('CREATE TABLE IF NOT EXISTS "_ids" (entity TEXT PRIMARY KEY, next INTEGER NOT NULL)')
        for entity, decl in spec.entities.items():
            cols = {f: self._kind(d["type"]) for f, d in decl["fields"].items()}
            if "states" in decl:
                cols["state"] = "text"
            self.columns[entity] = cols
            ddl = ", ".join(f'"{c}" {"INTEGER" if k in ("int", "bool") else "TEXT"}' for c, k in cols.items())
            self.db.execute(f'CREATE TABLE IF NOT EXISTS "{entity}" (id INTEGER PRIMARY KEY, {ddl})')

    def _kind(self, t):
        t, _ = self.spec.resolve(t)
        if t["kind"] in ("list", "struct"):
            return "json"
        if t["kind"] == "entity":
            return "int"
        if t["kind"] == "scalar":
            return {"Integer": "int", "Timestamp": "int", "Duration": "int", "Boolean": "bool",
                    "Decimal": "json"}.get(t["name"], "text")
        return "text"

    def _out(self, v, kind):
        if v is None:
            return None
        if kind == "json":
            return json.dumps(_copy(v))
        if kind == "bool":
            return int(v)
        return str(v) if kind == "text" else v

    def _in(self, v, kind):
        if v is None:
            return None
        if kind == "json":
            return json.loads(v)
        if kind == "bool":
            return bool(v)
        return v

    def _row(self, entity, row):
        rec = {"id": row[0]}
        for (c, k), v in zip(self.columns[entity].items(), row[1:]):
            rec[c] = self._in(v, k)
        return rec

    def _select(self, entity):
        return "SELECT id, " + ", ".join(f'"{c}"' for c in self.columns[entity]) + f' FROM "{entity}"'

    def begin(self):
        self.db.execute("BEGIN IMMEDIATE")

    def get(self, entity, id_):
        row = self.db.execute(self._select(entity) + " WHERE id = ?", (id_,)).fetchone()
        return None if row is None else self._row(entity, row)

    def scan(self, entity):
        return [self._row(entity, r) for r in self.db.execute(self._select(entity) + " ORDER BY id")]

    def new_id(self, entity):
        row = self.db.execute('SELECT next FROM "_ids" WHERE entity = ?', (entity,)).fetchone()
        n = row[0] if row else 1
        self.db.execute('INSERT OR REPLACE INTO "_ids" (entity, next) VALUES (?, ?)', (entity, n + 1))
        return n

    def commit(self, puts, deletes):
        for entity, rec in puts:
            cols = self.columns[entity]
            names = ", ".join(["id", *(f'"{c}"' for c in cols)])
            marks = ", ".join("?" * (len(cols) + 1))
            self.db.execute(f'INSERT OR REPLACE INTO "{entity}" ({names}) VALUES ({marks})',
                            [rec["id"], *(self._out(rec.get(c), k) for c, k in cols.items())])
        for entity, id_ in deletes:
            self.db.execute(f'DELETE FROM "{entity}" WHERE id = ?', (id_,))
        self.db.execute("COMMIT")

    def rollback(self):
        if self.db.in_transaction:
            self.db.execute("ROLLBACK")

    def close(self):
        self.db.close()
