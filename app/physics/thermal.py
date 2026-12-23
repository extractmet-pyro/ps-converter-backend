"""Coupled conduction-convection-radiation through a 4-node lining, plus mouth radiation.

Nodes: 0 working lining (hot half), 1 working lining (cold half), 2 safety lining, 3 steel shell.
Hot face: bath convection on the wetted area in parallel with radiation on the exposed area.
"""
import math
from ..domain.units import SIGMA

def build(cfg_geo, cfg_th, geo):
    lw, ls = cfg_geo["working_lining_m"], cfg_geo["safety_lining_m"]
    ai = geo.inner_area
    am = math.sqrt(ai * geo.shell_area)
    kw, ks, kst = cfg_th["k_working"], cfg_th["k_safety"], cfg_th["k_shell"]
    ts = cfg_geo["shell_thickness_m"]
    return dict(ai=ai, am=am, ao=geo.shell_area, r_face=(lw / 4) / kw, r01=(lw / 2) / kw, r12=(lw / 4) / kw + (ls / 2) / ks + cfg_th["r_contact"],
                r23=(ls / 2) / ks + (ts / 2) / kst, lw=lw, ls=ls,
                c=[cfg_th["rho_working"] * cfg_th["cp_working"] * lw / 2 * ai, cfg_th["rho_working"] * cfg_th["cp_working"] * lw / 2 * am,
                   cfg_th["rho_safety"] * cfg_th["cp_safety"] * ls * am, 7850 * 500 * ts * geo.shell_area])

def lining_step(b, th, t_bath, tn, wet_area, wear_m, dt, blowing, t_amb):
    """Explicit energy-conserving update of the lining nodes. Returns (Q_bath->lining W, Q_shell->ambient W, hot face K, components)."""
    a = b["ai"]; wet = min(wet_area, a); dry = a - wet
    rf = max(0.15, 1 - wear_m / b["lw"] * 2) * b["r_face"]
    h_wet = th["h_wet_blow"] if blowing else th["h_wet_idle"]
    tf = max(tn[0], min(t_bath, tn[0] + 0.7 * (t_bath - tn[0])))
    for _ in range(3):
        h_rad = th["eps_cavity"] * SIGMA * (t_bath ** 2 + tf ** 2) * (t_bath + tf) + (th["h_gas_blow"] if blowing else th["h_gas_idle"])
        hm = (h_wet * wet + h_rad * dry) / a
        tf = (hm * t_bath + tn[0] / rf) / (hm + 1 / rf)
    q_in = a * (tf - tn[0]) / rf
    q_conv = h_wet * wet * (t_bath - tf)
    q01 = b["am"] * (tn[0] - tn[1]) / b["r01"]
    q12 = b["am"] * (tn[1] - tn[2]) / b["r12"]
    q23 = b["ao"] * (tn[2] - tn[3]) / b["r23"]
    ts = tn[3]
    q_srad = b["ao"] * th["eps_shell"] * SIGMA * (ts ** 4 - t_amb ** 4)
    q_sconv = b["ao"] * th["h_shell"] * (ts - t_amb)
    qo = q_srad + q_sconv
    c = b["c"]
    tn[0] += dt * (q_in - q01) / c[0]; tn[1] += dt * (q01 - q12) / c[1]
    tn[2] += dt * (q12 - q23) / c[2]; tn[3] += dt * (q23 - qo) / c[3]
    return q_in, qo, tf, (q_conv, q_in - q_conv, q01, q12, q23, q_srad, q_sconv)

def mouth_loss(th, t_bath, area, blowing, covered, t_amb):
    """Net radiation + convection through the mouth (W). While blowing the mouth faces the hot hood; idle it sees ambient unless covered."""
    ts = th["t_hood_wall"] if blowing else t_amb
    f = th["mouth_view_blow"] if blowing else (th["mouth_view_covered"] if covered else th["mouth_view_open"])
    return area * f * (th["eps_melt"] * SIGMA * (t_bath ** 4 - ts ** 4) + th["h_mouth"] * (t_bath - ts))

def profile(b, tn, tf, wear_m, n=41):
    """Radial temperature profile (distance from hot face m, T K) for the section plot, consistent with the node resistances."""
    lw, ls = b["lw"], b["ls"]
    xs = [0, lw / 4, 3 * lw / 4, lw + ls / 2, lw + ls]
    ts = [tf, tn[0], tn[1], tn[2], tn[3]]
    out = []
    for i in range(n):
        x = (lw + ls) * i / (n - 1)
        j = 0
        while j < 3 and x > xs[j + 1]: j += 1
        out.append((x, ts[j] + (ts[j + 1] - ts[j]) * (x - xs[j]) / (xs[j + 1] - xs[j])))
    return out
