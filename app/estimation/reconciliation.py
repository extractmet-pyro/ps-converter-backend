"""Assay-to-species reconciliation: weighted non-negative least squares with documented tolerances; never silent."""
import numpy as np
from scipy.optimize import nnls
from ..physics.species import FORMULA, ATOMIC, MW
from ..domain.exceptions import InvalidInput

MATTE_SPECIES = ["Cu2S", "FeS", "Fe3O4", "SiO2"]
ELS = ["Cu", "Fe", "S", "O", "Si"]
COMPOUNDS = {"Cu2S", "FeS", "FeO", "Fe3O4", "SiO2", "CaO", "MgO", "Al2O3", "Cu2O"}

def _wt(sp, e): return FORMULA[sp].get(e, 0) * ATOMIC[e] / MW[sp]

def reconcile_matte(assay_pct: dict, sigma_pct: float = 0.5, z_max: float = 3.0):
    """Elemental matte assay (wt%) -> species mass fractions [Cu2S, FeS, Fe3O4, SiO2] summing to 1.

    Oxygen, when not assayed, is inferred from the sulfur deficit as matte magnetite. Returns fit, per-element adjustment and z-scores.
    """
    keys = set(assay_pct)
    if keys & (COMPOUNDS - {"SiO2"}):
        raise InvalidInput("MIXED_ASSAY_BASIS", "supply either elemental or compound assays for matte, not both")
    unknown = keys - set(ELS) - {"SiO2"}
    if unknown: raise InvalidInput("UNSUPPORTED_ELEMENT", f"no model for {sorted(unknown)}; trace elements need plant partition data")
    for e in ("Cu", "Fe", "S"):
        if e not in assay_pct: raise InvalidInput("MISSING_ASSAY", f"matte assay needs {e}")
    for k, v in assay_pct.items():
        if not (isinstance(v, (int, float)) and 0 <= v <= 100): raise InvalidInput("BAD_ASSAY", f"{k} = {v} wt% is not a valid assay")
    a = dict(assay_pct)
    if "SiO2" in a: a["Si"] = a.pop("SiO2") * ATOMIC["Si"] / MW["SiO2"]
    tot = sum(a.values())
    if not 90 <= tot <= 101.5: raise InvalidInput("ASSAY_CLOSURE", f"assay sums to {tot:.1f} wt%; accepted range is 90-101.5")
    rows, rhs, names = [], [], []
    for e in ELS:
        if e in a:
            rows.append([_wt(sp, e) * 100 / sigma_pct for sp in MATTE_SPECIES]); rhs.append(a[e] / sigma_pct); names.append(e)
    if "Si" not in a: rows.append([0, 0, 0, 1e4]); rhs.append(0.0)
    rows.append([1e4] * 4); rhs.append(1e4)
    x, _ = nnls(np.array(rows, float), np.array(rhs, float)); x = x / x.sum()
    adj = {e: float(100 * sum(x[i] * _wt(sp, e) for i, sp in enumerate(MATTE_SPECIES)) - a[e]) for e in names}
    z = {e: v / sigma_pct for e, v in adj.items()}
    worst = max(abs(v) for v in z.values())
    if worst > z_max:
        raise InvalidInput("ASSAY_IRRECONCILABLE", f"assay cannot be matched to Cu2S-FeS-Fe3O4 within {z_max} sigma (worst {worst:.1f})", adjustments=adj)
    return dict(species={sp: float(v) for sp, v in zip(MATTE_SPECIES, x)}, reported_pct=dict(assay_pct), adjustment_pct=adj, z=z, sigma_pct=sigma_pct,
                method="weighted NNLS on Cu2S-FeS-Fe3O4-SiO2; mass closure exact")

def compound_fractions(assay_pct: dict, tol=2.0):
    """Compound-basis assay (wt%) for flux and solid returns -> mass fractions. Off-total beyond tol is rejected."""
    bad = set(assay_pct) - COMPOUNDS - {"Cu"}
    if bad: raise InvalidInput("UNSUPPORTED_COMPOUND", f"no model for {sorted(bad)}")
    for k, v in assay_pct.items():
        if not (0 <= v <= 100): raise InvalidInput("BAD_ASSAY", f"{k} = {v} wt% is not a valid assay")
    tot = sum(assay_pct.values())
    if abs(tot - 100) > tol: raise InvalidInput("ASSAY_CLOSURE", f"compound assay sums to {tot:.2f} wt%, tolerance is +/-{tol}")
    return {k: v / tot for k, v in assay_pct.items()}
