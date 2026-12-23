from fastapi import APIRouter, Request
from ..dependencies import envelope, error_body
r = APIRouter(tags=["health"])
@r.get("/health/live")
def live(): return dict(status="ok")
@r.get("/health/ready")
def ready(request: Request):
    s = request.app.state.svc
    try: s.repo.ping()
    except Exception: return error_body(request, 503, "DATABASE_UNAVAILABLE", "database is not reachable")
    if not s.th.is_alive(): return error_body(request, 503, "TICKER_STOPPED", "simulation ticker is not running")
    return dict(status="ready", database="ok", ticker="ok", live_batches=len(s.live))
