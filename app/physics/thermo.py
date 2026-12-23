"""Thermochemistry. Absolute enthalpy basis: elements in their reference state at 298.15 K have h = 0.

Condensed melt species use h(T) = h1500 + cp (T-1500) and s(T) = s1500 + cp ln(T/1500), T in 1273-1773 K.
Feed gases use Shomate polynomials. MJ/kmol = kJ/mol.
Provenance is carried per species in SOURCES and repeated in docs/model_manual.md.
"""
import math
from ..domain.units import R_KJ
from .species import SLOTS, GASES

TREF = 1500.0
T_MIN, T_MAX = 1173.0, 1823.0

def _at1500(h_t, s_t, cp, t):
    return h_t + cp * (TREF - t) / 1000, s_t + cp * math.log(TREF / t)

# species: (h kJ/mol at t, s J/mol/K at t, cp J/mol/K, t)
_RAW = {
    "FeS":   (-101.671 + 117.241, 195.665, 62.551, 1600.0),
    "FeO":   (-272.044 + 106.549, 174.026, 68.199, 1700.0),
    "Fe3O4": (-1120.894 + 207.843, 440.770, 200.832, 1300.0),
    "Cu2O":  (-170.707 + 170.497, 264.163, 99.914, 1600.0),
    "Cu":    (32.8445 * 1.5 - 1.804901, 32.8445 * math.log(1.5) + 73.92310, 32.8445, 1500.0),
    "Cu2S":  (42.9, 285.2, 89.1, 1500.0),
    "SiO2":  (-820.2, 0.0, 80.0, 1500.0),
    "CaO":   (-574.5, 0.0, 54.0, 1500.0),
    "MgO":   (-543.8, 0.0, 51.5, 1500.0),
    "Al2O3": (-1535.0, 0.0, 127.0, 1500.0),
    "O":     (-65.0, 0.0, 18.0, 1500.0),
    "S":     (-33.0, 0.0, 18.0, 1500.0),
}
SOURCES = {
    "FeS": "NIST-JANAF table Fe-025 (cr,l), row 1600 K", "FeO": "NIST-JANAF table Fe-020 (cr,l), row 1700 K",
    "Fe3O4": "NIST-JANAF table Fe-032 (cr), row 1300 K", "Cu2O": "NIST-JANAF table Cu-021 (cr,l), row 1600 K",
    "Cu": "NIST Chemistry WebBook Shomate, liquid Cu (Chase 1998)",
    "Cu2S": "Built from rounded handbook-style transition data; verify against USBM RI (Ferrante et al.) before plant use",
    "SiO2": "Rounded compilation value, melt; excess enthalpy of silicate formation neglected",
    "CaO": "Rounded compilation value", "MgO": "Rounded compilation value", "Al2O3": "Rounded compilation value",
    "O": "0.5 O2 = [O] wt% in Cu: dG = -85353 + 18.54 T J/mol (Sigworth-Elliott form); verify",
    "S": "0.5 S2 = [S] wt% in Cu: dG = -119662 + 25.23 T J/mol (Sigworth-Elliott form); verify",
}
H15, S15, CP = {}, {}, {}
for _s, (_h, _e, _c, _t) in _RAW.items():
    H15[_s], S15[_s] = _at1500(_h, _e, _c, _t)
    CP[_s] = _c

# Shomate coefficients A..G (NIST WebBook form), absolute h = A t + B t2/2 + C t3/3 + D t4/4 - E/t + F
SHOMATE = {
    "O2":  [(100, 700, 31.32234, -20.23531, 57.86644, -36.50624, -0.007374, -8.903471, 246.7945),
            (700, 2000, 30.03235, 8.772972, -3.988133, 0.788313, -0.741599, -11.32468, 236.1663)],
    "N2":  [(100, 500, 28.98641, 1.853978, -9.647459, 16.63537, 0.000117, -8.671914, 226.4168),
            (500, 2000, 19.50583, 19.88705, -8.598535, 1.369784, 0.527601, -4.935202, 212.3900)],
    "SO2": [(298, 1200, 21.43049, 74.35094, -57.75217, 16.35534, 0.086731, -305.7688, 254.8872),
            (1200, 6000, 57.48188, 1.009328, -0.076290, 0.005174, -4.045401, -324.4140, 302.7798)],
    "H2O": [(298, 1700, 30.09200, 6.832514, 6.793435, -2.534480, 0.082139, -250.8810, 223.3967)],
    "Ar":  [(298, 6000, 20.786, 0.0, 0.0, 0.0, 0.0, -6.19735, 179.999)],
}
def _coef(g, t):
    for c in SHOMATE[g]:
        if t <= c[1]:
            return c
    return SHOMATE[g][-1]

def h_gas(g, t):
    _, _, a, b, c, d, e, f, _g = _coef(g, t); x = t / 1000
    return a * x + b * x * x / 2 + c * x ** 3 / 3 + d * x ** 4 / 4 - e / x + f

def s_gas(g, t):
    _, _, a, b, c, d, e, f, k = _coef(g, t); x = t / 1000
    return a * math.log(x) + b * x + c * x * x / 2 + d * x ** 3 / 3 - e / (2 * x * x) + k

# linearised gas enthalpy about 1500 K for freeboard gas (same function everywhere -> closed energy ledger)
HG15 = [h_gas(g, TREF) for g in GASES]
CPG = [(h_gas(g, 1650.0) - h_gas(g, 1350.0)) / 0.3 for g in GASES]   # J/mol/K

def h_cond(sp, t):
    return H15[sp] + CP[sp] * (t - TREF) / 1000

def g_cond(sp, t):
    return h_cond(sp, t) - t * (S15[sp] + CP[sp] * math.log(t / TREF)) / 1000

# Solid feed enthalpy at low temperature: h(T) = h298 + cp_s (T-298.15)
SOLID298 = {"SiO2": (-910.857, 52.0), "CaO": (-635.09, 46.0), "MgO": (-601.24, 42.0), "Al2O3": (-1675.7, 95.0),
            "FeO": (-272.044, 51.0), "Cu": (0.0, 25.5), "Cu2S": (-79.5, 85.0), "FeS": (-101.671, 58.0),
            "Fe3O4": (-1120.894, 170.0), "Cu2O": (-170.707, 68.0)}
H2O_L298 = (-285.83, 75.3)
def h_solid(sp, t):
    h, c = SOLID298[sp]
    return h + c * (t - 298.15) / 1000

def g_gas(g, t):
    return h_gas(g, t) - t * s_gas(g, t) / 1000

def dg0(nu, t):
    """Standard Gibbs energy (kJ per unit extent). Dissolved [S],[O] use the 1 wt% standard state."""
    tot = 0.0
    for sp, v in nu.items():
        if sp in SHOMATE:
            g = g_gas(sp, t)
        elif sp == "O":
            g = 0.5 * g_gas("O2", t) + (-85.353 + 0.01854 * t)
        elif sp == "S":
            # 0.5 S2(g) referred to the elements through 0.5 S2 + O2 = SO2, dG = -361.7 + 0.07268 T
            g = g_gas("SO2", t) - g_gas("O2", t) + (361.7 - 0.07268 * t) + (-119.662 + 0.02523 * t)
        else:
            g = g_cond(sp, t)
        tot += v * g
    return tot

def k_eq(nu, t):
    return math.exp(-dg0(nu, t) / (R_KJ * t))

def dh_rxn(nu, t):
    return sum(v * (h_gas(s, t) if s in SHOMATE else h_cond(s, t)) for s, v in nu.items())

H15_V = [H15[s] for _, s in SLOTS]
CP_V = [CP[s] / 1000 for _, s in SLOTS]
