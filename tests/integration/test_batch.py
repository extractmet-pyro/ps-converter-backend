import json, pytest
from app.physics.converter import ConverterTwin, BLOW
from app.domain.exceptions import *
from app.domain import config as C
from app.services import scenarios

def test_full_cycle_sequence(full):
    assert full.done; e = [x["type"] for x in full.events]; assert e.count("MATTE_CHARGE") == 3 and e.count("SLAG_SKIM") == 3 and e.count("BLISTER_TAP") == 1; ts = [x["t"] for x in full.events]; assert ts == sorted(ts); assert [x["seq"] for x in full.events] == list(range(1, len(ts) + 1))
def test_blister_quality_and_heel(full):
    b = full.products[-1]; assert b["composition_pct"]["Cu"] > 99; assert b["composition_pct"]["S"] <= 0.05; assert 500 < full.mass("metal") < 5000
def test_idempotent_events():
    t = ConverterTwin(recipe=[], auto=False); a = t.charge_matte(50000, key="k1"); m = t.mass("matte"); b = t.charge_matte(50000, key="k1"); assert a["seq"] == b["seq"] and t.mass("matte") == m
def test_illegal_transitions():
    t = ConverterTwin(recipe=[], auto=False)
    with pytest.raises(InvalidTransition): t.start_blow("slag", 600, .22)
    t.charge_matte(90000)
    for f in (lambda: t.tap(.9), lambda: t.stop_blow(), lambda: t._goto("BLISTER_TAP")):
        with pytest.raises(InvalidTransition): f()
def test_skim_conserves_and_separates_entrainment():
    t = ConverterTwin(recipe=[], auto=False); t.charge_matte(90000); t.start_blow("slag", 620, .22); t.set_controls(flux=100, log=False); t.advance(1800); t.stop_blow("HOLD"); s0 = t.mass("slag") + t.mass("entrained"); t.skim(.8); p = t.products[-1]
    assert t.mass("slag") > 0.19 * s0 * 0.9; assert p["cu_total_pct"] == pytest.approx(p["cu_oxidic_pct"] + p["cu_entrained_pct"], rel=0.06); assert max(abs(r["residual_pct"]) for r in t.element_table()) < 1e-8
def test_interrupt_keeps_inventories():
    t = ConverterTwin(recipe=[], auto=False); t.charge_matte(90000); t.start_blow("slag", 620, .22); t.advance(900); f = t.s.n[1]; o = t.totals["o2_nm3"]; t.stop_blow("INTERRUPTED", "trip"); t.advance(600); assert t.s.n[1] == pytest.approx(f, rel=.02); assert t.totals["o2_nm3"] == o; t.start_blow("slag", 620, .22); t.advance(60); assert t.totals["o2_nm3"] > o
def test_checkpoint_restart_is_exact():
    a = ConverterTwin(); a.run(5400); b = ConverterTwin.load(json.loads(json.dumps(a.dump()))); a.run(1800); b.last = None; b.run(1800); assert b.T == pytest.approx(a.T, abs=0.6); assert b.s.n[1] == pytest.approx(a.s.n[1], rel=5e-3); assert max(abs(r["residual_pct"]) for r in b.element_table()) < 1e-8
def test_determinism(): a, b = ConverterTwin(), ConverterTwin(); a.run(7200); b.run(7200); assert a.s.n == b.s.n and a.s.h_bath == b.s.h_bath
def test_metallurgical_tendencies(full):
    h = full.hist; sb = [i for i, s in enumerate(h["stage"]) if s == "SLAG_BLOW"]; cb = [i for i, s in enumerate(h["stage"]) if s == "COPPER_BLOW"]
    first = [i for i in sb if h["t_min"][i] < 50]; assert h["matte_Fe"][first[-1]] < h["matte_Fe"][first[5]] - 4; assert h["matte_Cu"][first[-1]] > h["matte_Cu"][first[5]] + 5; assert max(h["metal_kg"][i] for i in first) < 50     # iron first, no metal
    assert h["o2_FeS"][first[10]] > 5 * h["o2_Cu2S_net"][first[10]]; assert h["bulk_S"][cb[-1]] < 0.05 < h["bulk_S"][cb[5]]
def test_overblow_raises_oxide():
    r = scenarios.get("overblow")["recipe"]; t = ConverterTwin(recipe=r); t.run(20 * 3600); n = ConverterTwin(); n.run(20 * 3600); assert t.products[-1]["composition_pct"]["O"] > 2 * n.products[-1]["composition_pct"]["O"]; assert t.products[-1]["composition_pct"]["S"] < n.products[-1]["composition_pct"]["S"]
def test_grade_effect_on_slag():
    m = {}
    for k in ("low_grade", "high_grade"): t = ConverterTwin(recipe=scenarios.get(k)["recipe"]); t.run(20 * 3600); m[k] = t.totals["slag_out"]; assert max(abs(r["residual_pct"]) for r in t.element_table()) < 1e-6
    assert m["low_grade"] > 1.5 * m["high_grade"]
@pytest.mark.parametrize("p", list(C.presets()))
def test_every_vessel_size_closes(p):
    t = ConverterTwin(preset=p); t.run(24 * 3600); assert t.done; assert t.products[-1]["composition_pct"]["Cu"] > 98.5; assert max(abs(r["residual_pct"]) for r in t.element_table()) < 1e-6; T = [x for x in t.hist["T_C"] if x]; assert max(T) < 1330
def test_analyser_lags_true_gas(full):
    h = full.hist; i = next(k for k in range(1, len(h["stage"])) if h["stage"][k] == "SLAG_BLOW" and h["stage"][k - 1] != "SLAG_BLOW"); assert h["an_SO2"][i + 1] < 0.8 * h["hood_SO2"][i + 1]; assert h["an_SO2"][i + 12] == pytest.approx(h["hood_SO2"][i + 12], rel=.1)
