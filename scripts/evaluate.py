"""Held-out comparison: physics-only vs ML-only vs hybrid vs estimator-corrected physics. Re-simulates the held-out batches with the hybrid active.

python scripts/evaluate.py --jobs 2
"""
import argparse, json, math
from _common import ROOT, pmap
import numpy as np, pandas as pd
from app.ml import features, registry
from app.ml.inference import HybridModel
from app.domain import config as C
from app.physics.converter import ConverterTwin
from app.integrations.synthetic import SyntheticPlant
from app.services.tracker import Tracker
from app.estimation.endpoint import time_to_target
from generate_synthetic import scenario

def one(a):
    i, seed = a; sc = scenario(i, seed); cfg = C.flat({"geometry": {"tuyeres_available": sc["tuyeres"]}}); hy = HybridModel(); base = registry.load("endpoint_ml_only")
    tw = ConverterTwin(cfg=cfg, batch_id=f"syn-{i:03d}", recipe=sc["recipe"], lining_T=[1443 + sc["lining"], 1220 + sc["lining"] * .7, 860, 508]); tw.s.accretion = sc["accretion"]
    pl = SyntheticPlant(tw, seed=seed + i, util=sc["util"], loss=sc["loss"]); tr = Tracker(tw, hy); rows = []; k = 0; fut = []
    while not tw.done and tw.s.t < 14 * 3600:
        pl.advance(60); tr.update(pl.sensors()); k += 1
        if tw.stage in ("SLAG_BLOW", "COPPER_BLOW") and k % 12 == 0 and tr.last_ml:
            tgt = tw.recipe[tw.ip].get("until_fe_pct") if tw.stage == "SLAG_BLOW" else tw.cfg["targets"]["blister_s_pct"]; kin = tr.m.P["kin"]; kin["util_mult"] = kin["loss_mult"] = 1.0
            x = features.build(tr.m.hist, len(tr.m.hist["t_min"]) - 1, tr.m.s.n_tuy, 1.0, float(tr.est.z[0]))
            rows.append(dict(batch=i, stage=tw.stage, t=tw.s.t / 60, physics=time_to_target(tr.m, 1.0, tgt), hybrid=time_to_target(tr.m, tr.last_ml["mult"], tgt), estimator=time_to_target(tr.m, tr.est.health()["util"], tgt), ml_only=registry.eval_gbr(base["mean"], x), ml_active=tr.last_ml["active"]))
    # score only blows that reached their quality target; one ended by the recipe's time cap has no true endpoint
    ev = []; h = tw.hist; tg = [x.get("until_fe_pct", x.get("until_s_pct")) for x in tw.recipe if x["op"] in ("slag_blow", "copper_blow")]
    for e, t in zip([e for e in tw.events if e["type"] == "BLOW_STOP"], tg):
        j = max(k for k, m in enumerate(h["t_min"]) if m <= e["t"] / 60 + 1e-6 and h["blast"][k] > 0); slag = h["stage"][j] == "SLAG_BLOW"; v = h["matte_Fe"][j] if slag else h["bulk_S"][j]; ev.append((e["t"] / 60, v is None or v <= t + (0.12 if slag else 0.03)))
    for r in rows: r["true"] = next(((e - r["t"]) if ok else None for e, ok in ev if e >= r["t"] - 1e-6), None)
    bal = max(abs(x["residual_pct"]) for x in tr.m.element_table())
    return rows, bal

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("--jobs", type=int, default=1); p.add_argument("--seed", type=int, default=20260101); a = p.parse_args()
    te = registry.load("uptake_hybrid")["metrics"]["test_batches"]; res = pmap(one, [(i, a.seed) for i in te], a.jobs); d = pd.DataFrame([r for x, _ in res for r in x]).dropna(subset=["true"])
    out = dict(synthetic=True, held_out_batches=te, decision_points=len(d), balance_residual_pct_max=max(b for _, b in res), ml_active_fraction=float(d.ml_active.mean()), methods={})
    for m in ("physics", "ml_only", "hybrid", "estimator"):
        rec = {}
        for st, g in list(d.groupby("stage")) + [("ALL", d)]:
            g = g.dropna(subset=[m]); e = g[m] - g.true; near = g[g.true <= 25]
            w = 5.0; hit = ((near[m] <= 10) & (near.true <= 10)).sum(); fp = ((near[m] <= 10) & (near.true > 10)).sum(); fn = ((near[m] > 10) & (near.true <= 10)).sum()
            rec[st] = dict(n=int(len(g)), mae_min=float(e.abs().mean()), rmse_min=float(np.sqrt((e ** 2).mean())), bias_min=float(e.mean()), within10_precision=float(hit / max(1, hit + fp)), within10_recall=float(hit / max(1, hit + fn)))
        out["methods"][m] = rec
    d.to_csv(ROOT / "data/demo/endpoint_evaluation.csv", index=False, float_format="%.4g"); json.dump(out, open(ROOT / "data/demo/evaluation.json", "w"), indent=1); print(json.dumps(out, indent=1))
