import uuid
from fastapi import APIRouter, Request, Depends
from ..dependencies import issue, envelope, current_user, ROLES, User
from ..domain.schemas import SessionReq
from ..domain.exceptions import Forbidden
from ..settings import get_settings
r = APIRouter(prefix="/api/v1/auth", tags=["auth"])
@r.post("/session")
def session(request: Request, body: SessionReq):
    """Isolated anonymous sandbox (demo mode only). Each session is its own tenant."""
    st = get_settings()
    if st.app_mode != "demo": raise Forbidden("SANDBOX_DISABLED", "sandbox sessions are available in demo mode only")
    if ROLES.index(body.role) > ROLES.index(st.demo_max_role): raise Forbidden("ROLE_LIMIT", f"sandbox roles stop at '{st.demo_max_role}'")
    t = "t-" + uuid.uuid4().hex[:12]; u = f"{body.name[:20] or 'demo'}-{t[-4:]}"; request.app.state.svc.repo.log(t, u, body.role, "SESSION_START")
    return envelope(request, dict(token=issue(u, t, body.role), role=body.role, user=u, tenant=t, ttl_min=st.jwt_ttl_min))
@r.post("/role")
def role(request: Request, body: SessionReq, u: User = Depends(current_user)):
    """Demo only: re-issue the sandbox token at another role, same tenant, to show role gating."""
    if get_settings().app_mode != "demo" or ROLES.index(body.role) > ROLES.index(get_settings().demo_max_role): raise Forbidden("ROLE_LIMIT", "role change is not available")
    request.app.state.svc.repo.log(u.tenant, u.sub, body.role, "ROLE_CHANGE", detail=dict(old=u.role)); return envelope(request, dict(token=issue(u.sub, u.tenant, body.role), role=body.role, user=u.sub, tenant=u.tenant))
@r.get("/me")
def me(request: Request, u: User = Depends(current_user)): return envelope(request, dict(user=u.sub, role=u.role, tenant=u.tenant))
