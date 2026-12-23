"""Generate the synthetic training campaign. Every row is synthetic=true. Labels are ground truth from the hidden plant model.

python scripts/generate_synthetic.py --batches 60 --seed 20260101 --jobs 2
"""
import argparse, csv, gzip, json, random
from _common import ROOT, pmap
from app.domain import config as C
from app.physics.converter import ConverterTwin
from app.integrations.synthetic import SyntheticPlant
from app.services.tracker import Tracker
from app.ml import features
from app.estimation.endpoint import time_to_target

def scenario(i, seed):
    """Batch i of the campaign. Conditions drift slowly with i, so a chronological split is a real test."""
    r = random.Random(seed * 1000 + i); cu = r.uniform(50, 64); d = i / 60
    fe = max(4.0, (79.86 - cu) / 79.86 * 63.53 * 0.985); s = 20.15 * cu / 79.86 + 36.47 * (1 - cu / 79.86); s = s * r.uniform(0.985, 0.998)
    n = r.choice([44, 44, 43, 42, 40, 38, 36]); qs = r.uniform(0.93, 1.07) * min(1.0, n / 41)
    rec = [dict(x) for x in C.raw()["plant"]["default_recipe"]]
    for x in rec:
        if x["op"] == "charge_matte": x["mass_kg"] = round(x["mass_kg"] * r.uniform(0.92, 1.06)); x["assay_pct"] = dict(Cu=round(cu, 2), Fe=round(fe, 2), S=round(s, 2)); x["T_K"] = r.uniform(1463, 1503)
        if "flow" in x: x["flow"] = round(x["flow"] * qs); x["o2"] = round(min(0.27, x["o2"] + r.uniform(-0.004, 0.018)), 4)
    if r.random() < 0.25: k = next(j for j, x in enumerate(rec) if x["op"] == "copper_blow"); rec.insert(k, dict(op="hold", minutes=r.randint(5, 25)))
    return dict(recipe=rec, tuyeres=n, util=r.uniform(0.94, 1.06) - 0.03 * d, loss=r.uniform(0.85, 1.3), accretion=r.uniform(0.03, 0.35), lining=r.uniform(-40, 40))

def run(a):
    i, seed = a; sc = scenario(i, seed); cfg = C.flat({"geometry": {"tuyeres_available": sc["tuyeres"]}})
    tw = ConverterTwin(cfg=cfg, batch_id=f"syn-{i:03d}", recipe=sc["recipe"], lining_T=[1443 + sc["lining"], 1220 + sc["lining"] * .7, 860, 508]); tw.s.accretion = sc["accretion"]
    pl = SyntheticPlant(tw, seed=seed + i, util=sc["util"], loss=sc["loss"]); tr = Tracker(tw); rows = []; k = 0; ends = {}
    while not tw.done and tw.s.t < 14 * 3600:
        pl.advance(60); tr.update(pl.sensors()); k += 1
        if tw.stage in ("SLAG_BLOW", "COPPER_BLOW") and tr.m.mass("matte") + tr.m.mass("metal") > 500:
            h = tr.m.hist; j = len(h["t_min"]) - 1; x = features.build(h, j, tr.m.s.n_tuy, 1.0, float(tr.est.z[0]))
            row = dict(batch=i, t_min=tw.s.t / 60, stage=tw.stage, step=tw.ip, label_ln_util=__import__("math").log(pl.util_true), true_T=tw.T - 273.15)
            row.update({"x_" + n: v for n, v in zip(features.NAMES, x)})
            if k % 12 == 0:      # physics look-ahead at nominal uptake, from the ESTIMATED state
                tr.m.P["kin"]["util_mult"] = 1.0; tr.m.P["kin"]["loss_mult"] = 1.0
                tgt = tw.recipe[tw.ip].get("until_fe_pct") if tw.stage == "SLAG_BLOW" else tw.cfg["targets"]["blister_s_pct"]
                row["phys_remaining"] = time_to_target(tr.m, 1.0, tgt); row["est_util"] = tr.est.health()["util"]; row["est_remaining"] = time_to_target(tr.m, row["est_util"], tgt); row["target"] = tgt
            rows.append(row)
    ev = [e for e in tw.events if e["type"] == "BLOW_STOP"]; st = [e for e in tw.events if e["type"] == "BLOW_START"]
    for r in rows:
        e = next((e["t"] / 60 for e in ev if e["t"] / 60 >= r["t_min"] - 1e-6), None); r["true_remaining"] = e - r["t_min"] if e else None
    return rows

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("--batches", type=int, default=60); p.add_argument("--seed", type=int, default=20260101); p.add_argument("--jobs", type=int, default=1); p.add_argument("--out", default=str(ROOT / "data/demo/synthetic_campaign.csv.gz")); a = p.parse_args()
    res = pmap(run, [(i, a.seed) for i in range(a.batches)], a.jobs); rows = [r for b in res for r in b]
    keys = ["synthetic", "batch", "t_min", "stage", "step", "label_ln_util", "true_T", "true_remaining", "phys_remaining", "est_util", "est_remaining", "target"] + ["x_" + n for n in features.NAMES]
    with gzip.open(a.out, "wt", newline="") as f:
        w = csv.DictWriter(f, keys); w.writeheader()
        for r in rows: w.writerow({k: ("true" if k == "synthetic" else (f"{r[k]:.5g}" if isinstance(r.get(k), float) else r.get(k, ""))) for k in keys})
    json.dump(dict(synthetic=True, seed=a.seed, batches=a.batches, rows=len(rows), label="ln of hidden uptake multiplier (ground truth)", noise="SO2 0.18 vol%, O2 0.25 vol%, T 6 K every 5 min, Fe assay 0.20 wt% released after 12 min"), open(ROOT / "data/demo/synthetic_campaign.json", "w"), indent=1)
    print(f"{len(rows)} rows from {a.batches} batches -> {a.out}")
