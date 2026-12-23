import json, pathlib, pytest
from app.physics.converter import ConverterTwin
from app.domain import config as C
def _fixed():
    r = [dict(x) for x in C.raw()["plant"]["default_recipe"]]
    for x in r:
        if x["op"] == "slag_blow": x["until_fe_pct"] = -1; x["max_min"] = 40
        if x["op"] == "copper_blow": x["until_s_pct"] = -1; x["max_min"] = 150
    return r
def test_step_refinement():
    """Halving the 2 s step changes key fixed-time outputs by less than 1 %."""
    v = []
    for dt in (2.0, 1.0):
        t = ConverterTwin(recipe=_fixed()); t.run(20 * 3600, dt=dt); p = [x["mass_kg"] for x in t.products]; v.append(p + [t.totals["so2_kg"], t.totals["cu_slag"], max(x for x in t.hist["T_C"] if x) + 273.15])
    for a, b in zip(*v): assert abs(a - b) / abs(b) < 0.01, (a, b)
def test_benchmark_trajectory(full):
    """Frozen reference of the default synthetic batch. Update deliberately with a version bump."""
    f = pathlib.Path(__file__).parent / "reference.json"; cur = dict(t_min=full.s.t / 60, blister_kg=full.products[-1]["mass_kg"], slag_kg=full.totals["slag_out"], S=full.products[-1]["composition_pct"]["S"], O=full.products[-1]["composition_pct"]["O"], so2_kg=full.totals["so2_kg"], model=full.MODEL_VERSION)
    if not f.exists(): f.write_text(json.dumps(cur, indent=1))
    ref = json.loads(f.read_text()); assert ref["model"] == cur["model"]
    for k, v in ref.items():
        if k != "model": assert cur[k] == pytest.approx(v, rel=1e-6), k


def test_no_numerical_chatter(full):
    """Slag chemistry must not zig-zag within a stage (the matte-slag exchange is stiff once FeS is a trace)."""
    H = full.hist
    for key in ("slag_Cu2O", "slag_FeO", "slag_Fe3O4"):
        v = H[key]; rg = max(x for x in v if x is not None) - min(x for x in v if x is not None); flips = 0
        for a, b, c, d in zip(v, v[1:], v[2:], v[3:]):
            if None in (a, b, c, d): continue
            p, q, r = b - a, c - b, d - c
            if p * q < 0 and q * r < 0 and min(abs(p), abs(q), abs(r)) > 0.004 * rg: flips += 1
        assert flips == 0, key


def test_copper_blow_uptake_and_sulfur_hold(full):
    """Literature-backed behaviour: lower uptake in the copper blow; sulfur neither lost nor regained while the blast is off."""
    H = full.hist; e = {s: [H["o2_eff"][i] for i in range(len(H["t_min"])) if H["stage"][i] == s and (H["blast"][i] or 0) > 0] for s in ("SLAG_BLOW", "COPPER_BLOW")}; m = {k: sum(v) / len(v) for k, v in e.items()}
    assert 90 <= m["SLAG_BLOW"] <= 95 and 75 <= m["COPPER_BLOW"] <= 90
    hold = [H["bulk_S"][i] for i in range(len(H["t_min"])) if H["stage"][i] == "ENDPOINT_HOLD"]; assert abs(hold[-1] - hold[0]) < 0.004
    assert 0.01 <= full.products[-1]["composition_pct"]["S"] <= 0.03
