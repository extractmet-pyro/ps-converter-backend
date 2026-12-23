"""Reduced-order slag relations on ONE basis: oxide components (FeO, Fe3O4, SiO2, CaO, MgO, Al2O3, Cu2O).
Liquidus, magnetite solubility and viscosity are ILLUSTRATIVE surrogates (not CALPHAD); editable in config/thermo.yaml."""
import math

def composition(m):
    """m: dict of kg per oxide -> derived ratios. Bases are explicit in the key names."""
    tot = sum(m.values())
    if tot <= 1e-9: return None
    fe = m["FeO"] * 55.845 / 71.844 + m["Fe3O4"] * 3 * 55.845 / 231.531
    fe3 = m["Fe3O4"] * 2 * 55.845 / 231.531
    return dict(total_kg=tot, wt={k: 100 * v / tot for k, v in m.items()}, fe_total_pct=100 * fe / tot,
                sio2_over_fe=m["SiO2"] / fe if fe > 0 else None, fe_over_sio2=fe / m["SiO2"] if m["SiO2"] > 0 else None,
                feo_equiv_over_sio2=(fe * 71.844 / 55.845) / m["SiO2"] if m["SiO2"] > 0 else None,
                fe3_over_fe=fe3 / fe if fe > 0 else None)

def magnetite_solubility(t, p):
    """wt% Fe3O4 soluble in the liquid slag (illustrative linear form, bounded)."""
    return min(45.0, max(4.0, p["mt_sol_ref"] + p["mt_sol_slope"] * (t - 1473.0)))

def liquidus(wt, p):
    """Illustrative liquidus (K): minimum near the fayalite trough, rising with magnetite and off-ratio silica."""
    fe = wt["FeO"] * 0.7773 + wt["Fe3O4"] * 0.7236
    r = wt["SiO2"] / fe if fe > 0 else 1.0
    return p["liq_base"] + p["liq_mt"] * max(0.0, wt["Fe3O4"] - 8.0) + p["liq_ratio"] * (r - p["liq_ratio_opt"]) ** 2 + 6.0 * wt["MgO"]

def viscosity(t, wt_sio2, solid, p):
    """Pa s; Arrhenius liquid term x silica factor x Einstein-Roscoe solids factor (illustrative)."""
    mu = p["visc_ref"] * math.exp(p["visc_ea"] / 8.314 * (1 / t - 1 / 1473.0)) * math.exp(0.045 * (wt_sio2 - 28.0))
    return mu * (1 - min(0.6, 1.35 * solid)) ** -2.5
