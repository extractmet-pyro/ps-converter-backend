"""Reduced-order internal model for MPC: same conservative kernel, coarse step, no telemetry. Returns arrays on a fixed grid."""
import math
from ..physics import solver, slag as slagmod
from ..physics.species import N, MW, IDX, S_CU2O, E_CU2S, E_CU, S_MT, S_SIO2, S_FEO
from ..physics import gas as gasmod
from ..estimation.endpoint import fe_pct, bulk_s, blister_o

class Predictor:
    def __init__(self, tw, dt=20.0):
        self.tw = tw; self.dt = dt; self.slag = tw.stage == "SLAG_BLOW"
        self.unit = {}
        for name, mat in (("flux", tw.flux_mat), ("cool", tw.cfg["policy"]["slag_blow_coolant"] if self.slag else tw.cfg["policy"]["coolant_material"])):
            add, h, nw, tgt = tw._solid(1.0, mat, name); self.unit[name] = ([(i, v) for i, v in enumerate(add) if v], h, nw, mat)
        self.target = tw.cfg["targets"]["slag_blow_fe_pct" if self.slag else "blister_s_pct"]
        if self.slag and tw.auto and tw.ip < len(tw.recipe): self.target = tw.recipe[tw.ip].get("until_fe_pct", self.target)
    def rollout(self, moves, durations, util=1.0, loss=1.0, stop=True, dt=None):
        """moves: [(flow Nm3/min, O2 frac, flux kg/min, coolant kg/min)] per block; durations in s."""
        tw = self.tw; s = tw.s.copy(); P = tw.P; k = P["kin"]; b0 = (k["util_mult"], k["loss_mult"]); k["util_mult"] *= util; k["loss_mult"] *= loss
        b = tw.cfg["blast"]; dt = dt or self.dt; t = 0.0
        out = dict(t=[0.0], T=[tw.T], fe=[fe_pct(s.n)], s=[bulk_s(s.n)], ratio=[None], mt=[0.0], gas=[0.0], so2=[0.0], o2out=[0.0], o=[blister_o(s.n)], end=None); o2 = flux = cool = 0.0; mag = 0.0
        try:
            for (q, x, fl, co), dur in zip(moves, durations):
                air, ox = gasmod.blast_split(q, x, b["oxygen_purity"]); g = gasmod.blast_molar(air, ox, b["oxygen_purity"], b["humidity_g_nm3"])
                u = dict(gas=g, h_gas=gasmod.gas_enthalpy(g, b["blast_temperature_K"]), q=q, tilt=0.0, covered=False, copper=not self.slag)
                n = max(1, int(round(dur / dt))); h = dur / n
                for _ in range(n):
                    for key, rate, pool in (("flux", fl, "h_flux"), ("cool", co, "h_cool")):
                        if rate > 0:
                            add, hh, nw, _m = self.unit[key]; m = rate * h / 60
                            for i, v in add: s.n[i] += v * m
                            setattr(s, pool, getattr(s, pool) + hh * m); s.h_bath -= nw * m * 44.0 * 1.9
                    r = solver.step(s, u, h, P); t += h; o2 += g[0] * h * 22.414; flux += fl * h / 60; cool += co * h / 60
                    cap, _, _ = gasmod.capture(r["gas"], r["T"], b["capture_fraction"], b["ingress_ratio"], 303.15); ct = sum(cap)
                    fe = s.n[S_FEO] * 55.845 + s.n[S_MT] * 167.535
                    out["t"].append(t / 60); out["T"].append(solver.bath_temperature(s.n, s.h_bath)); out["fe"].append(fe_pct(s.n)); out["s"].append(bulk_s(s.n)); out["o"].append(blister_o(s.n))
                    out["ratio"].append(s.n[S_SIO2] * 60.083 / fe if fe > 100 else None); out["mt"].append(r["mt_wt"]); out["gas"].append(ct * 22.414 * 60); out["so2"].append(100 * cap[2] / ct if ct else 0); out["o2out"].append(100 * cap[0] / ct if ct else 0)
                    done = out["fe"][-1] <= self.target if self.slag else out["s"][-1] <= self.target
                    if done and out["end"] is None:
                        out["end"] = t / 60
                        if stop: raise StopIteration
        except StopIteration: pass
        finally: k["util_mult"], k["loss_mult"] = b0
        out.update(o2_nm3=o2, flux_kg=flux, coolant_kg=cool, cu_slag_kg=s.n[S_CU2O] * 127.092 + (2 * s.n[E_CU2S] + s.n[E_CU]) * 63.546, state=s)
        return out
