import json
from fastapi import APIRouter, Request, Depends
from ..dependencies import envelope, need, User
from ..domain import config as C
from ..ml import registry
r = APIRouter(prefix="/api/v1", tags=["models"])
@r.get("/models")
def models(request: Request, u: User = Depends(need("viewer"))):
    d = C.ROOT / "data/demo"; f = lambda n: json.loads((d / n).read_text()) if (d / n).exists() else None; reg = registry.load_registry()
    for k, v in reg.items(): v["hash_ok"] = registry.digest(registry.DIR / v["file"]) == v["sha256"]
    art = registry.load("uptake_hybrid") if "uptake_hybrid" in reg else {}
    return envelope(request, dict(registry=reg, importance=art.get("importance"), conformal_q=art.get("conformal_q"), evaluation=f("evaluation.json"), calibration=f("calibration.json"), mpc_benchmark=f("mpc_benchmark.json"), literature=f("literature_benchmark.json"), upload="disabled: artifacts are installed with the release and checked by SHA-256"))
