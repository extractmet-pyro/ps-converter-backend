"""Ordered, idempotent migrations. Run by the app at start-up or manually:  python -m app.storage.migrations"""
from datetime import datetime, timezone
from sqlalchemy import create_engine, inspect, select, insert, text
from . import models as m
def _v1(c): m.md.create_all(c)
def _v2(c):
    if "ix_events_type" not in {i["name"] for i in inspect(c).get_indexes("events")}: c.execute(text("CREATE INDEX ix_events_type ON events (type)"))
MIGRATIONS = {1: _v1, 2: _v2}
def migrate(engine):
    m.schema_version.create(engine, checkfirst=True); done = []
    with engine.begin() as c:
        have = {r[0] for r in c.execute(select(m.schema_version.c.version))}
        for v, fn in sorted(MIGRATIONS.items()):
            if v not in have: fn(c); c.execute(insert(m.schema_version).values(version=v, applied_utc=datetime.now(timezone.utc).isoformat())); done.append(v)
    return done
if __name__ == "__main__":
    from ..settings import get_settings
    from .repository import make_engine
    print("applied:", migrate(make_engine(get_settings().database_url)) or "nothing to do")
