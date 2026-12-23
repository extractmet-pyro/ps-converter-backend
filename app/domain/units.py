"""Unit constants and conversions. Internal basis: kg, kmol, s, K, Pa, MJ, m."""
R_KJ = 8.314462618e-3        # kJ/(mol K) == MJ/(kmol K)
SIGMA = 5.670374419e-8       # W/(m2 K4)
T_NORMAL = 273.15            # K, normal gas reference
P_NORMAL = 101325.0          # Pa
VM_NORMAL = 22.414           # Nm3/kmol ideal gas at T_NORMAL, P_NORMAL
G = 9.80665

def c_to_k(t): return t + 273.15
def k_to_c(t): return t - 273.15
def nm3min_to_kmols(q): return q / VM_NORMAL / 60.0
def kmols_to_nm3min(n): return n * VM_NORMAL * 60.0
def gauge_to_abs(p_kpa_g, p_atm=P_NORMAL): return p_kpa_g * 1000.0 + p_atm
def actual_flow(q_nm3, t_k, p_pa): return q_nm3 * (t_k / T_NORMAL) * (P_NORMAL / p_pa)
