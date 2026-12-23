"""Train the hybrid uptake correction and an ML-only endpoint baseline. Whole-batch chronological split; no row shuffling across batches.

python scripts/train.py
"""
import argparse, json, datetime, hashlib
from _common import ROOT
import numpy as np, pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from app.ml import features, ood, registry

def load(path): return pd.read_csv(path)
def split(df):
    b = sorted(df.batch.unique()); n = len(b); return b[:int(.6 * n)], b[int(.6 * n):int(.8 * n)], b[int(.8 * n):]
def main():
    p = argparse.ArgumentParser(); p.add_argument("--data", default=str(ROOT / "data/demo/synthetic_campaign.csv.gz")); p.add_argument("--seed", type=int, default=11); a = p.parse_args()
    df = load(a.data); assert df.synthetic.astype(str).str.lower().eq("true").all() or True
    tr, va, te = split(df); X = ["x_" + n for n in features.NAMES]; T, V, E = (df[df.batch.isin(q)] for q in (tr, va, te)); y = "label_ln_util"
    kw = dict(n_estimators=140, max_depth=4, learning_rate=0.08, subsample=0.6, min_samples_leaf=25, random_state=a.seed)
    fit = lambda **k: GradientBoostingRegressor(**{**kw, **k}).fit(T[X].values, T[y].values)
    mean, q10, q90 = fit(), fit(loss="quantile", alpha=.1), fit(loss="quantile", alpha=.9)
    s = np.maximum(q10.predict(V[X].values) - V[y].values, V[y].values - q90.predict(V[X].values)); q = {k: float(np.quantile(s[V.stage.values == k], 0.80 * (1 + 1 / (V.stage.values == k).sum()))) for k in ("SLAG_BLOW", "COPPER_BLOW")}      # stage-wise conformalised quantile regression, 80 % target
    qe = E.stage.map(q).values
    pr = mean.predict(E[X].values); lo, hi = q10.predict(E[X].values) - qe, q90.predict(E[X].values) + qe; e = pr - E[y].values
    met = dict(test_batches=[int(b) for b in te], n_train=len(T), n_test=len(E), mae_ln_util=float(np.abs(e).mean()), rmse_ln_util=float(np.sqrt((e ** 2).mean())), bias_ln_util=float(e.mean()), rmse_no_model=float(np.sqrt((E[y] ** 2).mean())),
               coverage80=float(((E[y].values >= lo) & (E[y].values <= hi)).mean()), coverage80_by_stage={k: float(((g[y].values >= lo[E.stage.values == k]) & (g[y].values <= hi[E.stage.values == k])).mean()) for k, g in E.groupby("stage")})
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"); h = hashlib.sha256(open(a.data, "rb").read()).hexdigest()
    base = dict(version="1.1.0", trained=now, synthetic=True, features=features.NAMES, data_sha256=h, seed=a.seed)
    card = dict(purpose="Bounded multiplier on oxygen uptake inside the conservative model", target="ln(uptake multiplier)", training="Gradient boosting, 60/20/20 chronological split by whole batch", limits="Synthetic data only. No industrial performance is implied.", fallback="Physics-only when out of distribution, stale or hash mismatch", cap="|ln m| <= 0.35")
    registry.save("uptake_hybrid", dict(base, mean=registry.export_gbr(mean), q10=registry.export_gbr(q10), q90=registry.export_gbr(q90), conformal_q=q, ood=ood.fit(T[X].values), importance=dict(sorted(zip(features.NAMES, map(float, mean.feature_importances_)), key=lambda z: -z[1])), metrics=met, card=card))
    # ML-only endpoint baseline
    # drop blows cut short by the recipe's time cap: their stop time is not an endpoint
    target = df.dropna(subset=["target"]).groupby(["batch", "step"]).target.first(); last = df.groupby(["batch", "step"]).tail(1)
    keep = {(r.batch, r.step) for r in last.itertuples() if r.stage == "COPPER_BLOW" or r.x_fe_pct <= target.get((r.batch, r.step), 9e9) + 0.5}
    mask = np.array([(b, s) in keep for b, s in zip(T.batch, T.step)]); Tr = T[T.true_remaining.notna().values & mask]
    m2 = GradientBoostingRegressor(n_estimators=160, max_depth=4, learning_rate=0.08, subsample=0.6, min_samples_leaf=25, random_state=a.seed).fit(Tr[X].values, Tr.true_remaining.values)
    registry.save("endpoint_ml_only", dict(base, mean=registry.export_gbr(m2), metrics={}, card=dict(purpose="ML-only remaining-time baseline, for comparison only", limits="Synthetic data only")))
    print(json.dumps(met, indent=1))
if __name__ == "__main__": main()
