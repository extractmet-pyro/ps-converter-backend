"""Closed-loop comparison on identical synthetic plants: fixed policy vs MPC with physics-only estimate vs MPC with the estimator's uptake and heat-loss multipliers.

python scripts/benchmark_mpc.py --jobs 2
"""
import argparse, json
from _common import ROOT, pmap
import numpy as np
from app.domain import config as C
from app.physics.converter import ConverterTwin, BLOW
from app.integrations.synthetic import SyntheticPlant
from app.services.tracker import Tracker
from app.ml.inference import HybridModel
from app.control import mpc

CASES = {"nominal plant": dict(util=1.0, loss=1.0, o2=0.0, accr=0.05), "hot: low loss, +2 % O2": dict(util=1.03, loss=0.8, o2=0.02, accr=0.05), "restricted tuyeres, high loss": dict(util=0.93, loss=1.3, o2=0.0, accr=0.40)}
def run(a):
    case, ctl = a; k = CASES[case]; rec = [dict(x) for x in C.raw()["plant"]["default_recipe"]]
    for x in rec:
        if "o2" in x: x["o2"] += k["o2"]
    tw = ConverterTwin(recipe=rec); tw.s.accretion = k["accr"]; pl = SyntheticPlant(tw, seed=21, util=k["util"], loss=k["loss"]); tr = Tracker(tw, HybridModel()); tw.policy = "fixed" if ctl == "fixed" else "mpc"; last = -1e9; tm = []; st = {}
    while not tw.done and tw.s.t < 14 * 3600:
        pl.advance(60); tr.update(pl.sensors())
        if ctl != "fixed" and tw.stage in BLOW and tw.s.t - last >= 240:
            last = tw.s.t; m = tr.m; m.recipe, m.ip, m.auto = tw.recipe, tw.ip, True
            if ctl == "mpc physics": m.P["kin"]["util_mult"] = m.P["kin"]["loss_mult"] = 1.0
            else: tr.advice_twin()
            o = mpc.solve(m, deadline_s=60); m.auto = False; m.recipe = []; m.ip = 0; m.P["kin"]["util_mult"] = m.P["kin"]["loss_mult"] = 1.0; tm.append(o["solve_time_s"]); st[o["status"]] = st.get(o["status"], 0) + 1
            if o["actionable"]: tw.set_controls(**o["recommended"], log=False); tw.cool_mat = tw.cfg["policy"]["slag_blow_coolant" if tw.stage == "SLAG_BLOW" else "coolant_material"]
    h = tw.hist; T = np.array([x for x, s in zip(h["T_C"], h["stage"]) if s in BLOW], float); L = tw.cfg["limits"]["bath_temperature_K"]; bl = tw.products[-1]; cu = sum(p["elements_kg"]["Cu"] for p in tw.products if p["stream"] == "converter slag")
    return dict(case=case, controller=ctl, blow_min=tw.s.blow_s / 60, cycle_min=tw.s.t / 60, T_rms_dev=float(np.sqrt(np.mean((T - 1229.85) ** 2))), T_max=float(T.max()), T_min=float(T.min()), minutes_outside_limits=float(0.5 * np.sum((T > L["max"] - 273.15) | (T < L["min"] - 273.15))), cu_in_slag_kg=float(cu), cu_loss_kg_per_t=float(cu / (bl["mass_kg"] / 1000)),
                blister_t=bl["mass_kg"] / 1000, blister_S=bl["composition_pct"]["S"], blister_O=bl["composition_pct"]["O"], o2_nm3_per_t=tw.totals["o2_nm3"] / (bl["mass_kg"] / 1000), flux_t=tw.totals["flux"] / 1000, coolant_t=tw.totals["coolant"] / 1000, slag_SiO2_Fe=[p["sio2_over_fe"] for p in tw.products if p["stream"] == "converter slag"], slag_Fe3O4=[p["composition_pct"]["Fe3O4"] for p in tw.products if p["stream"] == "converter slag"],
                solve_p50=float(np.percentile(tm, 50)) if tm else None, solve_p95=float(np.percentile(tm, 95)) if tm else None, solves=len(tm), statuses=st, element_residual_pct=max(abs(x["residual_pct"]) for x in tw.element_table()), T_trace=[[round(float(a), 1), round(float(b), 1)] for a, b, s in list(zip(h["t_min"], [x or 0 for x in h["T_C"]], h["stage"]))[::6] if s in BLOW])
if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("--jobs", type=int, default=1); a = p.parse_args(); res = pmap(run, [(c, k) for c in CASES for k in ("fixed", "mpc physics", "mpc estimator")], a.jobs)
    json.dump(dict(synthetic=True, note="Same recipe, seed and hidden plant for each controller. No plant savings are implied.", results=res), open(ROOT / "data/demo/mpc_benchmark.json", "w"), indent=1)
    for r in res: print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items() if k != "T_trace"})
