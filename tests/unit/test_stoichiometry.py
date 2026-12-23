import numpy as np, pytest
from hypothesis import given, settings, strategies as st
from app.physics import reactions as R, thermo as T, solver, species as S
from app.physics.converter import ConverterTwin, build_params
from app.domain import config as C
from app.physics import gas

def test_AN_zero_for_every_reaction():
    _, _, A, N = R.matrices(); assert np.abs(A @ N).max() == 0
def test_overall_reactions_are_sums_of_integrated_steps():
    add = lambda *t: {k: sum(c * R.REACTIONS[r]["nu"].get(k, 0) for r, c in t) for k in {k for r, _ in t for k in R.REACTIONS[r]["nu"]}}
    nz = lambda d: {k: v for k, v in d.items() if v}
    assert nz(add(("R11", 1), ("R9", 1))) == R.REACTIONS["R6"]["nu"]; assert nz(add(("R11", 2), ("R12", 1))) == R.REACTIONS["R8"]["nu"]
def test_FeS_hand_fixture():
    m = S.MW; assert m["FeS"] == pytest.approx(87.905); assert 1.5 * m["O2"] == pytest.approx(47.997); assert m["FeO"] == pytest.approx(71.844); assert m["SO2"] == pytest.approx(64.058)
    assert m["FeS"] + 1.5 * m["O2"] == pytest.approx(m["FeO"] + m["SO2"], abs=1e-9)
def test_Cu2S_hand_fixture():
    m = S.MW; assert m["Cu2S"] == pytest.approx(159.152); assert 2 * m["Cu"] == pytest.approx(127.092); assert m["Cu2S"] + m["O2"] == pytest.approx(2 * m["Cu"] + m["SO2"], abs=1e-9)
def test_janaf_anchor_values():
    # NIST-JANAF rows: FeS(l) dfG(1600 K) route check through species functions; SO2 formation at 298.15 K
    assert T.h_gas("SO2", 298.15) == pytest.approx(-296.84, abs=0.01); assert T.h_gas("H2O", 298.15) == pytest.approx(-241.83, abs=0.01); assert T.h_cond("FeS", 1600) == pytest.approx(15.57, abs=1e-6); assert T.h_cond("Cu2O", 1600) == pytest.approx(-0.21, abs=1e-6)
def test_gibbs_signs_and_iron_preference():
    for t in (1423, 1473, 1573):
        assert T.dg0(R.REACTIONS["R1"]["nu"], t) / 1.5 < T.dg0(R.REACTIONS["R3"]["nu"], t) / 1.5 < 0     # FeS oxidises before Cu2S per mole O2
        assert T.dg0(R.REACTIONS["R4"]["nu"], t) < 0; assert T.dg0(R.REACTIONS["R10"]["nu"], t) < -100
def _state(P, T0=1500.0, **k):
    s = solver.State(); s.n_tuy = 44
    for a, v in k.items(): s.n[S.IDX[a.replace("__", ".")]] = v
    s.h_bath = solver.bath_enthalpy(s.n, T0); return s
P = build_params(C.flat())
def _u(q=600.0, x=0.21):
    a, o = gas.blast_split(q, x, .95); g = gas.blast_molar(a, o, .95, 0.0); return dict(gas=g, h_gas=gas.gas_enthalpy(g, 338.0), q=q, tilt=0.0, covered=False)
OFF = dict(gas=[0.0] * 5, h_gas=0.0, q=0.0, tilt=45, covered=False)
def _el(s): return S.element_kg(s.n) + S.element_kg_gas(s.gas_out) - S.element_kg_gas(s.gas_in) + S.element_kg(s.dust) - np.array([15.999 * s.refr_mgo if e == "O" else 24.305 * s.refr_mgo if e == "Mg" else 0 for e in S.ELEMENTS])
@settings(max_examples=60, deadline=None)
@given(st.floats(0, 900), st.floats(0, 700), st.floats(0, 900), st.floats(0, 300), st.floats(0, 60), st.floats(0, 250), st.floats(0, 40), st.floats(1423, 1573), st.floats(0.21, 0.29), st.sampled_from([0.5, 2.0, 10.0, 30.0]))
def test_property_conservation_and_positivity(cu2s, fes, cu, feo, mt, sio2, cu2o, T0, x, dt):
    s = _state(P, T0, matte__Cu2S=cu2s, matte__FeS=fes, metal__Cu=cu, slag__FeO=feo, slag__Fe3O4=mt, slag__SiO2=sio2, slag__Cu2O=cu2o)
    if sum(s.n) < 50: return
    e0 = _el(s)
    for _ in range(6): solver.step(s, _u(x=x), dt, P)
    assert np.abs(_el(s) - e0).max() <= 1e-6 * max(1, e0.max()); assert min(s.n) >= -1e-12
def test_oxygen_starved_and_shared_budget():
    s = _state(P, matte__Cu2S=500, matte__FeS=400, slag__FeO=100, slag__SiO2=40); u = _u(100.0); r = solver.step(s, u, 5.0, P); assert sum(r["alloc"]) <= u["gas"][0] + 1e-12; assert r["gas"][0] >= 0
def test_no_blast_produces_no_oxidation():
    s = _state(P, matte__Cu2S=500, matte__FeS=400); f = s.n[S.M_FES]; solver.step(s, OFF, 10.0, P); assert s.n[S.M_FES] == pytest.approx(f, rel=1e-12); assert s.gas_out[2] == 0
def test_zero_inventory_vessel(): s = solver.State(); r = solver.step(s, OFF, 10.0, P); assert r["T"] is None
def test_isolated_copper_sulfide():
    s = _state(P, matte__Cu2S=700); cu0 = 1400
    for _ in range(200): solver.step(s, _u(), 5.0, P)
    assert _el(s)[0] / 63.546 == pytest.approx(cu0, rel=1e-10); assert s.n[S.B_CU] > 50
def test_no_metal_layer_without_metal(full):
    h = full.hist; i = h["stage"].index("SLAG_BLOW") + 20; assert h["metal_kg"][i] == 0 and h["blister_S"][i] is None
def test_no_double_route(): # a Cu2S extent goes through R5 or R3, never both: O2 booked = 1.5 R1 + .5 R2 + 1.5 R3 + R5 + .5 R11
    s = _state(P, matte__Cu2S=600, metal__Cu=300, slag__FeO=20)
    for _ in range(50): solver.step(s, _u(), 4.0, P)
    e = s.ext; assert s.gas_in[0] - s.gas_out[0] == pytest.approx(1.5 * e["R1"] + .5 * e["R2"] + 1.5 * e["R3"] + e["R5"] + .5 * e["R11"], rel=1e-9)
