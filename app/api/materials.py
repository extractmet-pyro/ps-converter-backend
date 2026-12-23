from fastapi import APIRouter, Request, Depends, Response
from ..dependencies import envelope, need, User
from ..domain import config as C
from ..physics import reactions, thermo
from ..services import scenarios
from ..estimation.reconciliation import reconcile_matte
from ..settings import get_settings
r = APIRouter(prefix="/api/v1", tags=["configuration"])
@r.get("/config")
def config(request: Request, u: User = Depends(need("viewer"))):
    c = C.raw(); return envelope(request, dict(plant=c["plant"], slag=c["thermo"]["slag"], limits=c["limits"], mpc=c["mpc"], presets=c["presets"]["presets"], tags=c["tags"], scenarios=scenarios.listing(), app_mode=get_settings().app_mode,
        reactions={k: dict(equation=v["eq"], role=v["role"], note=v["note"], dH_1500K_kJ=thermo.dh_rxn(v["nu"], 1500.0) if k != "R14" else None, dG0_1500K_kJ=thermo.dg0(v["nu"], 1500.0) if k != "R14" else None) for k, v in reactions.REACTIONS.items()}, thermo_sources=thermo.SOURCES))
@r.get("/materials")
def materials(request: Request, u: User = Depends(need("viewer"))): c = C.raw()["materials"]; return envelope(request, c)
@r.post("/materials/reconcile")
def reconcile(request: Request, body: dict[str, float], u: User = Depends(need("viewer"))): return envelope(request, reconcile_matte(body))
@r.get("/ellingham")
def ellingham(request: Request, u: User = Depends(need("viewer"))):
    """Standard Gibbs energy against temperature for the integrated reactions, per mole of the reaction as written."""
    ts = list(range(1373, 1674, 20)); return envelope(request, dict(T_C=[t - 273 for t in ts], dG0={k: [thermo.dg0(v["nu"], t) for t in ts] for k, v in reactions.REACTIONS.items() if v["role"] == "integrated"}, equations={k: v["eq"] for k, v in reactions.REACTIONS.items()}))
@r.get("/templates/replay.csv")
def template(u: User = Depends(need("viewer"))): return Response((C.ROOT / "data/templates/replay_template.csv").read_text(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=replay_template.csv"})
