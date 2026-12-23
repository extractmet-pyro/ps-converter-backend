"""Constrained unscented Kalman filter around the conservative process model.

Estimated vector z = [ln(uptake multiplier), ln(heat-loss multiplier), FeS in matte (kmol), bath temperature (K)].
All other inventories follow the process model. Corrections to FeS or enthalpy are booked in the ledgers under
'estimator_bias', so nothing is created silently.
"""
import copy, math
import numpy as np
from ..physics import solver
from ..physics.species import N, M_FES, element_kg, MW_V
from ..physics.converter import BLOW
from ..physics import gas as gasmod
from ..physics.thermo import H15_V, CP_V, TREF

LO = np.array([-0.6, -1.2, 0.0, 1180.0]); HI = np.array([0.6, 1.2, 1e5, 1810.0])

def psd(P, floor=1e-10):
    P = 0.5 * (P + P.T); w, v = np.linalg.eigh(P)
    return (v * np.maximum(w, floor)) @ v.T

class BatchEstimator:
    DT = 60.0
    def __init__(self, model):
        self.m = model                                   # ConverterTwin with nominal parameters, auto=False
        self.z = np.array([0.0, 0.0, 0.0, 1450.0]); self.P = np.diag([0.08 ** 2, 0.25 ** 2, 5.0 ** 2, 12.0 ** 2])
        self.Q = np.diag([0.006 ** 2, 0.010 ** 2, 0.6 ** 2, 1.2 ** 2])
        self.R = dict(so2=0.35 ** 2, o2=0.45 ** 2, T=8.0 ** 2)
        self.log = []; self.snap = {}; self.last_T_meas = None; self.last_gas = None; self.flags = []; self.bias_kg = 0.0
    # --- helpers
    def _sync_from_model(self):
        T = self.m.T
        self.z[2] = self.m.s.n[M_FES]; self.z[3] = T if T else 1450.0
    def on_charge(self, sigma_fe_kmol, first=False):
        """Called after a charge event has been mirrored into the model."""
        self._sync_from_model(); self.P[2, 2] += sigma_fe_kmol ** 2; self.P[3, 3] += 6.0 ** 2; self.P = psd(self.P)
    def sigma(self):
        n = 4; lam = 1.0; S = np.linalg.cholesky(psd(self.P) * (n + lam))
        X = [self.z.copy()] + [self.z + S[:, i] for i in range(n)] + [self.z - S[:, i] for i in range(n)]
        W = np.array([lam / (n + lam)] + [0.5 / (n + lam)] * (2 * n))
        return [np.clip(x, LO, HI) for x in X], W
    def _install(self, st, z):
        """Put z into a copy of the state: FeS inventory and bath enthalpy at the requested temperature."""
        st.n[M_FES] = float(z[2]); st.h_bath = solver.bath_enthalpy(st.n, float(z[3])); return st

    def predict(self, dt=None):
        """Advance the model and covariance by dt. Metered solids are booked once in the mean model."""
        dt = dt or self.DT; m = self.m
        if m.T is None: m.advance(dt); return None
        blowing = m.stage in BLOW and m.ctl["flow"] > 0
        u, _, _ = m._blast(); kin = m.P["kin"]; base = (kin["util_mult"], kin["loss_mult"])
        X, W = self.sigma(); Y = []; G = []
        h = 15.0 if blowing else 30.0; ns = max(1, int(round(dt / h))); h = dt / ns
        lag = m.cfg["blast"]["analyzer_lag_s"] + m.cfg["blast"]["analyzer_delay_s"]; f = 1 - math.exp(-h / lag); b = m.cfg["blast"]
        for x in X:
            st = self._install(m.s.copy(), x); kin["util_mult"] = math.exp(x[0]); kin["loss_mult"] = math.exp(x[1]); a, o = st.an_so2, st.an_o2
            for _ in range(ns):
                r = solver.step(st, u, h, m.P)
                cap, _, _ = gasmod.capture(r["gas"], r["T"], b["capture_fraction"], b["ingress_ratio"], 303.15); ct = sum(cap)
                so, oo = (100 * cap[2] / ct, 100 * cap[0] / ct) if blowing and ct > 0 else (0.0, 0.0)
                a += f * (so - a); o += f * (oo - o)
            Y.append(np.array([x[0], x[1], st.n[M_FES], solver.bath_temperature(st.n, st.h_bath)])); G.append((a, o))
        Y = np.array(Y); G = np.array(G)
        zp = W @ Y; D = Y - zp; Pp = (D.T * W) @ D + self.Q * dt / 60
        gm = W @ G; self._pred = dict(Y=Y, G=G, W=W, D=D, g=gm)
        kin["util_mult"], kin["loss_mult"] = math.exp(self.z[0]), math.exp(self.z[1])
        m.advance(dt, dt=min(5.0, m.cfg["numerics"]["dt_s"] * 2))
        kin["util_mult"], kin["loss_mult"] = base
        m.s.an_so2, m.s.an_o2 = float(gm[0]), float(gm[1])
        self.P = psd(Pp); self.z = np.array([zp[0], zp[1], m.s.n[M_FES], m.T])
        return gm

    def update(self, meas: dict):
        """meas keys (all optional): so2, o2 (hood %, analyser), T (K), fe_pct with t_sample. Missing keys are skipped, never filled."""
        t = self.m.s.t; info = dict(t_min=t / 60); pr = getattr(self, "_pred", None)
        if self.m.T is None: return info
        # gas channels use sigma-point cross covariance
        H = []; y = []; R = []; names = []
        if pr is not None and meas.get("so2") is not None and self.m.stage in BLOW:
            idx = [0] + ([1] if meas.get("o2") is not None else [])
            Dg = pr["G"] - pr["g"]; Pxy = (pr["D"].T * pr["W"]) @ Dg[:, idx]; S = (Dg[:, idx].T * pr["W"]) @ Dg[:, idx] + np.diag([self.R["so2"], self.R["o2"]][:len(idx)])
            v = np.array([meas["so2"] - pr["g"][0]] + ([meas["o2"] - pr["g"][1]] if 1 in idx else []))
            K = Pxy @ np.linalg.inv(S); nis = float(v @ np.linalg.inv(S) @ v)
            if nis < 40: self._apply(K @ v, K @ S @ K.T)
            info.update(innov_so2=float(v[0]), innov_o2=float(v[1]) if len(v) > 1 else None, nis_gas=nis); self.last_gas = t
        if meas.get("T") is not None:
            v = meas["T"] - self.z[3]; S = self.P[3, 3] + self.R["T"]; K = self.P[:, 3] / S
            if v * v / S < 40: self._apply(K * v, np.outer(K, K) * S)
            info.update(innov_T=float(v), nis_T=float(v * v / S)); self.last_T_meas = t
        if meas.get("fe_pct") is not None:
            sn = self.snapshot_at(meas["t_sample"])
            if sn:
                v = (meas["fe_pct"] - sn["fe_pct"]) / 100 * sn["matte_kg"] / 55.845; sig = max(0.4, 0.25 / 100 * sn["matte_kg"] / 55.845)
                S = self.P[2, 2] + sig ** 2; K = self.P[:, 2] / S; self._apply(K * v, np.outer(K, K) * S)
                info.update(innov_fe_kmol=float(v), nis_fe=float(v * v / S), sample_age_min=(t - meas["t_sample"]) / 60)
        info.update(ln_util=float(self.z[0]), ln_loss=float(self.z[1]), T=float(self.z[3]), sd_util=float(math.sqrt(self.P[0, 0])), sd_loss=float(math.sqrt(self.P[1, 1])), sd_fe_kmol=float(math.sqrt(self.P[2, 2])), sd_T=float(math.sqrt(self.P[3, 3])))
        self.log.append(info); self.log = self.log[-2000:]
        m = self.m.mass("matte"); self.snap[round(t)] = dict(fe_pct=self.m.matte_pct()["Fe"] or 0.0, matte_kg=m)
        for k in list(self.snap):
            if k < t - 3600: del self.snap[k]
        return info
    def snapshot_at(self, t):
        if not self.snap: return None
        k = min(self.snap, key=lambda q: abs(q - t)); return self.snap[k] if abs(k - t) <= 180 else None
    def _apply(self, dz, dP):
        z0 = self.z.copy(); z = np.clip(self.z + dz, LO, HI); m = self.m; st = m.s
        d_fe = float(z[2]) - st.n[M_FES]
        if d_fe:
            T = m.T; add = [0.0] * N; add[M_FES] = d_fe; st.n[M_FES] += d_fe; dh = d_fe * (H15_V[M_FES] + CP_V[M_FES] * (T - TREF)); st.h_bath += dh
            m.ledger.add_in("estimator_bias", element_kg(add)); m.energy.add_in("estimator_bias", dh); self.bias_kg += d_fe * MW_V[M_FES]
        h = solver.bath_enthalpy(st.n, float(z[3])); m.energy.add_in("estimator_bias", h - st.h_bath); st.h_bath = h
        self.z = z; self.P = psd(self.P - dP)
    def health(self):
        """Observability limits and advice gate."""
        t = self.m.s.t; sdT, sdF = math.sqrt(self.P[3, 3]), math.sqrt(self.P[2, 2]); fl = []
        blowing = self.m.stage in BLOW
        if sdT > 22: fl.append("TEMPERATURE_UNCERTAIN")
        if sdF > 25: fl.append("IRON_UNCERTAIN")
        if blowing and (self.last_gas is None or t - self.last_gas > 300) and t - self.m.stage_t0 > 300: fl.append("GAS_ANALYSER_STALE")
        if blowing and (self.last_T_meas is None or t - self.last_T_meas > 1800): fl.append("TEMPERATURE_STALE")
        self.flags = fl
        return dict(ok=not fl, flags=fl, sd_T_K=sdT, sd_FeS_kmol=sdF, sd_ln_util=math.sqrt(self.P[0, 0]), sd_ln_loss=math.sqrt(self.P[1, 1]), util=math.exp(self.z[0]), loss=math.exp(self.z[1]), bias_FeS_kg=self.bias_kg,
                    note="Copper, slag silica and dissolved oxygen are propagated by the model; they are not independently observable from these sensors.")
