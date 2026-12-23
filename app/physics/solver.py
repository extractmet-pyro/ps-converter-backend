"""Positivity-preserving operator-split integrator for the converter bath.

One call to step() advances every inventory, the bath/solid enthalpies and the lining nodes by dt.
All reactions share one oxygen budget. Each extent is limited by available reactants and, where an equilibrium
applies, by the distance to equilibrium, using exact exponential relaxation, so no clipping is ever needed.
"""
import math
from .species import *            # noqa: F401,F403  slot indices
from .species import N, MW_V, MW, GASES, DISSOLVE_TO
from .thermo import H15_V, CP_V, HG15, CPG, H15, CP, TREF, T_MIN, T_MAX, h_gas
from .kinetics import lnk, arrhenius, uptake_ntu, so_equilibrium_extent
from . import thermal, slag as slagmod
from ..domain.exceptions import SolverFailure

R_KEYS = ["R1", "R2", "R3", "R4", "R5", "R7", "R9", "R10", "R11", "R12", "R13"]
DISS = list(DISSOLVE_TO.items())
_CPG = [c / 1000 for c in CPG]
HEAT_KEYS = ["blast_in", "offgas_out", "mouth_out", "lining_out", "dust_out", "refr_mgo_in", "lining_to_mouth", "shell_amb"]

class State:
    """Continuous state. Everything needed for restart is here and JSON-serialisable."""
    __slots__ = ("n", "h_bath", "h_flux", "h_cool", "tn", "wear", "accretion", "t", "blow_s", "gas_in", "gas_out", "dust", "refr_mgo",
                 "heat", "ext", "an_so2", "an_o2", "an_t", "o2_theo", "tface", "h_lining0", "n_tuy", "fug_so2", "cap_so2")
    def __init__(self):
        self.n = [0.0] * N; self.h_bath = self.h_flux = self.h_cool = 0.0
        self.tn = [1443.0, 1220.0, 860.0, 508.0]; self.wear = 0.0; self.accretion = 0.05
        self.t = 0.0; self.blow_s = 0.0
        self.gas_in = [0.0] * 5; self.gas_out = [0.0] * 5; self.dust = [0.0] * N; self.refr_mgo = 0.0
        self.heat = dict.fromkeys(HEAT_KEYS, 0.0); self.ext = dict.fromkeys(R_KEYS, 0.0)
        self.an_so2 = self.an_o2 = 0.0; self.an_t = 300.0; self.o2_theo = 0.0; self.tface = 1273.0; self.h_lining0 = 0.0
        self.n_tuy = 0; self.fug_so2 = self.cap_so2 = 0.0
    def copy(self):
        o = State.__new__(State)
        for k in self.__slots__:
            v = getattr(self, k)
            setattr(o, k, v.copy() if isinstance(v, (list, dict)) else v)
        return o
    def dump(self): return {k: (getattr(self, k).copy() if isinstance(getattr(self, k), (list, dict)) else getattr(self, k)) for k in self.__slots__}
    @classmethod
    def load(cls, d):
        o = cls()
        for k in cls.__slots__:
            v = d[k]; setattr(o, k, v.copy() if isinstance(v, (list, dict)) else v)
        return o

def bath_temperature(n, h):
    """Closed-form root of H(T) = sum n_i h_i(T) for the molten slots 0..14."""
    a = c = 0.0
    for i in range(15):
        a += n[i] * H15_V[i]; c += n[i] * CP_V[i]
    if c < 1e-9: return None
    return TREF + (h - a) / c

def bath_enthalpy(n, t):
    return sum(n[i] * (H15_V[i] + CP_V[i] * (t - TREF)) for i in range(15))

def volumes(n, rho):
    m = [n[i] * MW_V[i] for i in range(N)]
    cu2s = m[0]; fes = m[1]; mm = cu2s + fes
    rm = (cu2s * rho["cu2s"] + fes * rho["fes"]) / mm if mm > 0 else rho["cu2s"]
    vm = mm / rm; vc = (m[2] + m[3] + m[4]) / rho["cu"]
    vs = sum(m[5:15]) / rho["slag"]; vsol = sum(m[15:20]) / rho["flux"] + sum(m[20:27]) / rho["coolant"]
    return vm, vc, vs, vsol

def step(s, u, dt, P):
    """Advance state s in place. u: dict(gas=[kmol/s]*5, h_gas=MJ/s, q=Nm3/min, tilt, covered). P: parameter bundle.
    Returns a dict of instantaneous rates."""
    n = s.n; k = P["kin"]; th = P["th"]; geo = P["geo"]; ext = s.ext; heat = s.heat
    T = bath_temperature(n, s.h_bath)
    out = {}
    blowing = u["q"] > 0
    if T is None:                                   # empty vessel: lining cools / is held by preheat only
        tamb = th["t_amb"]
        q, qo, tf, _ = thermal.lining_step(P["lin"], th, max(tamb, s.tn[0] - 15.0), s.tn, 0.0, s.wear, dt, False, tamb)
        s.heat["lining_to_mouth"] -= q * dt / 1e6; s.tface = tf
        s.heat["shell_amb"] += qo * dt / 1e6
        s.t += dt
        return dict(T=None, q_lining=0.0, q_shell=qo, gas=[0.0] * 5, eta=0.0, alloc=[0.0] * 6, tf=tf, q_mouth=0.0, comps=_)
    if not (T_MIN <= T <= T_MAX) or T != T:
        raise SolverFailure("TEMPERATURE_OUT_OF_PROPERTY_RANGE", f"bath temperature {T:.0f} K outside {T_MIN:.0f}-{T_MAX:.0f} K", T=T)
    vm, vc, vs, vsol = volumes(n, P["rho"])
    level = geo.level(vm + vc + vs + vsol)
    gin = u["gas"]; so2 = 0.0; o2_used = 0.0
    alloc = [0.0] * 6                               # kmol O2: FeS, FeO->Fe3O4, Cu2S(R3), Cu2S(R5), [O], -
    # --- activities
    nm = n[0] + n[1]
    a_cu2s = n[0] / nm if nm > 1e-12 else 0.0
    a_fes = n[1] / nm if nm > 1e-12 else 0.0
    nsl = n[5] + 2 * n[6] + n[7] + n[8] + n[9] + n[10] * 2 + 2 * n[11]
    msl = n[5] * 71.844 + n[6] * 231.531 + n[7] * 60.083 + n[8] * 56.077 + n[9] * 40.304 + n[10] * 101.961 + n[11] * 143.091
    a_feo = min(1.0, k["g_feo"] * n[5] / nsl) if nsl > 1e-12 else 0.0
    mt_wt = 100 * n[6] * 231.531 / msl if msl > 1e-9 else 0.0
    mt_sol = slagmod.magnetite_solubility(T, P["slag"])
    a_mt = min(1.0, mt_wt / mt_sol)
    solid = max(0.0, (mt_wt - mt_sol) / 100)
    metal_kg = n[2] * 63.546 + n[3] * 32.06 + n[4] * 15.999
    lk10 = lnk("R10", T); lk4 = lnk("R4", T)
    ptot = 1.0
    gt = sum(gin)
    p_so2 = max(0.02, min(0.30, 0.9 * gin[0] / gt)) if gt > 0 else 0.05
    # --- oxygen uptake
    eta = 0.0; q_t = 0.0; sub = 0.0
    if blowing:
        avail = max(0.05, 1.0 - k["accr_block"] * s.accretion)
        nt = max(1, s.n_tuy)
        q_t = u["q"] / (nt * avail)
        sub = level - geo.tuyere_height(u["tilt"])
        ntu = uptake_ntu(k, sub, q_t, T, avail) * k["util_mult"] * (k["ntu_cu_factor"] if u.get("copper") else 1.0)
        kcu = k["w_cu2s"]
        fm = nm / (nm + k["matte_half"] * (1 + n[2] * 0.0012))                     # share of plume in contact with sulfide
        w1 = k["w_fes"] * a_fes * fm; w3 = kcu * a_cu2s * fm
        w2 = k["w_feo"] * a_feo * (1 - 0.7 * a_mt) * msl / (msl + 65.0 * geo.volume) if nsl > 1e-9 else 0.0
        wo = k["w_o"] * (1 - fm) * n[2] / (n[2] + 2.0 * geo.volume) if n[2] > 1e-9 else 0.0     # incipient droplets cannot take a full share of the plume
        W = w1 + w2 + w3 + wo
        eta = (1 - math.exp(-ntu)) * W / (W + k["w_half"])
        o2 = eta * gin[0] * dt
        # share routed through the net path R5: only where metal is thermodynamically stable
        if a_fes > 1e-9:
            la = math.log(max(1e-12, a_cu2s * a_feo)) - lk10 - math.log(a_fes)     # ln a_Cu2O in exchange equilibrium with FeS
            z = 2 * la + math.log(max(a_cu2s, 1e-12)) + lk4 - math.log(p_so2)
            phi = 0.5 * (1 + math.tanh(z / 3.0))                                  # smooth switch: a sharp one limit-cycles with R3/R10 at FeS exhaustion
            phi = phi if phi > 0.002 else 0.0                                       # no trace metal while FeS is abundant
            mp = n[2] / (n[2] + 2.0 * geo.volume); phi = max(phi, mp * a_cu2s ** 8)      # an established metal phase keeps the net route open while FeS is a trace
        else: phi = 1.0
        phi *= k["net_path"] if a_cu2s > 0 else 0.0
        x1 = o2 * w1 / W; x2 = o2 * w2 / W; x3 = o2 * w3 / W; xo = o2 * wo / W
        e1 = min(x1 / 1.5, n[1]); n[1] -= e1; n[5] += e1; so2 += e1; alloc[0] = 1.5 * e1; ext["R1"] += e1
        spare = x1 - alloc[0]
        e2 = min(2 * x2, n[5] / 3); n[5] -= 3 * e2; n[6] += e2; alloc[1] = 0.5 * e2; ext["R2"] += e2
        spare += x2 - alloc[1]
        x3 += spare if n[0] > 0 else 0.0
        e5 = min(x3 * phi, n[0]); n[0] -= e5; n[2] += 2 * e5; so2 += e5; alloc[3] = e5; ext["R5"] += e5
        r = x3 - e5
        e3 = min(r / 1.5, n[0]) if phi < 1 or r > 0 else 0.0
        n[0] -= e3; n[11] += e3; so2 += e3; alloc[2] = 1.5 * e3; ext["R3"] += e3
        rest = x3 - alloc[2] - alloc[3] if x3 > 0 else 0.0
        xo += rest if n[2] > 2.0 * geo.volume else 0.0
        if n[2] > 0 and xo > 0:
            n[4] += 2 * xo; alloc[4] = xo; ext["R11"] += 2 * xo; metal_kg += 32.0 * xo
        o2_used = alloc[0] + alloc[1] + alloc[2] + alloc[3] + alloc[4]
        s.blow_s += dt
    mix = (0.25 + 0.75 * min(1.5, u["q"] / 600.0)) if blowing else k["idle_mix"]
    # --- R7 magnetite reduction by FeS
    if n[6] > 0 and n[1] > 0:
        lq = 10 * math.log(max(a_feo, 1e-6)) + math.log(p_so2) - math.log(max(a_fes, 1e-9)) - 3 * math.log(max(a_mt, 1e-6))
        f = 1 - math.exp(min(0.0, lq - lnk("R7", T))) if lq < lnk("R7", T) else 0.0
        fr = 1 - math.exp(-k["k7"] * arrhenius(k["ea7"], T) * mix * a_fes * f * dt)
        e = min(n[6] * fr / 3, n[1]); n[6] -= 3 * e; n[1] -= e; n[5] += 10 * e; so2 += e; ext["R7"] += e
    # --- R10 exchange: oxidic copper toward equilibrium with FeS in matte
    if nsl > 1e-9 and n[0] > 0 and n[1] > 1e-12:
        # Equilibrium extent solved jointly in FeS and Cu2O. A one-sided target overshoots once FeS is a trace.
        # a_FeS*a_Cu2O = a_Cu2S*a_FeO/K  ->  (n_FeS - e)(n_Cu2O - e) = c
        c = a_cu2s * a_feo * math.exp(-lk10) * (n[0] + n[1]) * nsl / (2 * k["g_cu2o"])
        d = 0.5 * (n[1] + n[11] - math.sqrt((n[1] - n[11]) ** 2 + 4 * c))
        e = d * (1 - math.exp(-(k["k10"] if d > 0 else 0.15 * k["k10"]) * mix * dt))
        e = min(e, n[1]) if e > 0 else -min(-e, n[0], n[5])
        n[11] -= e; n[1] -= e; n[0] += e; n[5] += e; ext["R10"] += e
    # --- R4 self-reduction above its equilibrium Cu2O activity
    if n[11] > 0 and n[0] > 0:
        nsl2 = nsl if nsl > n[11] * 2 else n[11] * 2
        a4 = math.exp(0.5 * (math.log(p_so2) - lk4 - math.log(max(a_cu2s, 1e-6))))
        n4 = min(1.0, a4) / k["g_cu2o"] * nsl2 / 2
        if n[11] > n4:
            e = min(0.5 * (n[11] - n4) * (1 - math.exp(-k["k4"] * mix * dt)), n[0])
            n[11] -= 2 * e; n[0] -= e; n[2] += 6 * e; so2 += e; ext["R4"] += e
    # --- metal phase: S saturation (R13), S-O equilibrium (R12), O saturation (R9)
    if n[2] > 1e-9:
        metal_kg = n[2] * 63.546 + n[3] * 32.06 + n[4] * 15.999
        ssat = (k["s_sat"] + k["s_sat_slope"] * (T - 1473)) / 100 * metal_kg / 32.06
        d = ssat - n[3]
        fr = 1 - math.exp(-k["k13"] * mix * dt)
        if d > 0: e = min(d * fr, n[0])
        else: e = -min(-d * fr, n[2] / 2)
        n[0] -= e; n[2] += 2 * e; n[3] += e; ext["R13"] += e
        ps = p_so2 if blowing else k["p_so2_idle"]
        e = so_equilibrium_extent(n[3], n[4], metal_kg, lnk("R12", T), ps) * (1 - math.exp(-k["k12"] * mix * dt))
        n[3] -= e; n[4] -= 2 * e; so2 += e; ext["R12"] += e
        osat = math.exp(k["o_sat_a"] - k["o_sat_b"] / T) / 100 * metal_kg / 15.999
        if n[4] > osat:
            e = min((n[4] - osat) * (1 - math.exp(-k["k9"] * mix * dt)), n[2] / 2)
            n[4] -= e; n[2] -= 2 * e; n[11] += e; ext["R9"] += e
    # --- flux dissolution and coolant melting (inventory-, slag- and energy-limited)
    fs = sum(n[15:20]); fc = sum(n[20:27])
    if fs > 1e-12:
        # silica needs FeO to dissolve into; shrinking-particle style first-order rate
        drive = max(0.0, 1 - (n[7] / max(1e-9, n[5] + n[6] * 3)) / k["sil_sat"]) if n[5] > 0 else 0.0
        fr = 1 - math.exp(-k["k_flux"] * arrhenius(k["ea_flux"], T) * mix * drive * max(0.0, min(1.0, (T - 1373) / 60)) * dt)
        for i, j in DISS[:5]:
            d = n[i] * fr; n[i] -= d; n[j] += d
        dh = s.h_flux * fr; s.h_flux -= dh; s.h_bath += dh
    if fc > 1e-12:
        fr = 1 - math.exp(-k["k_cool"] * mix * max(0.0, min(1.0, (T - 1356) / 60)) * dt)
        d = n[20] * fr; n[20] -= d; n[2] += d
        for i, j in DISS[5:]:
            d = n[i] * fr; n[i] -= d; n[j] += d
        dh = s.h_cool * fr; s.h_cool -= dh; s.h_bath += dh
    # --- mechanical entrainment <-> settling (separate from oxidic copper)
    mu = 0.0
    if msl > 1.0:
        mu = slagmod.viscosity(T, 100 * n[7] * 60.083 / msl, solid, P["slag"])
        em = n[12] * MW_V[12] + n[13] * MW_V[13] + n[14] * MW_V[14]
        tgt = msl * ((k["ent_blow"] * min(1.4, u["q"] / 600.0) if blowing else k["ent_rest"]) * (mu / P["slag"]["visc_ref"]) ** 0.35)
        tau = k["tau_ent"] if blowing else k["tau_settle"] * (mu / P["slag"]["visc_ref"]) ** 0.5
        f = 1 - math.exp(-dt / tau)                          # droplets turn over: a share returns, and is replaced from the present bath
        if em > 0:
            for i, j in ((12, 0), (13, 1), (14, 2)):
                d = n[i] * f; n[i] -= d; n[j] += d
        dm = tgt * f; mt = n[0] * MW_V[0] + n[1] * MW_V[1]
        if mt > 50.0:
            g = min(0.2, dm / mt)
            for i, j in ((0, 12), (1, 13)):
                d = n[i] * g; n[i] -= d; n[j] += d
        elif n[2] > 1.0:
            d = min(dm / 63.546, 0.2 * n[2]); n[2] -= d; n[14] += d
    # --- gas leaving the bath, dust
    gout = [gin[0] * dt - o2_used, gin[1] * dt, gin[2] * dt + so2, gin[3] * dt, gin[4] * dt]
    dT = T - TREF
    hg = sum(gout[i] * (HG15[i] + _CPG[i] * dT) for i in range(5))
    s.h_bath += u["h_gas"] * dt - hg
    heat["blast_in"] += u["h_gas"] * dt; heat["offgas_out"] += hg
    for i in range(5):
        s.gas_in[i] += gin[i] * dt; s.gas_out[i] += gout[i]
    if blowing:
        dm = k["dust_g_nm3"] / 1000 * sum(gout) * 22.414
        mt = n[0] * MW_V[0] + n[1] * MW_V[1]; mc = n[2] * 63.546
        slots = (0, 1) if mt > 200 else ((2,) if mc > 200 else ())
        base = mt if mt > 200 else mc
        hd = 0.0
        for i in slots:
            d = n[i] * dm / base; n[i] -= d; s.dust[i] += d; hd += d * (H15_V[i] + CP_V[i] * dT)
        s.h_bath -= hd; heat["dust_out"] += hd
    # --- refractory dissolution (MgO) at the slag line
    if msl > 100 and blowing:
        mg = 100 * n[9] * 40.304 / msl
        w = k["k_wear"] * arrhenius(k["ea_wear"], T) * max(0.0, 1 - mg / k["mgo_sat"]) * geo.wetted(level) * dt      # kg MgO
        dk = w / 40.304; n[9] += dk; s.refr_mgo += dk; s.wear += w / (P["th"]["rho_working"] * 0.6) / geo.inner_area
        hm = dk * (H15["MgO"] + CP["MgO"] * (s.tn[0] - TREF) / 1000); s.h_bath += hm; heat["refr_mgo_in"] += hm
    # --- heat losses and lining
    qm = thermal.mouth_loss(th, T, geo.mouth_area, blowing, u["covered"], th["t_amb"]) * k["loss_mult"]
    ql, qs, tf, comps = thermal.lining_step(P["lin"], th, T, s.tn, geo.wetted(level), s.wear, dt, blowing, th["t_amb"])
    s.tface = tf
    s.h_bath -= (qm + ql) * dt / 1e6
    heat["mouth_out"] += qm * dt / 1e6; heat["lining_out"] += ql * dt / 1e6; heat["shell_amb"] += qs * dt / 1e6
    # --- accretion risk proxy (0..1), not a thickness
    if blowing:
        enr = max(0.0, min(1.0, (k["accr_o2_zero"] - gin[0] / gt) / (k["accr_o2_zero"] - 0.21)))      # accretions shrink with enrichment
        g = k["accr_rate"] * enr * (max(0.0, (1503 - T) / 60) + 0.6 * solid * 10 + 0.25)
        s.accretion = min(1.0, max(0.0, s.accretion + dt * (g * (1 - s.accretion) - k["accr_melt"] * max(0.0, T - 1510) / 60 * s.accretion)))
    s.t += dt
    inv = 1.0 / dt
    out.update(T=T, eta=o2_used / (gin[0] * dt) if gin[0] > 0 else 0.0, gas=[g * inv for g in gout], alloc=[a * inv for a in alloc], level=level, sub=sub,
               q_tuy=q_t, q_mouth=qm, q_lining=ql, q_shell=qs, tf=tf, comps=comps, mu=mu, solid=solid, mt_wt=mt_wt, a_fes=a_fes, a_cu2s=a_cu2s, a_feo=a_feo, a_mt=a_mt, p_so2=p_so2,
               vols=(vm, vc, vs, vsol), o2_in=gin[0], so2=so2 * inv)
    return out
