from typing import Literal
from fastapi import APIRouter, Request, Depends, Query, Response
from ..dependencies import envelope, need, User
from ..domain.schemas import CostIn
from ..services import report_service as R
from ..services.flowsheet import build
r = APIRouter(prefix="/api/v1", tags=["reports"])
@r.get("/batches/{bid}/report")
def report(bid: str, request: Request, format: Literal["json", "csv", "xlsx", "html"] = "json", u: User = Depends(need("viewer"))):
    b = request.app.state.svc.get(bid, u.tenant); m = dict(batch_id=b.id, name=b.name, mode=b.mode, status=b.status, user=u.sub)
    with b.lock:
        if format == "json": return envelope(request, R.report(b.tw, m), b)
        if format == "csv": c, t = R.to_csv(b.tw), "text/csv"
        elif format == "xlsx": c, t = R.to_xlsx(b.tw, m), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else: c, t = R.to_html(b.tw, m), "text/html; charset=utf-8"
    return Response(c, media_type=t, headers={"Content-Disposition": f"{'inline' if format == 'html' else 'attachment'}; filename=PS_batch_{b.id}.{format}"})
@r.post("/batches/{bid}/cost")
def cost(bid: str, request: Request, body: CostIn, u: User = Depends(need("viewer"))): b = request.app.state.svc.get(bid, u.tenant); return envelope(request, dict(R.cost(b.tw, body.rates), currency=body.currency, date=body.date, basis="user-supplied unit rates x batch quantities"), b)
@r.get("/batches/{bid}/flowsheet")
def flowsheet(bid: str, request: Request, u: User = Depends(need("viewer"))): b = request.app.state.svc.get(bid, u.tenant); return envelope(request, build(b.tw), b)
@r.get("/audit")
def audit(request: Request, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), u: User = Depends(need("viewer"))): return envelope(request, request.app.state.svc.repo.audit(u.tenant, limit, offset))
