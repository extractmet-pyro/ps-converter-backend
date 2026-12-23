from fastapi import APIRouter, Request, Depends
from ..dependencies import envelope, need, User
from ..domain.schemas import MpcIn, ReviewIn
from ..services.job_service import Jobs
r = APIRouter(prefix="/api/v1", tags=["advice"])
@r.post("/batches/{bid}/mpc/jobs")
def start(bid: str, request: Request, body: MpcIn | None = None, u: User = Depends(need("operator"))):
    s = request.app.state.svc; b = s.get(bid, u.tenant); body = body or MpcIn(); j = s.mpc_job(b, body.use_hybrid, body.deadline_s, body.T_ref_C + 273.15 if body.T_ref_C else None); s.repo.log(u.tenant, u.sub, u.role, "MPC_REQUEST", bid); return envelope(request, Jobs.view(j), b, 202)
@r.get("/jobs/{jid}")
def job(jid: str, request: Request, u: User = Depends(need("viewer"))): return envelope(request, Jobs.view(request.app.state.svc.jobs.get(jid, u.tenant)))
@r.delete("/jobs/{jid}")
def cancel(jid: str, request: Request, u: User = Depends(need("operator"))): return envelope(request, Jobs.view(request.app.state.svc.jobs.cancel(jid, u.tenant)))
@r.get("/batches/{bid}/recommendations")
def recs(bid: str, request: Request, u: User = Depends(need("viewer"))): s = request.app.state.svc; b = s.get(bid, u.tenant); return envelope(request, s.repo.recs(bid), b)
@r.post("/batches/{bid}/recommendations/{rid}/review")
def review(bid: str, rid: str, request: Request, body: ReviewIn, u: User = Depends(need("adviser"))):
    """Records the decision only. Accepting never moves a control, in the simulator or anywhere else."""
    s = request.app.state.svc; b = s.get(bid, u.tenant); x = s.repo.review(rid, bid, body.decision, body.reason, u.sub); s.repo.log(u.tenant, u.sub, u.role, "RECOMMENDATION_" + body.decision, rid, dict(reason=body.reason)); return envelope(request, x, b)
