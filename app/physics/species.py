"""Species dictionary, atomic masses, element matrix and the state-vector layout."""
import numpy as np

ATOMIC = {"Cu": 63.546, "Fe": 55.845, "S": 32.06, "O": 15.999, "Si": 28.085, "Ca": 40.078,
          "Mg": 24.305, "Al": 26.982, "N": 14.007, "H": 1.008, "Ar": 39.948}
ELEMENTS = list(ATOMIC)

FORMULA = {
    "Cu2S": {"Cu": 2, "S": 1}, "FeS": {"Fe": 1, "S": 1}, "Cu": {"Cu": 1}, "S": {"S": 1}, "O": {"O": 1},
    "FeO": {"Fe": 1, "O": 1}, "Fe3O4": {"Fe": 3, "O": 4}, "SiO2": {"Si": 1, "O": 2}, "CaO": {"Ca": 1, "O": 1},
    "MgO": {"Mg": 1, "O": 1}, "Al2O3": {"Al": 2, "O": 3}, "Cu2O": {"Cu": 2, "O": 1},
    "Fe2SiO4": {"Fe": 2, "Si": 1, "O": 4},
    "O2": {"O": 2}, "N2": {"N": 2}, "SO2": {"S": 1, "O": 2}, "H2O": {"H": 2, "O": 1}, "Ar": {"Ar": 1},
}
MW = {s: sum(ATOMIC[e] * k for e, k in f.items()) for s, f in FORMULA.items()}

# Condensed inventory layout: (phase, species). One slot = one conserved inventory in kmol.
SLOTS = [
    ("matte", "Cu2S"), ("matte", "FeS"),
    ("metal", "Cu"), ("metal", "S"), ("metal", "O"),
    ("slag", "FeO"), ("slag", "Fe3O4"), ("slag", "SiO2"), ("slag", "CaO"), ("slag", "MgO"), ("slag", "Al2O3"), ("slag", "Cu2O"),
    ("entrained", "Cu2S"), ("entrained", "FeS"), ("entrained", "Cu"),
    ("flux", "SiO2"), ("flux", "CaO"), ("flux", "MgO"), ("flux", "Al2O3"), ("flux", "FeO"),
    ("coolant", "Cu"), ("coolant", "Cu2S"), ("coolant", "FeS"), ("coolant", "FeO"), ("coolant", "Fe3O4"), ("coolant", "SiO2"), ("coolant", "Cu2O"),
]
N = len(SLOTS)
IDX = {f"{p}.{s}": i for i, (p, s) in enumerate(SLOTS)}
(M_CU2S, M_FES, B_CU, B_S, B_O, S_FEO, S_MT, S_SIO2, S_CAO, S_MGO, S_AL2O3, S_CU2O,
 E_CU2S, E_FES, E_CU, F_SIO2, F_CAO, F_MGO, F_AL2O3, F_FEO,
 C_CU, C_CU2S, C_FES, C_FEO, C_MT, C_SIO2, C_CU2O) = range(N)
MW_V = [MW[s] for _, s in SLOTS]
PHASES = {p: [i for i, (q, _) in enumerate(SLOTS) if q == p] for p in ("matte", "metal", "slag", "entrained", "flux", "coolant")}
# target slot in the melt when an undissolved solid melts/dissolves
DISSOLVE_TO = {F_SIO2: S_SIO2, F_CAO: S_CAO, F_MGO: S_MGO, F_AL2O3: S_AL2O3, F_FEO: S_FEO,
               C_CU2S: M_CU2S, C_FES: M_FES, C_FEO: S_FEO, C_MT: S_MT, C_SIO2: S_SIO2, C_CU2O: S_CU2O}

GASES = ["O2", "N2", "SO2", "H2O", "Ar"]
MW_G = [MW[g] for g in GASES]

# element-by-slot matrix A (kmol atoms per kmol species)
A = np.array([[FORMULA[s].get(e, 0) for _, s in SLOTS] for e in ELEMENTS], float)
A_GAS = np.array([[FORMULA[s].get(e, 0) for s in GASES] for e in ELEMENTS], float)
AW = np.array([ATOMIC[e] for e in ELEMENTS])

def element_kg(n):
    """Element masses (kg) held in a condensed inventory vector."""
    return AW * (A @ np.asarray(n, float))

def element_kg_gas(n):
    return AW * (A_GAS @ np.asarray(n, float))

def phase_mass(n, phase):
    return sum(n[i] * MW_V[i] for i in PHASES[phase])
