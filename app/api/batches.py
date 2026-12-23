from fastapi import APIRouter, Request, Depends, Query
from ..dependencies import envelope, need, User
from ..domain.schemas import BatchIn, EventIn
from ..domain.exceptions import VersionConflict, InvalidInput, InvalidTransition
from ..physics.converter import BLOW
r = APIRouter(prefix="/api/v1/batches", tags=["batches"])
def svc(q): return q.app.state.svc
@r.get("")
def listing(request: Request, u: User = Depends(need("viewer"))): return envelope(request, svc(request).repo.list(u.tenant))
@r.post("")
def create(request: Request, body: BatchIn, u: User = Depends(need("operator"))):
    if body.overrides or body.materials or body.policy: u.need("engineer")
    s = svc(request); d = body.model_dump(exclude_none=True); b = s.create(u.tenant, d); s.repo.log(u.tenant, u.sub, u.role, "BATCH_CREATE", b.id, dict(scenario=d.get("scenario"), preset=d.get("preset"), overrides=d.get("overrides"), mode=b.mode)); return envelope(request, b.state(), b, 201)
@r.delete("/{bid}")
def delete(bid: str, request: Request, u: User = Depends(need("operator"))): svc(request).delete(bid, u.tenant); svc(request).repo.log(u.tenant, u.sub, u.role, "BATCH_DELETE", bid); return envelope(request, dict(deleted=bid))
@r.get("/{bid}/state")
def state(bid: str, request: Request, u: User = Depends(need("viewer"))): b = svc(request).get(bid, u.tenant); return envelope(request, b.state(), b)
@r.get("/{bid}/balances")
def balances(bid: str, request: Request, u: User = Depends(need("viewer"))): b = svc(request).get(bid, u.tenant); return envelope(request, b.balances(), b)
@r.get("/{bid}/events")
def events(bid: str, request: Request, limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0), u: User = Depends(need("viewer"))): b = svc(request).get(bid, u.tenant); ev = b.tw.events[::-1]; return envelope(request, dict(total=len(ev), items=ev[offset:offset + limit]), b)
@r.post("/{bid}/events")
def event(bid: str, request: Request, body: EventIn, u: User = Depends(need("operator"))):
    """Validated simulation event. It changes the simulated vessel only; there is no actuator path."""
    b = svc(request).get(bid, u.tenant); e = body; res = None
    with b.lock:
        t = b.tw
        if e.idempotency_key and e.idempotency_key in t.keys: return envelope(request, dict(event=t.events[t.keys[e.idempotency_key] - 1], duplicate=True, state_version=t.version), b)
        if e.expected_version is not None and e.expected_version != t.version: raise VersionConflict("VERSION_CONFLICT", f"state is at version {t.version}, request expected {e.expected_version}", current=t.version)
        kw = dict(key=e.idempotency_key, user=u.sub, source="operator"); k = e.event_type
        def req(*names):
            for n in names:
                if getattr(e, n) is None: raise InvalidInput("MISSING_FIELD", f"{k} needs {n}")
        if t.auto and k not in ("SET_AUTO", "SET_PERMISSIVE", "SET_CONTROLS", "TUYERE_PUNCH", "SET_TUYERES", "FLUX_CHARGE", "COOLANT_CHARGE"): raise InvalidTransition("RECIPE_IN_CONTROL", "the recipe sequencer is active; switch it off (SET_AUTO false) to issue stage events by hand")
        if k == "MATTE_CHARGE":
            req("mass_kg"); a = e.assay_mass_fraction; res = t.charge_matte(e.mass_kg, e.temperature_K, {x: 100 * v for x, v in a.items()} if a else None, e.material or "matte_demo", **kw)
        elif k in ("FLUX_CHARGE", "COOLANT_CHARGE"): req("mass_kg", "material"); res = t.add_solid(e.mass_kg, e.material, **kw)
        elif k in ("START_SLAG_BLOW", "START_COPPER_BLOW"): req("flow_nm3min", "o2_fraction"); res = t.start_blow("slag" if "SLAG" in k else "copper", e.flow_nm3min, e.o2_fraction, **kw)
        elif k == "STOP_BLOW": res = t.stop_blow("HOLD" if t.stage == "SLAG_BLOW" else "ENDPOINT_HOLD", e.reason or "operator", **kw)
        elif k == "INTERRUPT": res = t.stop_blow("INTERRUPTED", e.reason or "operator", **kw)
        elif k == "SKIM": req("fraction"); res = t.skim(e.fraction, **kw)
        elif k == "HOLD": t._goto("HOLD"); res = t._event("HOLD", {}, t._mini(), e.idempotency_key, u.sub, "operator")
        elif k == "TAP": req("fraction"); res = t.tap(e.fraction, **kw)
        elif k == "SET_CONTROLS":
            if t.stage not in BLOW: raise InvalidTransition("NOT_BLOWING", "controls apply only during a blow")
            res = t.set_controls(e.flow_nm3min, e.o2_fraction, e.flux_kgmin, e.coolant_kgmin, user=u.sub, source="operator"); t.policy = "manual" if (e.flux_kgmin is not None or e.coolant_kgmin is not None) else t.policy
        elif k == "TUYERE_PUNCH": res = t.punch(u.sub, "operator")
        elif k == "SET_TUYERES":
            req("count")
            if not 1 <= e.count <= t.P["geo"].n_tuy: raise InvalidInput("BAD_COUNT", "available tuyeres must be between 1 and the installed count")
            t.s.n_tuy = b.tr.m.s.n_tuy = e.count; res = t._event("TUYERES_AVAILABLE", dict(count=e.count), t._mini(), None, u.sub, "operator")
        elif k == "SET_PERMISSIVE":
            req("permissive", "value")
            if e.permissive == "acid_plant": t.acid_ok = e.value
            elif e.permissive == "hood": b.hood_ok = e.value
            else: b.interlocks_ok = e.value
            if b.failure and b.failure["reason"] == "ACID_PLANT_PERMISSIVE" and t.acid_ok: b.failure = None; b.status = "PAUSED"
            res = t._event("PERMISSIVE", dict(name=e.permissive, value=e.value), t._mini(), None, u.sub, "operator")
        elif k == "SET_AUTO":
            req("value"); t.auto = e.value; t.policy = "fixed" if e.value else "manual"; res = t._event("SEQUENCER", dict(auto=e.value), t._mini(), None, u.sub, "operator")
        t._record(t.last if t.stage in BLOW and t.last and t.last.get("T") else None); b.seq += 1; b._alarms()
    svc(request).repo.log(u.tenant, u.sub, u.role, "EVENT_" + k, bid, body.model_dump(exclude_none=True)); return envelope(request, dict(event=res, duplicate=False, state=b.state()), b)
@r.post("/{bid}/alarms/{code}/ack")
def ack(bid: str, code: str, request: Request, u: User = Depends(need("operator"))):
    """Acknowledging silences the banner only; the condition stays until the process clears it."""
    b = svc(request).get(bid, u.tenant)
    if code not in b.alarms: raise InvalidInput("NO_SUCH_ALARM", "alarm is not active")
    b.acks.add(code); b._alarms(); svc(request).repo.log(u.tenant, u.sub, u.role, "ALARM_ACK", bid, dict(code=code)); return envelope(request, list(b.alarms.values()), b)
