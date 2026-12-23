"""Peirce-Smith converter digital twin API. Simulation, replay, shadow and advisory modes only; there is no actuator output."""
import uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from .api import auth, batches, health, materials, models, mpc, reports, simulation, telemetry, ws
from .dependencies import Bucket, error_body, secret
from .domain import config as C
from .domain.exceptions import TwinError
from .services.simulation_service import SimulationService
from .settings import get_settings
from .storage.repository import Repository

def create_app():
    st = get_settings(); secret()
    @asynccontextmanager
    async def life(app):
        C.raw(); app.state.svc = SimulationService(Repository(st.database_url), st); yield
        s = app.state.svc; s.stop.set(); s.th.join(5)
        for r in list(s.live.values()):
            if r.tw.version != r.saved_v: s.save(r)
    app = FastAPI(title="Peirce-Smith Converter Digital Twin", version="1.1.0", description=__doc__, lifespan=life); bucket = Bucket(st.rate_per_s, st.rate_burst)
    app.add_middleware(GZipMiddleware, minimum_size=2000)
    @app.middleware("http")
    async def guard(request: Request, call_next):
        request.state.rid = str(uuid.uuid4()); path = request.url.path
        if path.startswith("/api/"):
            k = request.headers.get("authorization", "")[-32:] or (request.client.host if request.client else "?"); n = 4.0 if path.endswith(("/mpc/jobs", "/scenarios", "/schedule", "/session")) else 1.0
            if not bucket.take(k, n): return error_body(request, 429, "RATE_LIMIT", "too many requests; slow down")
            if int(request.headers.get("content-length") or 0) > st.max_upload_mb * 1_048_576: return error_body(request, 413, "PAYLOAD_TOO_LARGE", f"limit is {st.max_upload_mb} MB")
        r = await call_next(request); r.headers["X-Request-ID"] = request.state.rid; r.headers["X-Content-Type-Options"] = "nosniff"; r.headers["Referrer-Policy"] = "no-referrer"; r.headers["Cache-Control"] = "no-store"
        return r
    app.add_middleware(CORSMiddleware, allow_origins=st.origins, allow_credentials=False, allow_methods=["GET", "POST", "DELETE"], allow_headers=["Authorization", "Content-Type"], expose_headers=["X-Request-ID", "Content-Disposition"], max_age=600)
    @app.exception_handler(TwinError)
    async def _t(request, e): return error_body(request, e.status, e.reason, e.message, e.detail)
    @app.exception_handler(RequestValidationError)
    async def _v(request, e): return error_body(request, 422, "SCHEMA", "request does not match the schema", dict(errors=[dict(loc=list(map(str, x["loc"])), msg=x["msg"]) for x in e.errors()][:20]))
    @app.exception_handler(StarletteHTTPException)
    async def _h(request, e): return error_body(request, e.status_code, "HTTP_" + str(e.status_code), str(e.detail))
    @app.exception_handler(Exception)
    async def _x(request, e): return error_body(request, 500, "INTERNAL", "unexpected error; quote the request id")
    for m in (health, auth, materials, batches, simulation, telemetry, mpc, reports, models, ws): app.include_router(m.r)
    @app.get("/", include_in_schema=False)
    def root(): return dict(service="ps-converter-backend", docs="/docs", ready="/health/ready", synthetic=True)
    return app
app = create_app()
