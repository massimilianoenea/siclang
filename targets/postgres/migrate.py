"""postgres@0.1 database pack, migrations: the SQL that takes a database from the schema
of one version of the spec to the schema of the next (docs/migrations.md).

  ddl_statements(tables)             the first migration, from nothing
  snapshot(ir)                       the schema a spec asks for, as data: the tables of
                                     Model.tables(), with each column's default (and a
                                     state's initial value), for the rows already there
  migration(old, new, decisions)     the statements from one snapshot to the other, and
                                     the problems that need a decision

The change of a spec says most of a migration: a new entity is a new table, a new
optional field a new column, a new required field a column filled with its default. What
it cannot say is what happened to something that is gone: renamed or dropped. A rename
keeps the data and a drop loses it, so neither is guessed: each must be named in the
decisions, or the migration stops with a problem that says what to name.

  decisions = {"rename": {"Old": "New",                 an entity
                          "Item.old": "new",            a field (of the entity's new name)
                          "Item.state.old": "new"},     a value of an enum or of the states
               "drop": {"Item", "Item.field"}}

Problems, as `E05xx message`:

  E0520  a required field without a default, or one that was optional: the rows already
         there need a value
  E0521  an entity or a field is gone and the decisions do not say if renamed or dropped
  E0522  the type of a field changes and the values already there do not convert
  E0523  a value of an enum is gone: rows may have it (rename it to another value)
"""

from __future__ import annotations

import json

from plan import PACK, Model, snake
from sql import (column_sql, create_table, ddl, fkey, foreign_key, id_default, index, key_indexes, lit, q, unlink,
                 unlinks)

# conversions the database does by itself: old storage -> new storage
CONVERTS = {("int", "float"): "double precision"}


def snapshot(ir: dict) -> dict:
    tables = Model(ir).tables()
    for t in tables:
        e = ir["entities"][t["entity"]]
        for c in t["columns"]:
            if c["name"] == "state" and "states" in e:
                c["default"] = e["states"]["initial"]
            elif "default" in e["fields"].get(c["name"], {}):
                c["default"] = e["fields"][c["name"]]["default"]
    return {"database": PACK, "tables": tables}


def ddl_statements(tables: list[dict]) -> list[str]:
    """The first migration: the whole schema, from nothing."""
    return ddl(tables).split("\n")[1:]


def default_sql(c: dict) -> str | None:
    """The column's default as SQL: what the rows already there get."""
    if "default" not in c:
        return None
    v = c["default"]
    if c["storage"] == "json":
        return lit(json.dumps(v)) + "::jsonb"
    return lit(v)


def same_type(a: dict, b: dict) -> bool:
    return column_sql({**a, "optional": True, "values": []}) == column_sql({**b, "optional": True, "values": []})


def migration(old: dict, new: dict, decisions: dict | None = None) -> tuple[list[str], list[str]]:
    decisions = decisions or {}
    rename: dict[str, str] = decisions.get("rename", {})
    drop: set[str] = set(decisions.get("drop", ()))
    problems: list[str] = []
    olds = {t["entity"]: t for t in old["tables"]}
    news = {t["entity"]: t for t in new["tables"]}
    # an entity of the old schema -> its name in the new one
    moved = {e: rename.get(e, e) for e in olds}

    renames, drops, table_drops, creates, adds, alters, keys, indexes, drop_keys = [], [], [], [], [], [], [], [], []
    for e, t in olds.items():
        to = moved[e]
        if to in news:
            if to != e:
                nt = news[to]
                renames.append(f"ALTER TABLE {q(t['name'])} RENAME TO {q(nt['name'])};")
                # the constraints keep the names a new schema would give them
                named = [(f"{t['name']}_pkey", f"{nt['name']}_pkey")]
                for c in t["columns"]:
                    if c["storage"] == "id":
                        named.append((fkey(t["name"], c["name"]), fkey(nt["name"], c["name"])))
                    if c["storage"] == "enum":
                        named.append((f"{t['name']}_{c['name']}_check", f"{nt['name']}_{c['name']}_check"))
                renames += [f"ALTER TABLE {q(nt['name'])} RENAME CONSTRAINT {q(a)} TO {q(b)};" for a, b in named]
        elif e in drop:
            table_drops.append(f"DROP TABLE {q(t['name'])};")
        else:
            problems.append(f"E0521 the entity {e} is no longer in the spec, and its records would be lost: "
                            f"if it was renamed, rename {e}=<new name>; to drop it and its data, drop {e}")
    for e, nt in news.items():
        source = next((o for o, to in moved.items() if to == e and o in olds), None)
        if source is None:
            creates += create_table(nt)
            keys += [foreign_key(nt, c) for c in nt["columns"] if c["storage"] == "id"]
            indexes += [index(nt, c) for c in nt["columns"] if c["storage"] == "id"]
            continue
        ot, table = olds[source], q(nt["name"])
        if ot.get("ids") != nt.get("ids"):
            # the records already there keep their ids (docs/migrations.md)
            alters.append(f'ALTER TABLE {table} ALTER COLUMN "id" SET DEFAULT {id_default(nt)};')
        ocols = {c["name"]: c for c in ot["columns"]}
        ncols = {c["name"]: c for c in nt["columns"]}
        came = {}  # a column of the new table -> the old column it comes from
        for name, c in ocols.items():
            to = rename.get(f"{e}.{name}", name)
            if to in ncols:
                came[to] = c
                if to != name:
                    renames.append(f"ALTER TABLE {table} RENAME COLUMN {q(name)} TO {q(to)};")
                    if c["storage"] == "id":
                        renames.append(f"ALTER TABLE {table} RENAME CONSTRAINT {q(fkey(nt['name'], name))} "
                                       f"TO {q(fkey(nt['name'], to))};")
                    if c["storage"] == "enum":
                        renames.append(f"ALTER TABLE {table} RENAME CONSTRAINT {q(nt['name'] + '_' + name + '_check')} "
                                       f"TO {q(nt['name'] + '_' + to + '_check')};")
            elif f"{e}.{name}" in drop or f"{source}.{name}" in drop:
                drops.append(f"ALTER TABLE {table} DROP COLUMN {q(name)};")
            else:
                problems.append(f"E0521 the field {e}.{name} is no longer in the spec, and its values would be lost: "
                                f"if it was renamed, rename {e}.{name}=<new name>; to drop it and its values, drop {e}.{name}")
        for name, c in ncols.items():
            was = came.get(name)
            if was is None:
                adds += add_column(e, nt, c, problems)
                if c["storage"] == "id":
                    keys.append(foreign_key(nt, c))
                    indexes.append(index(nt, c))
                continue
            alters_, keys_, drops_ = change_column(e, nt, was, c, rename, problems)
            alters += alters_
            keys += keys_
            drop_keys += drops_
    # the triggers that take a deleted id out of many<...> fields: those whose text changes
    # are dropped first, on the old table, and written again last
    old_fns = {en: unlink(en, refs) for en, refs in unlinks(old["tables"]).items()}
    new_fns = {en: unlink(en, refs) for en, refs in unlinks(new["tables"]).items()}
    first, last = [], []
    for en, text in old_fns.items():
        if new_fns.get(moved[en]) != text:
            fn = q(f"{snake(en)}_unlink")
            first += [f"DROP TRIGGER {fn} ON {q(olds[en]['name'])};", f"DROP FUNCTION {fn}();"]
    for en, text in new_fns.items():
        source = next((o for o, to in moved.items() if to == en), None)
        if source is None or old_fns.get(source) != text:
            last += text
    # the named indexes (unique keys, lists): those whose text changes are dropped first and
    # created again last (a dropped column has taken its own with it)
    old_keys, new_keys = key_indexes(old["tables"]), key_indexes(new["tables"])
    first = [f"DROP INDEX IF EXISTS {k.split()[2]};" for k in old_keys if k not in new_keys] + first
    last += [k for k in new_keys if k not in old_keys]
    out = first + renames + drop_keys + drops + table_drops + creates + adds + alters + keys + indexes + last
    return out, problems


def add_column(e: str, t: dict, c: dict, problems: list[str]) -> list[str]:
    table, name = q(t["name"]), q(c["name"])
    definition = column_sql(c)
    if c["optional"] or c["storage"] == "ids":
        return [f"ALTER TABLE {table} ADD COLUMN {name} {definition};"]
    value = default_sql(c)
    if value is None:
        problems.append(f"E0520 the field {e}.{c['name']} is required and has no default: the records already there "
                        f"need a value. Give it a default in the spec, or make it optional")
        return []
    # the records already there get the default; the new ones get what the app gives them
    return [f"ALTER TABLE {table} ADD COLUMN {name} {definition} DEFAULT {value};",
            f"ALTER TABLE {table} ALTER COLUMN {name} DROP DEFAULT;"]


def change_column(e: str, t: dict, was: dict, c: dict, rename: dict, problems: list[str]):
    table, name = q(t["name"]), q(c["name"])
    alters, keys, drop_keys = [], [], []
    if not same_type(was, c):
        convert = CONVERTS.get((was["storage"], c["storage"]))
        if convert:
            alters.append(f"ALTER TABLE {table} ALTER COLUMN {name} TYPE {convert} USING {name}::{convert};")
        else:
            what = lambda x: x.get("scalar") or (x.get("references") or {}).get("entity") or x["storage"]  # noqa: E731
            problems.append(f"E0522 the field {e}.{c['name']} changes from {what(was)} to {what(c)}: the values already "
                            f"there do not convert. Add a new field instead, and drop this one")
            return [], [], []
    if c["storage"] == "enum":
        moves = {v: rename[f"{e}.{c['name']}.{v}"] for v in was["values"] if f"{e}.{c['name']}.{v}" in rename}
        gone = [v for v in was["values"] if v not in c["values"] and v not in moves]
        for v in gone:
            problems.append(f"E0523 the value {v} of {e}.{c['name']} is no longer in the spec, and records may have it: "
                            f"rename {e}.{c['name']}.{v}=<another value> to move them")
        if was["values"] != c["values"] or moves:
            check = q(f"{t['name']}_{c['name']}_check")
            alters.append(f"ALTER TABLE {table} DROP CONSTRAINT {check};")
            for v, to in moves.items():
                alters.append(f"UPDATE {table} SET {name} = {lit(to)} WHERE {name} = {lit(v)};")
            alters.append(f"ALTER TABLE {table} ADD CONSTRAINT {check} CHECK ({name} IN ({', '.join(lit(v) for v in c['values'])}));")
    if was["optional"] and not c["optional"]:
        value = default_sql(c)
        if value is None:
            problems.append(f"E0520 the field {e}.{c['name']} becomes required and has no default: the records "
                            f"where it is missing need a value. Give it a default in the spec")
        else:
            alters += [f"UPDATE {table} SET {name} = {value} WHERE {name} IS NULL;",
                       f"ALTER TABLE {table} ALTER COLUMN {name} SET NOT NULL;"]
    elif c["optional"] and not was["optional"] and c["storage"] != "ids":
        alters.append(f"ALTER TABLE {table} ALTER COLUMN {name} DROP NOT NULL;")
    if c["storage"] == "id" and was["references"]["on_delete"] != c["references"]["on_delete"]:
        drop_keys.append(f"ALTER TABLE {table} DROP CONSTRAINT {q(fkey(t['name'], c['name']))};")
        keys.append(foreign_key(t, c))
    return alters, keys, drop_keys


def script(statements: list[str], title: str) -> str:
    """A migration file: its statements, one after the other, in one transaction."""
    head = [f"-- @generated by sic ({PACK}): {title}",
            "-- Written once, when the spec changed; applied in order, never edited."]
    return "\n".join(head + [""] + statements) + "\n"
