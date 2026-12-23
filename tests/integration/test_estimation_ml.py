import math, numpy as np, pytest, json
from app.physics.converter import ConverterTwin, BLOW
from app.integrations.synthetic import SyntheticPlant
from app.integrations.csv_replay import ReplayPlant, parse
from app.services.tracker import Tracker
from app.estimation.filter import psd
from app.ml import registry, features, ood
from app.ml.inference import HybridModel, CAP
from app.domain import config as C
from app.domain.exceptions import ConfigError

def track(minutes, util=.92, loss=1.3, fault=None, seed=3, drop=0.0):
    import random; r = random.Random(1); tw = ConverterTwin(); pl = SyntheticPlant(tw, seed, util, loss); pl.fault = fault; tr = Tracker(tw, HybridModel())
    while tw.s.t < minutes * 60 and not tw.done:
        pl.advance(60); m = pl.sensors()
        if r.random() < drop: m = dict(quality="MISSING", so2=None, o2=None, T=None)
        tr.update(m)
    return tw, pl, tr
def test_tracks_hidden_uptake_and_temperature():
    tw, pl, tr = track(170); assert abs(tr.m.T - tw.T) < 15; assert abs(tr.m.matte_pct()["Fe"] - tw.matte_pct()["Fe"]) < 0.8; assert abs(math.log(tr.est.health()["util"] / pl.util_true)) < 0.08
def test_covariance_is_psd_and_corrections_are_booked():
    _, _, tr = track(120, drop=.2); assert np.linalg.eigvalsh(tr.est.P).min() > 0; assert max(abs(r["residual_pct"]) for r in tr.m.element_table()) < 1e-8; assert "estimator_bias" in tr.m.ledger.inn; assert abs(tr.m.energy_table()["residual_pct"]) < 1e-6
def test_failed_analyser_disables_advice():
    tw, _, tr = track(35, fault="analyser_failed"); assert tw.stage in BLOW; h = tr.est.health(); assert not h["ok"] and "GAS_ANALYSER_STALE" in h["flags"]
def test_uncertainty_grows_without_data():
    _, _, a = track(35); _, _, b = track(35, drop=1.0); assert b.est.health()["sd_T_K"] > a.est.health()["sd_T_K"]
def test_late_assay_uses_sample_time():
    _, _, tr = track(60); assert any("innov_fe_kmol" in x and 10 <= x["sample_age_min"] <= 14 for x in tr.est.log)
def test_replay_is_causal():
    rows = parse((C.ROOT / "data/demo/replay_example.csv").read_text()); tw = ConverterTwin(recipe=[], auto=False); p = ReplayPlant(tw, rows); p.advance(1800); assert all(r["time_s"] <= 1800 for r in rows[:p.i]) and rows[p.i]["time_s"] > 1800; assert not p.log
def test_split_is_by_whole_batch():
    import pandas as pd; from scripts.train import split
    a, b, c = split(pd.DataFrame(dict(batch=np.repeat(range(10), 5)))); assert not set(a) & set(b) and not set(b) & set(c) and max(a) < min(b) < min(c)
def test_features_are_causal(full):
    h = full.hist; i = 100; x = features.build(h, i, 44); cut = {k: v[:i + 1] for k, v in h.items()}; assert features.build(cut, i, 44) == x
def test_ml_improves_on_no_model_out_of_sample(): m = registry.load("uptake_hybrid")["metrics"]; assert m["rmse_ln_util"] < 0.4 * m["rmse_no_model"]
def test_ood_and_stale_fall_back_to_physics(full):
    hy = HybridModel(); i = 60; assert hy.predict(full.hist, i, 44, fresh=False)["mult"] == 1.0
    h = {k: list(v) for k, v in full.hist.items()}; h["blast"][i] = 5000; r = hy.predict(h, i, 44); assert not r["active"] and r["mult"] == 1.0 and "OUT_OF_DISTRIBUTION" in r["reasons"]
def test_correction_is_bounded(full):
    hy = HybridModel()
    for i in range(20, 700, 40): assert abs(math.log(hy.predict(full.hist, i, 44)["mult"])) <= CAP + 1e-9
def test_tampered_artifact_is_refused(tmp_path, monkeypatch):
    import shutil; shutil.copytree(registry.DIR, tmp_path / "m"); monkeypatch.setattr(registry, "DIR", tmp_path / "m"); p = tmp_path / "m" / "uptake_hybrid.json"; p.write_text(p.read_text().replace("1.1.0", "1.0.1"))
    with pytest.raises(ConfigError): registry.load("uptake_hybrid")
    assert HybridModel().predict({}, 0, 1)["mult"] == 1.0
