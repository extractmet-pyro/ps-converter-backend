"""Auditable reaction library. `role` says how each reaction is used so no extent is counted twice.

integrated : an extent is integrated by the solver
overall    : algebraic sum of integrated steps, reported only (never integrated)
report     : alternative species representation used for reporting only
"""
import numpy as np
from .species import FORMULA, ATOMIC

REACTIONS = {
    "R1":  dict(eq="FeS + 1.5 O2 -> FeO + SO2", nu={"FeS": -1, "O2": -1.5, "FeO": 1, "SO2": 1}, role="integrated", note="Preferential iron sulfide oxidation (slag blow)"),
    "R2":  dict(eq="3 FeO + 0.5 O2 <-> Fe3O4", nu={"FeO": -3, "O2": -0.5, "Fe3O4": 1}, role="integrated", note="Magnetite formation"),
    "R3":  dict(eq="Cu2S + 1.5 O2 -> Cu2O + SO2", nu={"Cu2S": -1, "O2": -1.5, "Cu2O": 1, "SO2": 1}, role="integrated", note="Mechanistic copper sulfide oxidation"),
    "R4":  dict(eq="2 Cu2O + Cu2S -> 6 Cu + SO2", nu={"Cu2O": -2, "Cu2S": -1, "Cu": 6, "SO2": 1}, role="integrated", note="Self-reduction to metal"),
    "R5":  dict(eq="Cu2S + O2 -> 2 Cu + SO2", nu={"Cu2S": -1, "O2": -1, "Cu": 2, "SO2": 1}, role="integrated", note="Net path; takes the share of Cu2S oxidation not routed through R3/R4"),
    "R6":  dict(eq="2 Cu + 0.5 O2 <-> Cu2O", nu={"Cu": -2, "O2": -0.5, "Cu2O": 1}, role="overall", note="= R11 + R9 (over-oxidation)"),
    "R7":  dict(eq="FeS + 3 Fe3O4 <-> 10 FeO + SO2", nu={"FeS": -1, "Fe3O4": -3, "FeO": 10, "SO2": 1}, role="integrated", note="Magnetite reduction by matte"),
    "R8":  dict(eq="[S] + O2 -> SO2", nu={"S": -1, "O2": -1, "SO2": 1}, role="overall", note="= 2 R11 + R12 (final desulfurisation)"),
    "R9":  dict(eq="2 Cu + [O] <-> Cu2O", nu={"Cu": -2, "O": -1, "Cu2O": 1}, role="integrated", note="Oxygen saturation of blister"),
    "R10": dict(eq="Cu2O + FeS <-> Cu2S + FeO", nu={"Cu2O": -1, "FeS": -1, "Cu2S": 1, "FeO": 1}, role="integrated", note="Matte-slag exchange; sets oxidic copper loss"),
    "R11": dict(eq="0.5 O2 -> [O]", nu={"O2": -0.5, "O": 1}, role="integrated", note="Oxygen dissolution in copper"),
    "R12": dict(eq="[S] + 2 [O] <-> SO2", nu={"S": -1, "O": -2, "SO2": 1}, role="integrated", note="S-O equilibrium in blister"),
    "R13": dict(eq="Cu2S <-> 2 Cu + [S]", nu={"Cu2S": -1, "Cu": 2, "S": 1}, role="integrated", note="White metal / blister sulfur saturation"),
    "R14": dict(eq="2 FeO + SiO2 <-> Fe2SiO4", nu={"FeO": -2, "SiO2": -1, "Fe2SiO4": 1}, role="report", note="Fayalite equivalent; reported from oxide inventory, not inventoried again"),
}

def element_imbalance(nu):
    """kmol atoms created per unit extent, by element (must be all zero)."""
    out = {e: 0.0 for e in ATOMIC}
    for sp, v in nu.items():
        for e, k in FORMULA[sp].items():
            out[e] += v * k
    return out

def check_all(tol=1e-12):
    return {k: max(abs(v) for v in element_imbalance(r["nu"]).values()) <= tol for k, r in REACTIONS.items()}

def matrices():
    sp = list(FORMULA); el = list(ATOMIC)
    a = np.array([[FORMULA[s].get(e, 0) for s in sp] for e in el], float)
    n = np.array([[r["nu"].get(s, 0) for r in REACTIONS.values()] for s in sp], float)
    return sp, el, a, n
