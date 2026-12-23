"""Keeps a nominal model synchronised with a plant (simulated, replayed) and runs the filter + hybrid correction."""
import math
from ..physics.converter import ConverterTwin, BLOW
from ..estimation.filter import BatchEstimator

class Tracker:
    """Mirrors reported events into a nominal twin, then predicts/updates every 60 s of process time."""
    def __init__(self, plant_twin, hybrid=None):
        self.p = plant_twin; m = ConverterTwin(cfg=plant_twin.cfg, batch_id=plant_twin.batch_id + "-est", recipe=[], start=plant_twin.t0, auto=False, lining_T=plant_twin.s.tn)
        self.m = m; self.est = BatchEstimator(m); self.seen = 0; self.t = 0.0; self.hy = hybrid; self.last_ml = None; self.last_flux = 0.0
        self.trace = dict(t_min=[], T=[], T_sd=[], Fe=[], Fe_sd=[], util=[], util_ml=[], T_meas=[], Fe_lab=[], so2_meas=[], so2_pred=[], o2_meas=[], o2_pred=[], nis=[])
    def mirror(self):
        for ev in self.p.events[self.seen:]:
            p = ev["payload"]; m = self.m; k = ev["type"]
            try:
                if k == "MATTE_CHARGE": m.charge_matte(p["mass_kg"], p["T_K"], p["assay_pct"], source="mirror"); self.est.on_charge(0.006 * p["mass_kg"] / 55.845)
                elif k in ("FLUX_CHARGE", "COOLANT_CHARGE"): m.add_solid(p["mass_kg"], p["material"], source="mirror"); self.est._sync_from_model()
                elif k == "BLOW_START": m.start_blow(p["kind"], p["flow_nm3min"], p["o2_fraction"], source="mirror")
                elif k in ("BLOW_STOP", "INTERRUPTION"): m.stage in BLOW and m.stop_blow(self.p_stage_after(ev), source="mirror")
                elif k == "SLAG_SKIM": m.skim(p["fraction"], source="mirror"); self.est._sync_from_model()
                elif k == "BLISTER_TAP": m.tap(p["fraction"], source="mirror"); self.est._sync_from_model()
                elif k == "TUYERE_PUNCH": m.punch()
            except Exception as e:
                m.stage = ev["post"]["stage"]; self.est.flags.append(f"MIRROR_{k}_{e}")
            self.seen += 1
        if self.m.stage != self.p.stage: self.m.stage = self.p.stage; self.m.stage_t0 = self.m.s.t
    @staticmethod
    def p_stage_after(ev): return ev["post"]["stage"] if ev["post"]["stage"] not in BLOW else "HOLD"
    def update(self, meas):
        """Bring the estimate up to the plant clock."""
        self.mirror(); m, p = self.m, self.p; dt = p.s.t - self.m.s.t
        if dt <= 1e-6: return None
        m.ctl.update(p.ctl); m.flux_mat, m.cool_mat = p.flux_mat, p.cool_mat
        i = len(m.hist["t_min"]) - 1
        while dt > 1e-6:
            h = min(60.0, dt); self.est.predict(h); dt -= h
        info = self.est.update(meas)
        if meas.get("so2") is not None and m.hist["t_min"]:                       # learned features use the measured gas, not the predicted one
            m.hist["an_SO2"][-1] = meas["so2"]; m.hist["an_O2"][-1] = meas["o2"]
        if self.hy is not None and m.stage in BLOW and i >= 0:
            self.last_ml = self.hy.predict(m.hist, len(m.hist["t_min"]) - 1, m.s.n_tuy, m.flow_scale(), float(self.est.z[0]), fresh=meas.get("so2") is not None)
        elif m.stage not in BLOW: self.last_ml = None
        t = self.trace; hp = self.est.health(); mm = m.mass("matte")
        t["t_min"].append(m.s.t / 60); t["T"].append(m.T - 273.15 if m.T else None); t["T_sd"].append(hp["sd_T_K"]); t["Fe"].append(m.matte_pct()["Fe"]); t["Fe_sd"].append(100 * hp["sd_FeS_kmol"] * 55.845 / mm if mm > 5000 else None)
        t["util"].append(hp["util"]); t["util_ml"].append(self.last_ml["mult"] if self.last_ml else None); t["T_meas"].append(meas["T"] - 273.15 if meas.get("T") else None); t["Fe_lab"].append(meas.get("fe_pct"))
        bl = m.stage in BLOW
        t["so2_meas"].append(meas.get("so2")); t["so2_pred"].append(m.s.an_so2); t["o2_meas"].append(meas.get("o2")); t["o2_pred"].append(m.s.an_o2); t["nis"].append(info.get("nis_gas") if info else None)
        return info
    def advice_twin(self):
        """Model with the best available uptake/heat-loss multipliers installed (estimator first, ML for the forward shape)."""
        k = self.m.P["kin"]; h = self.est.health(); k["util_mult"] = max(0.4, min(1.8, h["util"])); k["loss_mult"] = max(0.3, min(3.0, h["loss"])); return self.m, h
