"""Auth, roles, rate limiting, response envelope."""
import math, secrets, threading, time, uuid
from datetime import datetime, timezone
import jwt
from fastapi import Depends, Header, Request
from fastapi.responses import JSONResponse
from .settings import get_settings
from .domain.exceptions import TwinError, Forbidden

ROLES = ["viewer", "operator", "adviser", "engineer", "admin"]
_EPHEMERAL = secrets.token_hex(32)
def secret():
    s = get_settings()
    if s.jwt_secret: return s.jwt_secret
    if s.app_mode != "demo": raise RuntimeError("JWT_SECRET must be set outside demo mode")
    return _EPHEMERAL

class Unauthorized(TwinError): status = 401
class TooMany(TwinError): status = 429

class User:
    def __init__(self, sub, tenant, role): self.sub, self.tenant, self.role = sub, tenant, role
    def need(self, role):
        if ROLES.index(self.role) < ROLES.index(role): raise Forbidden("ROLE_REQUIRED", f"this action needs the '{role}' role; you are '{self.role}'")
def issue(sub, tenant, role):
    st = get_settings(); now = int(time.time()); return jwt.encode(dict(sub=sub, tenant=tenant, role=role, iat=now, exp=now + st.jwt_ttl_min * 60, iss="ps-twin"), secret(), algorithm="HS256")
_jwks = None
def decode(token) -> User:
    global _jwks; st = get_settings()
    try:
        if st.oidc_jwks_url:                                         # enterprise identity provider: RS256/ES256 with audience and issuer checks
            _jwks = _jwks or jwt.PyJWKClient(st.oidc_jwks_url); c = jwt.decode(token, _jwks.get_signing_key_from_jwt(token).key, algorithms=["RS256", "ES256"], audience=st.oidc_audience, issuer=st.oidc_issuer)
        else: c = jwt.decode(token, secret(), algorithms=["HS256"], issuer="ps-twin")
        if c.get("role") not in ROLES or not c.get("tenant"): raise Unauthorized("BAD_TOKEN", "token lacks a valid role or tenant")
        return User(c["sub"], c["tenant"], c["role"])
    except TwinError: raise
    except Exception: raise Unauthorized("BAD_TOKEN", "invalid or expired token")
def current_user(request: Request, authorization: str | None = Header(None)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "): raise Unauthorized("AUTH_REQUIRED", "send a bearer token; POST /api/v1/auth/session issues a sandbox token in demo mode")
    u = decode(authorization[7:].strip()); request.state.user = u; return u
def need(role):
    def f(u: User = Depends(current_user)): u.need(role); return u
    return f

class Bucket:
    def __init__(self, rate, burst): self.r, self.b, self.d, self.l = rate, burst, {}, threading.Lock()
    def take(self, k, n=1.0):
        now = time.monotonic()
        with self.l:
            v, t = self.d.get(k, (self.b, now)); v = min(self.b, v + (now - t) * self.r)
            if v < n: self.d[k] = (v, now); return False
            self.d[k] = (v - n, now)
            if len(self.d) > 5000: self.d = {a: x for a, x in self.d.items() if now - x[1] < 600}
            return True

def clean(o, nd=6):
    """JSON-safe copy: NaN/Infinity become null, floats keep 6 significant digits, numpy scalars become Python numbers."""
    if isinstance(o, float): return float(f"{o:.{nd}g}") if math.isfinite(o) else None
    if o is None or isinstance(o, (str, int, bool)): return o
    if isinstance(o, dict): return {str(k): clean(v, nd) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [clean(v, nd) for v in o]
    if hasattr(o, "item"): return clean(o.item(), nd)
    return str(o)
def envelope(request, data, rt=None, status=200, quality="SYNTHETIC"):
    from .domain import config as C
    from .physics.converter import ConverterTwin
    b = dict(request_id=getattr(request.state, "rid", None) or str(uuid.uuid4()), batch_id=rt.id if rt else None, timestamp_utc=datetime.now(timezone.utc).isoformat(timespec="milliseconds"), state_version=rt.tw.version if rt else None, mode=rt.mode if rt else None, synthetic=True,
             data_quality=quality, units="SI unless the field name states otherwise", model_version=ConverterTwin.MODEL_VERSION, config_version=C.config_hash(rt.tw.cfg) if rt else None, data=clean(data))
    return JSONResponse(b, status_code=status)
def error_body(request, status, code, message, detail=None): return JSONResponse(dict(request_id=getattr(request.state, "rid", None), error=dict(code=code, message=message, detail=clean(detail or {}))), status_code=status)
