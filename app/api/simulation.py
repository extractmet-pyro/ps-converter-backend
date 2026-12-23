from typing import Literal
from fastapi import APIRouter, Request, Depends
from ..dependencies import envelope, need, User
from ..domain.schemas import ActionIn, ScenarioIn, ScheduleIn
from ..domain.exceptions import InvalidTransition
from ..integrations.csv_replay import ReplayPlant
from ..integrations.synthetic import SyntheticPlant
from ..physics.converter import ConverterTwin
from ..services import scenarios
from ..services.batch_service import BatchRuntime
from ..services.job_service import Jobs
r = APIRouter(prefix="/api/v1", tags=["simulation"])
@r.post("/batches/{bid}/simulation/{action}")
def act(bid: str, action: Literal["start", "pause", "resume", "step", "reset", "run_to_end", "speed"], request: Request, body: ActionIn | None = None, u: User = Depends(need("operator"))):
    s = request.app.state.svc; b = s.get(bid, u.tenant); body = body or ActionIn()
    if body.speed: b.speed = body.speed
    if action in ("start", "resume"):
        if b.tw.done: raise InvalidTransition("BATCH_COMPLETE", "the batch is complete; reset it or create a new one")
        if b.failure: raise InvalidTransition("BLOCKED", b.failure["message"])
        b.status = "RUNNING"
    elif action == "pause": b.status = "PAUSED" if not b.tw.done else "COMPLETE"
    elif action == "step":
        if b.status.startswith("RUNNING"): raise InvalidTransition("RUNNING", "pause before stepping")
        b.step(min(body.minutes, 60) * 60)
    elif action == "run_to_end":
        if b.status == "RUNNING_FAST": raise InvalidTransition("RUNNING", "already running to the end")
        j = s.run_to_end(b); s.repo.log(u.tenant, u.sub, u.role, "SIM_RUN_TO_END", bid); return envelope(request, dict(job=Jobs.view(j)), b, 202)
    elif action == "reset":
        with b.lock:
            b.status = "PAUSED"; t = b.tw; o = scenarios.get(b.opts["scenario"]) if b.opts.get("scenario") in scenarios.SC else {}
            n = ConverterTwin(cfg=t.cfg, batch_id=b.id, recipe=t.recipe, start=t.t0, lining_T=o.get("lining_T"), auto=b.mode == "SIMULATION"); n.acid_ok = o.get("acid_ok", True); n.s.accretion = o.get("accretion", n.s.accretion); n.version = t.version + 1; p = b.plant
            np_ = SyntheticPlant(n, 7, p.util0, p.loss0, p.hidden, p.noise) if b.mode == "SIMULATION" else ReplayPlant(n, p.rows, p.live); np_.fault = p.fault; x = BatchRuntime(b.id, b.tenant, b.name, b.mode, n, np_); x.opts, x.speed, x.seq = b.opts, b.speed, b.seq + 1; x._alarms(); s.live[b.id] = x; b = x
    s.repo.log(u.tenant, u.sub, u.role, "SIM_" + action.upper(), bid, dict(speed=b.speed)); return envelope(request, b.state(), b)
@r.post("/scenarios")
def scenario(request: Request, body: ScenarioIn, u: User = Depends(need("operator"))):
    s = request.app.state.svc; base = s.get(body.batch_id, u.tenant) if body.batch_id else None; j = s.scenario_job(u.tenant, body.model_dump(exclude_none=True), base); return envelope(request, Jobs.view(j), None, 202)
@r.post("/schedule")
def sched(request: Request, body: ScheduleIn, u: User = Depends(need("viewer"))):
    s = request.app.state.svc; return envelope(request, s.schedule(s.get(body.batch_id, u.tenant) if body.batch_id else None, body.converters, body.gas_cap_nm3min, body.matte_ready_min))
