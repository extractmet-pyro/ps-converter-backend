"""Blast make-up, capture and dilution. Generation, capture and acid-plant load are kept separate."""
from ..domain.units import VM_NORMAL
from .thermo import h_gas, HG15, CPG
from .species import GASES

AIR_O2, AIR_N2, AIR_AR = 0.2095, 0.7812, 0.0093   # dry air, mole fractions

def blast_split(total_nm3min, o2_frac, purity):
    """Total DRY blast and target O2 fraction -> (air, added industrial oxygen) Nm3/min. Never over-specified."""
    if total_nm3min <= 0: return 0.0, 0.0
    x = min(max(o2_frac, AIR_O2), purity)
    ox = total_nm3min * (x - AIR_O2) / (purity - AIR_O2)
    return total_nm3min - ox, ox

def blast_molar(air, ox, purity, humidity_g_nm3):
    """kmol/s of [O2, N2, SO2, H2O, Ar] from measured air and oxygen flows (Nm3/min, dry) plus moisture carried by the air."""
    k = 1.0 / VM_NORMAL / 60.0
    return [k * (air * AIR_O2 + ox * purity), k * (air * AIR_N2 + ox * (1 - purity) * 0.4), 0.0,
            air * humidity_g_nm3 / 1000 / 18.015 / 60.0, k * (air * AIR_AR + ox * (1 - purity) * 0.6)]

def gas_enthalpy(n, t):
    return sum(v * h_gas(g, t) for v, g in zip(n, GASES) if v)

def mix_temperature(n, h_total):
    """Temperature of a gas mixture from its absolute enthalpy (MJ/s for kmol/s)."""
    lo, hi = 250.0, 2000.0
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if gas_enthalpy(n, mid) > h_total: hi = mid
        else: lo = mid
    return 0.5 * (lo + hi)

def capture(gen, t_gen, capture_frac, ingress_ratio, t_amb):
    """Captured hood stream = capture_frac x generated + ingress air. Fugitive = generated - captured (before dilution)."""
    cap = [capture_frac * v for v in gen]
    fug = [(1 - capture_frac) * v for v in gen]
    ing = ingress_ratio * sum(gen)
    air = [ing * AIR_O2, ing * AIR_N2, 0.0, 0.0, ing * AIR_AR]
    out = [a + b for a, b in zip(cap, air)]
    tot = sum(out)
    if tot <= 0: return out, fug, t_amb
    h = sum(v * (HG15[i] + CPG[i] * (t_gen - 1500.0) / 1000) for i, v in enumerate(cap)) + gas_enthalpy(air, t_amb)
    return out, fug, mix_temperature(out, h)
