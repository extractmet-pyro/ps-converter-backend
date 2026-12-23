from fastapi import APIRouter, Request, Depends, Query
from ..dependencies import envelope, need, User
from ..domain.schemas import TelemetryIn
from ..domain.exceptions import InvalidTransition, InvalidInput
r = APIRouter(prefix="/api/v1/batches", tags=["telemetry"])
@r.post("/{bid}/telemetry")
def ingest(bid: str, request: Request, body: TelemetryIn, u: User = Depends(need("adviser"))):
    """Shadow ingest: plant readings and reported events drive the tracker. Nothing is written back to a plant."""
    b = request.app.state.svc.get(bid, u.tenant)
    if b.mode != "SHADOW": raise InvalidTransition("NOT_SHADOW", "telemetry ingest needs a batch in SHADOW mode")
    rows = [x.model_dump() for x in body.rows]; ts = [x["time_s"] for x in rows]
    if not rows: raise InvalidInput("NO_ROWS", "no rows")
    if ts != sorted(ts) or ts[0] < b.tw.s.t - 1e-6: raise InvalidInput("OUT_OF_ORDER", "rows must be in time order and not older than the current batch clock; send late assays with sample_time_s")
    seen = {(q["time_s"], q["event"], q["mass_kg"]) for q in b.plant.rows[-200:]}; new = [x for x in rows if (x["time_s"], x["event"], x["mass_kg"]) not in seen]; b.plant.rows += new
    for x in new:
        if x["time_s"] > b.tw.s.t: b.step(x["time_s"] - b.tw.s.t)
        else: b.step(1e-3)
    return envelope(request, dict(accepted=len(new), duplicates=len(rows) - len(new), errors=b.plant.log[-10:], state=b.state()), b)
@r.get("/{bid}/trends")
def trends(bid: str, request: Request, keys: str | None = Query(None, max_length=3000), since: int = Query(0, ge=0), max_points: int = Query(1500, ge=10, le=5000), u: User = Depends(need("viewer"))):
    b = request.app.state.svc.get(bid, u.tenant)
    with b.lock:
        h = b.tw.hist; ks = [k for k in keys.split(",") if k in h] if keys else list(h); n = len(h["t_min"]); m = max(0, n - since); st = max(1, -(-m // max_points)); idx = list(range(since, n, st))
        if idx and idx[-1] != n - 1: idx.append(n - 1)
        tr = b.tr.trace; k2 = len(tr["t_min"]); s2 = max(1, k2 // 900); return envelope(request, dict(n=n, since=since, stride=st, series={k: [h[k][i] for i in idx] for k in set(ks) | {"t_min", "stage"}}, estimate={k: v[::s2] for k, v in tr.items()}, stages=b.tw.stage_log), b)
