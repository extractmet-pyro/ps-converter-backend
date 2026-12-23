"""Oxygen uptake, rate weights and equilibrium targets used by the integrator. Pure functions, unit-testable in isolation."""
import math
from ..domain.units import R_KJ
from .reactions import REACTIONS
from .thermo import dg0

# ln K(T) tables on a uniform 10 K grid -> linear interpolation in the hot loop
_T0, _DT, _NT = 1173.0, 10.0, 66
def _tab(name):
    nu = REACTIONS[name]["nu"]
    return [-dg0(nu, _T0 + i * _DT) / (R_KJ * (_T0 + i * _DT)) for i in range(_NT)]
LNK = {k: _tab(k) for k in ("R4", "R7", "R9", "R10", "R12")}

def lnk(name, t):
    x = (t - _T0) / _DT
    i = 0 if x < 0 else (_NT - 2 if x >= _NT - 1 else int(x))
    tb = LNK[name]
    return tb[i] + (tb[i + 1] - tb[i]) * (x - i)

def arrhenius(ea_kj, t, tref=1500.0):
    """Reference-temperature parameterisation: k(T)/k(Tref)."""
    return math.exp(-ea_kj / R_KJ * (1 / t - 1 / tref))

def uptake_ntu(p, submergence, q_per_tuyere_nm3min, t, avail):
    """Number of transfer units for gas-side oxygen uptake. Falls with short submergence, high flow per tuyere, blocked tuyeres."""
    if submergence <= 0: return 0.05
    return p["ntu_ref"] * (submergence / p["sub_ref"]) ** p["ntu_sub_exp"] * (p["qtuy_ref"] / max(1.0, q_per_tuyere_nm3min)) ** p["ntu_q_exp"] \
        * arrhenius(p["ntu_ea"], t) * (0.6 + 0.4 * avail)

def so_equilibrium_extent(s_kmol, o_kmol, metal_kg, lnk12, p_so2):
    """Extent (kmol) of [S] + 2[O] -> SO2 that brings (wt%S)(wt%O)^2 to pSO2/K. Zero if already below equilibrium."""
    if s_kmol <= 0 or o_kmol <= 0 or metal_kg <= 0: return 0.0
    a = 3206.0 / metal_kg; b = 1599.9 / metal_kg
    q = p_so2 * math.exp(-lnk12)
    if a * s_kmol * (b * o_kmol) ** 2 <= q: return 0.0
    lo, hi = 0.0, min(s_kmol, 0.5 * o_kmol)
    for _ in range(22):
        m = 0.5 * (lo + hi)
        if a * (s_kmol - m) * (b * (o_kmol - 2 * m)) ** 2 > q: lo = m
        else: hi = m
    return lo
