import math, pytest, numpy as np
from app.physics import solver, thermal, thermo as T, species as S, gas
from app.physics.geometry import Geometry
from app.physics.converter import ConverterTwin, build_params
from app.domain import config as C
from tests.unit.test_stoichiometry import _state, _u, OFF

def test_adiabatic_reaction_fixture():
    """Hand check: 1 kmol FeS + 1.5 kmol O2 at 1500 K. Enthalpy change equals -dH once; no separate reaction heat term."""
    a = T.h_cond("FeS", 1500) + 1.5 * T.h_gas("O2", 1500); b = T.h_cond("FeO", 1500) + T.h_gas("SO2", 1500); assert b - a == pytest.approx(-483.8, abs=0.5)
def test_closed_adiabatic_energy():
    cfg = C.flat(); P = build_params(cfg); P["th"].update(h_wet_blow=0, h_wet_idle=0, eps_cavity=0, h_gas_blow=0, h_gas_idle=0, eps_melt=0, h_mouth=0); P["kin"].update(dust_g_nm3=0, k_wear=0)
    s = _state(P, matte__Cu2S=500, matte__FeS=300, slag__FeO=50, slag__SiO2=30); h0 = s.h_bath
    for _ in range(100): solver.step(s, _u(), 5.0, P)
    assert s.heat["lining_out"] == pytest.approx(0, abs=1e-6); assert s.h_bath - h0 == pytest.approx(s.heat["blast_in"] - s.heat["offgas_out"], rel=1e-9)
def test_full_batch_ledgers(full):
    e = full.energy_table(); assert abs(e["residual_pct"]) < 1e-6; assert abs(e["lining"]["residual_MJ"]) < 1e-3 * e["lining"]["stored"]
    for r in full.element_table(): assert abs(r["residual_kg"]) < 1e-3 and abs(r["residual_pct"]) < 1e-6
def test_no_blast_cooling_and_coolant_demand():
    P = build_params(C.flat()); s = _state(P, 1520, matte__Cu2S=700, matte__FeS=200)
    for _ in range(60): solver.step(s, OFF, 30.0, P)
    assert solver.bath_temperature(s.n, s.h_bath) < 1520
    t = ConverterTwin(recipe=[], auto=False); t.charge_matte(90000); t.start_blow("slag", 620, 0.22); t.advance(1200); u = ConverterTwin.load(t.dump()); u.last = t.last
    u.add_solid(5000, "solid_returns"); t.advance(900); u.advance(900); assert u.T < t.T - 15
def test_hotter_feed_gives_hotter_bath():
    a, b = ConverterTwin(recipe=[], auto=False), ConverterTwin(recipe=[], auto=False); a.charge_matte(90000, 1453); b.charge_matte(90000, 1503); assert b.T - a.T == pytest.approx(50, abs=2)
def test_temperature_root_consistency():
    n = [0.0] * S.N; n[0], n[1], n[5] = 500, 300, 100
    for t in (1300, 1500, 1700): assert solver.bath_temperature(n, solver.bath_enthalpy(n, t)) == pytest.approx(t, abs=1e-8)
def test_segment_geometry():
    g = Geometry(C.flat()["geometry"])
    for f in (0.05, 0.2, 0.5, 0.8): h = g.level(f * g.volume); assert g.seg_fraction(h / g.d) == pytest.approx(f, abs=2e-4)
    assert g.level(0.5 * g.volume) == pytest.approx(g.r, abs=2e-3); assert g.level(0.1 * g.volume) > 0.1 * g.d          # not linear in volume
    assert g.tuyere_height(60) > g.tuyere_height(0); assert g.lip_height(60) < g.lip_height(0)
def test_lining_node_conservation():
    cfg = C.flat(); g = Geometry(cfg["geometry"]); b = thermal.build(cfg["geometry"], cfg["thermal"], g); tn = [1400.0, 1100.0, 800.0, 480.0]; e0 = sum(c * t for c, t in zip(b["c"], tn)); qi = qo = 0
    for _ in range(500): a, o, _, _ = thermal.lining_step(b, cfg["thermal"], 1500.0, tn, 40.0, 0.0, 20.0, True, 303.0); qi += a * 20; qo += o * 20
    assert sum(c * t for c, t in zip(b["c"], tn)) - e0 == pytest.approx(qi - qo, rel=1e-6)
def test_thicker_lining_loses_less():
    r = []
    for lw in (0.25, 0.45):
        cfg = C.flat({"geometry": {"working_lining_m": lw}}); g = Geometry(cfg["geometry"]); b = thermal.build(cfg["geometry"], cfg["thermal"], g); tn = [1300.0, 1000.0, 700.0, 450.0]
        for _ in range(20000): _, o, _, _ = thermal.lining_step(b, cfg["thermal"], 1500.0, tn, 40.0, 0.0, 60.0, True, 303.0)
        r.append(o)
    assert r[0] > r[1]
def test_blast_and_capture_balance():
    a, o = gas.blast_split(600, 0.25, .95); g = gas.blast_molar(a, o, .95, 10); assert a + o == pytest.approx(600); dry = sum(g) - g[3]; assert g[0] / dry == pytest.approx(0.25, abs=1e-3)
    out, fug, tc = gas.capture(g, 1500, .9, 1.2, 300); tot = sum(g); assert sum(out) + sum(fug) == pytest.approx(tot * 2.2); assert fug[1] == pytest.approx(.1 * g[1]); assert 300 < tc < 1500
