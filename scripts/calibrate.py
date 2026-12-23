"""Bounded weighted least-squares calibration of kinetic/thermal parameters on whole-batch time series, with identifiability diagnostics.

python scripts/calibrate.py            (synthetic self-test: recovers known parameters from noisy signals)
"""
import argparse, datetime, json
from _common import ROOT
import numpy as np
from scipy.optimize import least_squares
from app.domain import config as C
from app.physics.converter import ConverterTwin

PARAMS = {"ntu_ref": ("kinetics", 1.2, 4.5), "w_feo": ("kinetics", 0.01, 0.2), "loss_mult": ("kinetics", 0.4, 2.5), "k_flux": ("kinetics", 0.002, 0.03)}
SIG = dict(T_C=6.0, hood_SO2=0.25, hood_O2=0.30, matte_Fe=0.25, slag_Fe3O4=1.2, slag_SiO2=0.8)

def simulate(theta, names, recipe):
    ov = {"kinetics": {n: float(t) for n, t in zip(names, theta)}, "numerics": {"dt_s": 5.0}}
    tw = ConverterTwin(cfg=C.flat(ov), recipe=recipe); tw.run(20 * 3600); return tw.hist
def grid(h, key, ts):
    t = np.array(h["t_min"]); v = np.array([np.nan if x is None else x for x in h[key]], float); ok = ~np.isnan(v); return np.interp(ts, t[ok], v[ok])
def residuals(theta, names, recipe, obs, ts):
    h = simulate(theta, names, recipe); return np.concatenate([(grid(h, k, ts[k]) - obs[k]) / s for k, s in SIG.items()])

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("--seed", type=int, default=5); a = p.parse_args(); rng = np.random.default_rng(a.seed)
    recipe = [dict(x) for x in C.raw()["plant"]["default_recipe"]][:8]                 # two charges and two slag blows
    names = list(PARAMS); truth = dict(ntu_ref=2.30, w_feo=0.080, loss_mult=1.25, k_flux=0.0055); th = [truth[n] for n in names]
    for x in recipe:                                                                    # fixed-duration blows so both runs share a time base
        if x["op"] == "slag_blow": x["until_fe_pct"] = -1; x["max_min"] = 38
    h = simulate(th, names, recipe); blow = [t for t, s in zip(h["t_min"], h["stage"]) if s == "SLAG_BLOW"]
    ts = dict(T_C=np.array(blow[::10]), hood_SO2=np.array(blow[::4]), hood_O2=np.array(blow[::4]), matte_Fe=np.array(blow[::30]), slag_Fe3O4=np.array(blow[20::40]), slag_SiO2=np.array(blow[20::40]))
    obs = {k: grid(h, k, ts[k]) + rng.normal(0, SIG[k], len(ts[k])) for k in SIG}
    x0 = [C.flat()["kinetics"][n] for n in names]; lo = [PARAMS[n][1] for n in names]; hi = [PARAMS[n][2] for n in names]
    f0 = residuals(x0, names, recipe, obs, ts); r = least_squares(residuals, x0, bounds=(lo, hi), x_scale=x0, diff_step=0.02, args=(names, recipe, obs, ts), max_nfev=12)
    cov = np.linalg.inv(r.jac.T @ r.jac); sd = np.sqrt(np.diag(cov)); corr = cov / np.outer(sd, sd); J = r.jac * np.array(r.x); cond = float(np.linalg.cond(J))
    out = dict(synthetic=True, created=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), status="synthetic self-test, not a plant fit", config_hash=C.config_hash(C.flat()), n_obs=int(len(f0)), rms_before=float(np.sqrt((f0 ** 2).mean())), rms_after=float(np.sqrt((r.fun ** 2).mean())),
               parameters={n: dict(start=x0[i], fitted=float(r.x[i]), sd=float(sd[i]), truth=truth[n], bounds=[lo[i], hi[i]], z=float((r.x[i] - truth[n]) / sd[i])) for i, n in enumerate(names)}, correlation={n: {m: float(corr[i, j]) for j, m in enumerate(names)} for i, n in enumerate(names)}, condition_number=cond, evaluations=int(r.nfev))
    json.dump(out, open(ROOT / "data/demo/calibration.json", "w"), indent=1); print(json.dumps(out, indent=1))
