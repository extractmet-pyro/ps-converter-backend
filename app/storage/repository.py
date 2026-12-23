import hashlib, json, zlib
from datetime import datetime, timezone
from sqlalchemy import create_engine, select, delete, update, func
from sqlalchemy.pool import StaticPool
from . import models as m
from ..domain.exceptions import NotFound

def now(): return datetime.now(timezone.utc).isoformat(timespec="milliseconds")
def make_engine(url):
    if url.startswith("postgres://"): url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"): url = "postgresql+psycopg://" + url[len("postgresql://"):]
    if url.startswith("sqlite"):
        kw = dict(connect_args={"check_same_thread": False})
        if ":memory:" in url or url == "sqlite://": kw["poolclass"] = StaticPool
        return create_engine(url, **kw)
    return create_engine(url, pool_pre_ping=True, pool_size=5)

class Repository:
    def __init__(self, url):
        self.engine = make_engine(url); from .migrations import migrate; migrate(self.engine)
    def ping(self):
        with self.engine.connect() as c: c.execute(select(1)); return True
    # batches and checkpoints are written in one transaction so a restart never sees half a state
    def save(self, meta, blob_obj, new_events):
        raw = zlib.compress(json.dumps(blob_obj, separators=(",", ":")).encode(), 5); h = hashlib.sha256(raw).hexdigest(); b = m.batches; k = m.checkpoints
        with self.engine.begin() as c:
            row = dict(name=meta["name"], tenant=meta["tenant"], mode=meta["mode"], updated_utc=now(), status=meta["status"], stage=meta["stage"], version=meta["version"], config_hash=meta["config_hash"], model_version=meta["model_version"])
            if c.execute(update(b).where(b.c.id == meta["id"]).values(**row)).rowcount == 0: c.execute(b.insert().values(id=meta["id"], created_utc=now(), **row))
            v = dict(version=meta["version"], saved_utc=now(), sha256=h, blob=raw)
            if c.execute(update(k).where(k.c.batch_id == meta["id"]).values(**v)).rowcount == 0: c.execute(k.insert().values(batch_id=meta["id"], **v))
            have = c.execute(select(func.max(m.events.c.seq)).where(m.events.c.batch_id == meta["id"])).scalar() or 0
            rows = [dict(batch_id=meta["id"], seq=e["seq"], type=e["type"], t_s=e["t"], user=e["user"], body=json.dumps(e)) for e in new_events if e["seq"] > have]
            if rows: c.execute(m.events.insert(), rows)
    def load(self, bid):
        with self.engine.connect() as c:
            r = c.execute(select(m.checkpoints).where(m.checkpoints.c.batch_id == bid)).mappings().first(); b = c.execute(select(m.batches).where(m.batches.c.id == bid)).mappings().first()
        if not r: raise NotFound("BATCH_NOT_FOUND", "no such batch")
        if hashlib.sha256(r["blob"]).hexdigest() != r["sha256"]: raise NotFound("CHECKPOINT_CORRUPT", "stored checkpoint failed its hash check")
        return dict(b), json.loads(zlib.decompress(r["blob"]))
    def tenant_of(self, bid):
        with self.engine.connect() as c: return c.execute(select(m.batches.c.tenant).where(m.batches.c.id == bid)).scalar()
    def list(self, tenant):
        with self.engine.connect() as c: return [dict(r) for r in c.execute(select(m.batches).where(m.batches.c.tenant == tenant).order_by(m.batches.c.created_utc.desc())).mappings()]
    def delete(self, bid):
        with self.engine.begin() as c:
            for t, col in ((m.checkpoints, "batch_id"), (m.events, "batch_id"), (m.recommendations, "batch_id"), (m.batches, "id")): c.execute(delete(t).where(t.c[col] == bid))
    def save_rec(self, rec, bid, tenant):
        with self.engine.begin() as c: c.execute(m.recommendations.insert().values(id=rec["id"], batch_id=bid, tenant=tenant, created_utc=now(), status=rec["status"], body=json.dumps(rec), review="PENDING"))
    def review(self, rid, bid, decision, reason, user):
        t = m.recommendations
        with self.engine.begin() as c:
            r = c.execute(select(t).where(t.c.id == rid, t.c.batch_id == bid)).mappings().first()
            if not r: raise NotFound("RECOMMENDATION_NOT_FOUND", "no such recommendation")
            c.execute(update(t).where(t.c.id == rid).values(review=decision, review_reason=reason, review_user=user, review_utc=now()))
        return dict(id=rid, review=decision, reason=reason, user=user)
    def recs(self, bid, n=40):
        t = m.recommendations
        with self.engine.connect() as c: return [dict(id=r["id"], created_utc=r["created_utc"], status=r["status"], review=r["review"], review_reason=r["review_reason"], review_user=r["review_user"], body=json.loads(r["body"])) for r in c.execute(select(t).where(t.c.batch_id == bid).order_by(t.c.created_utc.desc()).limit(n)).mappings()]
    def log(self, tenant, user, role, action, target="", detail=None):
        with self.engine.begin() as c: c.execute(m.audit.insert().values(utc=now(), tenant=tenant, user=user, role=role, action=action, target=target, detail=json.dumps(detail or {}, default=str)[:4000]))
    def audit(self, tenant, limit=100, offset=0):
        with self.engine.connect() as c: return [dict(r) for r in c.execute(select(m.audit).where(m.audit.c.tenant == tenant).order_by(m.audit.c.id.desc()).limit(limit).offset(offset)).mappings()]
