"""sic migrate: the migrations of a project's database (docs/migrations.md).

migrations/ holds, versioned with the spec, one SQL file for each change of the schema
(0001_init.sql, 0002_<name>.sql, ...) and schema.json, the schema after the last one.
sic migrate compares the schema the spec asks for with schema.json and writes the next
file; the database pack writes its SQL (postgres: targets/postgres/migrate.py). What the
change of the spec does not say, a rename or a drop, comes from the command line:

  sic migrate <project> --name notes                         a new migration
  sic migrate <project> --name rename --rename Item.title=name
  sic migrate <project> --name cleanup --drop Item.notes --drop Tag
  sic migrate <project> --check                              exit 1 if one is due

The builds carry the migrations to an established runner (drizzle-orm's migrator,
refinery), which the generated server calls at start, outside development mode.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

FOLDER = "migrations"
SNAPSHOT = "schema.json"


class MigrateError(SystemExit):
    pass


def database_pack(project: Path, ir: dict):
    """The database pack's migrate module, from the folder the manifest's database pack is
    found in (sic_packs.database)."""
    import sic_packs

    db = sic_packs.database_pack(project, ir)
    if db is None:
        return None
    if not getattr(db, "MIGRATE", None):
        raise MigrateError(f"sic migrate: the database pack {db.NAME} writes no migrations (its pack.py has no MIGRATE)")
    if not sic_packs.targets(project, ir):
        raise MigrateError("project.yaml: no target pack names the database's tables")
    spec = importlib.util.spec_from_file_location(f"sic_{db.NAME}_migrate", db.FOLDER / db.MIGRATE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def files(project: Path) -> list[Path]:
    folder = project / FOLDER
    return sorted(p for p in folder.glob("*.sql") if re.match(r"^\d{4}_[a-z0-9_]+\.sql$", p.name)) if folder.is_dir() else []


def read(project: Path | None) -> list[tuple[str, str]]:
    """The migrations, in order: (stem, SQL). For the builds."""
    return [(p.stem, p.read_text(encoding="utf-8")) for p in files(project)] if project is not None else []


def stale(project: Path, ir: dict) -> str | None:
    """A warning when the project has migrations and the spec's schema is not the last
    one's: before deploying, sic migrate."""
    snap = project / FOLDER / SNAPSHOT
    if not snap.exists():
        return None
    m = database_pack(project, ir)
    if m is None or same(json.loads(snap.read_text(encoding="utf-8")), m.snapshot(ir)):
        return None
    last = files(project)[-1].name if files(project) else SNAPSHOT
    return (f"{FOLDER}/{last}: warning: W0524 the database's schema has changed since this migration: "
            f"sic migrate writes the next one (the builds apply only those in {FOLDER}/)")


def same(a, b) -> bool:
    """Two schemas are the same if they differ only in where the spec declares things
    (`at`: a line of prose added above an entity moves it, not the table)."""
    def bare(v):
        if isinstance(v, dict):
            return {k: bare(x) for k, x in v.items() if k != "at"}
        if isinstance(v, list):
            return [bare(x) for x in v]
        return v
    return bare(a) == bare(b)


def parse(decisions: list[str], drops: list[str]) -> dict:
    rename = {}
    for d in decisions:
        if "=" not in d:
            raise MigrateError(f"--rename {d}: Entity=New, Entity.field=new or Entity.field.value=new")
        k, v = d.split("=", 1)
        rename[k.strip()] = v.strip()
    return {"rename": rename, "drop": set(drops)}


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return s[:40] or "change"


def run(project: Path, name: str | None, renames: list[str], drops: list[str], check: bool, out=print) -> int:
    import sic

    a, ir = sic.load(project)
    if ir is None:
        import validate_spec

        validate_spec.print_report(a)
        return 1
    m = database_pack(project, ir)
    if m is None:
        out("sic migrate: the project has no database (targets: database: in project.yaml)")
        return 1
    folder = project / FOLDER
    now = m.snapshot(ir)
    existing = files(project)
    snap = folder / SNAPSHOT
    if existing and not snap.exists():
        out(f"{FOLDER}/: error: E0524 there are migrations but no {SNAPSHOT}, the schema after the last one")
        return 1
    if snap.exists() and same(json.loads(snap.read_text(encoding="utf-8")), now):
        out(f"{FOLDER}/: the schema is the one of {existing[-1].name if existing else SNAPSHOT}: nothing to migrate")
        return 0
    if check:
        out(stale(project, ir) or f"{FOLDER}/: warning: W0524 no migrations yet: sic migrate writes the first")
        return 1
    number = int(existing[-1].name[:4]) + 1 if existing else 1
    path = folder / f"{number:04d}_{slug(name or ('init' if number == 1 else 'change'))}.sql"
    if not snap.exists():
        sql = m.script(m.ddl_statements(now["tables"]), "the schema of the spec, from nothing")
    else:
        statements, problems = m.migration(json.loads(snap.read_text(encoding="utf-8")), now, parse(renames, drops))
        if problems:
            for p in problems:
                code, _, message = p.partition(" ")
                out(f"{FOLDER}/{path.name}: error: {code} {message}")
            out(f"{len(problems)} error(s): no migration written")
            return 1
        sql = m.script(statements, name or "a change of the spec")
    folder.mkdir(exist_ok=True)
    path.write_text(sql, encoding="utf-8")
    snap.write_text(json.dumps(now, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    out(f"{path.relative_to(project)} written; {FOLDER}/{SNAPSHOT} is the schema after it")
    return 0
