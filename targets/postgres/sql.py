"""postgres@0.1 database pack, SQL renderer: the plans of plan.py as SQL text.

For libraries that take SQL (Rust's postgres crate) and for the tests. The decisions are
in plan.py; this file only writes them down:

  Sql(ir).schema()       the DDL: one table per entity, one id sequence for all of them,
                         foreign keys with the spec's on_delete, a trigger per entity that
                         removes deleted ids from many<...> fields (ddl(tables), in pieces
                         that migrate.py reuses)
  Sql(ir).select(sel)    a read as one SELECT of the ids
  Sql(ir).page_sql(..)   a page of a page<E> query, after a record, with its LIMIT
  Sql(ir).unique(..)     a unique constraint or an invariant as one EXISTS query

Parameters travel as text (or NULL) in $1, $2..., and SQL casts them: see CAST.
"""

from __future__ import annotations

import hashlib

from plan import PACK, Model, Untranslatable, conjoin, conjuncts, snake  # noqa: F401

SCALAR_SQL = {"Text": "text", "Email": "text", "Date": "text", "Integer": "bigint",
              "Decimal": "double precision", "Boolean": "boolean", "Timestamp": "timestamptz",
              "Duration": "bigint"}
# A column's value written from text, and read as text (how the Rust store and the tests
# move values: see SqlText in the rust@0.1 runtime).
CAST_IN = {"id": "{}::text::bigint", "int": "{}::text::bigint", "float": "{}::text::double precision",
           "bool": "{}::text::boolean", "text": "{}::text", "enum": "{}::text",
           "time": "to_timestamp({}::text::bigint / 1000.0)", "ids": "{}::text::bigint[]",
           "json": "{}::text::jsonb"}
# A parameter of each kind, from its text.
CAST = {"int": "{}::text::bigint", "float": "{}::text::double precision", "text": "{}::text",
        "bool": "{}::text::boolean", "time": "to_timestamp({}::text::bigint / 1000.0)",
        "ints": "{}::text::bigint[]", "json": "{}::text::jsonb"}
# A struct field read as text (->>), then as its storage.
JSON_AS = {"text": "{}", "enum": "{}", "int": "{}::bigint", "id": "{}::bigint",
           "float": "{}::double precision", "bool": "{}::boolean",
           "time": "to_timestamp({}::bigint / 1000.0)"}


def q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def lit(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("'", "''") + "'"


# Text that ignores case (`case: insensitive`) is compared lowered by Unicode's rule, as in
# the interpreter, JavaScript and Rust: with the ICU root collation, never the database's
# LC_CTYPE (with "C", lower() lowers only ASCII). A Postgres without ICU refuses the
# query, and says so.
CI_COLLATION = "und-x-icu"


def lower(x: str) -> str:
    return f'lower(({x}) COLLATE "{CI_COLLATION}")'


def as_text(column: str, kind: str) -> str:
    if kind == "time":
        return f"(extract(epoch FROM {q(column)}) * 1000)::bigint::text"
    return f"{q(column)}::text"


# The range of Timestamp: years 1 to 9999, narrower than Postgres's. Past it, the
# cast of a text that is not a time fails with a message the stores read as invalid_input
# at the line of the expression (OUT_OF_RANGE, then the line).
OUT_OF_RANGE = "sic-out-of-range "


def in_range(t: str, at: str | None) -> str:
    mark = (OUT_OF_RANGE + (at or "")).replace("'", "''")
    return (f"(CASE WHEN {t} BETWEEN '0001-01-01T00:00:00Z'::timestamptz AND '9999-12-31T23:59:59.999Z'::timestamptz "
            f"THEN {t} ELSE ('{mark} ' || ({t})::text)::timestamptz END)")


def render(n: dict) -> str:
    """A plan node as SQL."""
    k = n["q"]
    if k == "col":
        return f"{n['row']}.{q(n['name'])}"
    if k == "sub":
        a = n["alias"]
        return f"(SELECT {a}.{q(n['name'])} FROM {q(snake(n['entity']))} {a} WHERE {a}.\"id\" = {render(n['id'])})"
    if k == "json":
        inner = render(n["of"])
        if n["as"] == "json":
            return f"({inner} -> {lit(n['name'])})"
        return JSON_AS[n["as"]].format(f"({inner} ->> {lit(n['name'])})")
    if k == "param":
        return CAST[n["kind"]].format(f"${n['i']}")
    if k == "lit":
        return lit(n["value"])
    if k == "isnull":
        return f"({render(n['of'])} IS {'NOT ' if n['not'] else ''}NULL)"
    if k == "eq":
        a, b = render(n["l"]), render(n["r"])
        if n["ci"]:
            a, b = lower(a), lower(b)
        if n["nullsafe"]:
            return f"({a} IS {'' if n['not'] else 'NOT '}DISTINCT FROM {b})"
        return f"({a} {'<>' if n['not'] else '='} {b})"
    if k == "cmp":
        a, b = render(n["l"]), render(n["r"])
        if n["text"]:
            if n["ci"]:
                a, b = lower(a), lower(b)
            return f"({a} COLLATE \"C\" {n['op']} {b} COLLATE \"C\")"
        return f"({a} {n['op']} {b})"
    if k in ("and", "or"):
        return f"({render(n['l'])} {k.upper()} {render(n['r'])})"
    if k == "not":
        return f"NOT ({render(n['of'])})"
    if k == "neg":
        return f"-({render(n['of'])})"
    if k == "case":
        return f"(CASE WHEN {render(n['if'])} THEN {render(n['then'])} ELSE {render(n['else'])} END)"
    if k == "in":
        # The cast makes a subquery one array value, not a set of rows.
        return f"({render(n['item'])} = ANY (({render(n['list'])})::bigint[]))"
    if k == "arith":
        return f"({render(n['l'])} {n['op']} {render(n['r'])})"
    if k == "shift":
        return in_range(f"({render(n['time'])} {n['op']} ({render(n['ms'])}) * interval '1 millisecond')", n.get("at"))
    if k == "since":
        return f"(extract(epoch FROM ({render(n['l'])} - {render(n['r'])})) * 1000)::bigint"
    if k == "concat":
        return f"({render(n['l'])} || {render(n['r'])})"
    if k == "size":
        fn = {"ids": "cardinality", "json": "jsonb_array_length", "text": "char_length"}[n["how"]]
        return f"{fn}({render(n['of'])})"
    if k == "dateof":
        return f"to_char({render(n['of'])} AT TIME ZONE {lit(n['tz'])}, 'YYYY-MM-DD')"
    if k == "texthas":
        a, b = render(n["l"]), render(n["r"])
        if n["ci"]:
            a, b = lower(a), lower(b)
        if n["how"] == "startsWith":
            return f"starts_with({a}, {b})"
        if n["how"] == "endsWith":
            return f"(right({a}, char_length({b})) = {b})"
        return f"(strpos({a}, {b}) > 0)"
    if k == "ms":
        return f"(({render(n['of'])}) * {n['unit']})"
    raise ValueError(f"plan node {k}")


def order_key(o: dict) -> str:
    a = render(o["expr"])
    if o["text"]:
        a = f"{lower(a)} COLLATE \"C\"" if o["ci"] else f"{a} COLLATE \"C\""
    return f"{a} {'DESC NULLS FIRST' if o['desc'] else 'ASC NULLS LAST'}"


def fkey(table: str, column: str) -> str:
    """The name of a foreign key: a refused deletion names it, and the app finds the field."""
    return f"{table}_{column}_fkey"[:63]


def column_sql(c: dict) -> str:
    """A column's definition, after its quoted name."""
    null = "" if c["optional"] else " NOT NULL"
    kind = c["storage"]
    if kind == "id":
        return f"bigint{null}"
    if kind == "ids":
        return "bigint[] NOT NULL DEFAULT '{}'"
    if kind == "enum":
        return f"text{null} CHECK ({q(c['name'])} IN ({', '.join(lit(v) for v in c['values'])}))"
    if kind == "json":
        return f"jsonb{null}"
    return SCALAR_SQL[c["scalar"]] + null


# The id of an unlinkable entity (D40): 52 random bits, within the integers JSON and
# JavaScript hold exactly, so that the ids do not tell the order the records came in.
RANDOM_ID = "(('x' || substr(md5(gen_random_uuid()::text), 1, 13))::bit(52)::bigint + 1)"


def id_default(t: dict) -> str:
    return RANDOM_ID if t.get("ids") == "random" else "nextval('sic_id')"


def create_table(t: dict) -> list[str]:
    cols = [f'  "id" bigint PRIMARY KEY DEFAULT {id_default(t)}']
    cols += [f"  {q(c['name'])} {column_sql(c)}" for c in t["columns"]]
    return [f"-- {t['at']}", f"CREATE TABLE {q(t['name'])} (", ",\n".join(cols), ");"]


def foreign_key(t: dict, c: dict) -> str:
    ref = c["references"]
    action = {"cascade": "CASCADE", "clear": "SET NULL"}.get(ref["on_delete"], "RESTRICT")
    return (f"ALTER TABLE {q(t['name'])} ADD CONSTRAINT {q(fkey(t['name'], c['name']))} FOREIGN KEY ({q(c['name'])}) "
            f"REFERENCES {q(ref['table'])} (\"id\") ON DELETE {action};")


def index(t: dict, c: dict) -> str:
    return f"CREATE INDEX ON {q(t['name'])} ({q(c['name'])});"


def key_index(t: dict, k: dict) -> str:
    """The index of a unique's fields, case-insensitive as the check compares them.
    Not unique: the spec checks its constraints at the end of the transaction, not at each
    statement, and says the error (conflict, with the rule's line)."""
    name = f"{t['name']}_{'_'.join(k['columns'])}_key"
    if len(name) > 63:  # Postgres cuts names at 63 bytes: keep them apart
        name = name[:54] + "_" + hashlib.sha1(name.encode()).hexdigest()[:8]
    cols = ", ".join(lower(q(c)) if ci else q(c) for c, ci in zip(k["columns"], k["ci"]))
    return f"CREATE INDEX {q(name)} ON {q(t['name'])} ({cols});"


def list_index(t: dict, column: str) -> str:
    """The index of a many<...> column: a read that asks which records list an id,
    and the removal of a deleted id, find them without reading the table."""
    name = f"{t['name']}_{column}_gin"
    if len(name) > 63:
        name = name[:54] + "_" + hashlib.sha1(name.encode()).hexdigest()[:8]
    return f"CREATE INDEX {q(name)} ON {q(t['name'])} USING GIN ({q(column)});"


def key_indexes(tables: list[dict]) -> list[str]:
    """The named indexes of these tables: those of the unique keys and of the lists. A
    migration compares them as text (migrate.py)."""
    return ([key_index(t, k) for t in tables for k in t.get("keys", [])]
            + [list_index(t, c) for t in tables for c in t.get("lists", [])])


def unlinks(tables: list[dict]) -> dict[str, list[tuple[str, str]]]:
    """For each entity listed by many<...> fields: the (table, field) pairs that list it."""
    out: dict[str, list[tuple[str, str]]] = {}
    for t in tables:
        for c in t["columns"]:
            if c["storage"] == "ids":
                out.setdefault(c["references"]["entity"], []).append((t["name"], c["name"]))
    return out


def unlink(target: str, refs: list[tuple[str, str]]) -> list[str]:
    fn = q(f"{snake(target)}_unlink")
    L = [f"-- A deleted {target} leaves the many<{target}> fields that list it.",
         f"CREATE FUNCTION {fn}() RETURNS trigger LANGUAGE plpgsql AS $$", "BEGIN"]
    for table, f in refs:
        L.append(f"  UPDATE {q(table)} SET {q(f)} = array_remove({q(f)}, OLD.\"id\") WHERE OLD.\"id\" = ANY({q(f)});")
    L += ["  RETURN OLD;", "END $$;",
          f"CREATE TRIGGER {fn} AFTER DELETE ON {q(snake(target))} FOR EACH ROW EXECUTE FUNCTION {fn}();"]
    return L


def ddl(tables: list[dict]) -> str:
    """The whole schema of these tables (Model.tables())."""
    L = [f"-- @generated by sic ({PACK}) from the IR. Do not edit: change the spec.",
         "-- One sequence for every id, as in the other stores: the same steps give the same ids.",
         "CREATE SEQUENCE sic_id;", ""]
    keys = [foreign_key(t, c) for t in tables for c in t["columns"] if c["storage"] == "id"]
    indexes = [index(t, c) for t in tables for c in t["columns"] if c["storage"] == "id"] + key_indexes(tables)
    for t in tables:
        L += create_table(t) + [""]
    if keys:
        L.append("-- The references, once every table exists: tables may point to each other.")
        L += keys + [""]
    L += indexes
    if indexes:
        L.append("")
    for target, refs in unlinks(tables).items():
        L += unlink(target, refs) + [""]
    return "\n".join(L)


class Sql(Model):
    def schema(self) -> str:
        return ddl(self.tables())

    def select(self, sel: dict) -> dict:
        """A read as SQL. Returns:
          sql      SELECT of the ids, with what SQL can express
          params   [{"ast", "kind"}], the app's values for $1, $2...
          rest     the conditions left to the app, as one AST (or None)
          ordered  True when the SQL already gives the order the read asks for
          where    how many conditions went to SQL, out of how many
        """
        p = self.plan(sel)
        text = f'SELECT r0."id" FROM {q(p["table"])} r0'
        if p["where"]:
            text += " WHERE " + " AND ".join(render(n) for n in p["where"])
        text += " ORDER BY " + ", ".join([order_key(o) for o in p["order"]] + ['r0."id"'])
        return {"sql": text, "params": p["params"], "rest": p["rest"], "ordered": p["ordered"],
                "where": p["counts"]}

    def plan(self, sel: dict) -> dict:
        return Model.select(self, sel)

    def page_sql(self, sel: dict, after: bool) -> dict | None:
        """A page of a page<E> query as one SELECT (Model.page): {sql, params}, or None."""
        p = self.page(sel, after)
        if p is None:
            return None
        text = f'SELECT r0."id" FROM {q(p["table"])} r0'
        if p["where"]:
            text += " WHERE " + " AND ".join(render(n) for n in p["where"])
        text += " ORDER BY " + ", ".join([order_key(o) for o in p["order"]] + ['r0."id"'])
        text += " LIMIT " + CAST["int"].format(f"${p['limit']}")
        return {"sql": text, "params": p["params"]}

    def all_ids(self, entity: str) -> str:
        return f'SELECT "id" FROM {q(snake(entity))} ORDER BY "id"'

    def unique(self, entity: str, u: dict, row: str) -> str | None:
        """EXISTS query true when two records break the constraint; None if SQL cannot say."""
        p = Model.unique(self, entity, u, row)
        if p is None:
            return None
        keys = [lower(render(k["expr"])) if k["ci"] else render(k["expr"]) for k in p["keys"]]
        text = f"SELECT 1 FROM {q(p['table'])} r0"
        if p["where"]:
            text += f" WHERE {render(p['where'])}"
        return f"SELECT EXISTS ({text} GROUP BY {', '.join(keys)} HAVING count(*) > 1)"

    def invariant(self, entity: str, ast: dict, row: str) -> str | None:
        p = Model.invariant(self, entity, ast, row)
        if p is None:
            return None
        return f"SELECT EXISTS (SELECT 1 FROM {q(p['table'])} r0 WHERE ({render(p['cond'])}) IS NOT TRUE)"
