"""What the postgres database pack offers sic (docs/targets.md, "Il database").

sic does not know which database a project has: it reads these names, as it reads a
target pack's (sic_packs.database_pack).
"""
from __future__ import annotations

NAME = "postgres"
# the URLs the drivers take in SIC_DATABASE_URL (docs/driver.md); sic verify refuses another
URLS = ("postgres://", "postgresql://")
# ids come from a sequence: a create in a transaction that fails still takes one, and the
# interpreter that sic verify compares with numbers the same way
SEQUENCE = True
# sic migrate's module (snapshot, plan, the SQL): None for a pack that writes no migrations
MIGRATE = "migrate.py"


def notes(ir: dict) -> list[str]:
    """What sic build says about this database: the reads it cannot evaluate, which the
    app does record by record."""
    import plan

    return list(plan.Model(ir).fallbacks())
