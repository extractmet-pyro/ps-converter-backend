import copy, pytest
from app.domain import config as C
from app.domain.exceptions import *
from app.estimation.reconciliation import reconcile_matte, compound_fractions
from app.physics.converter import ConverterTwin
from app.integrations.csv_replay import parse

def test_spec_example_assay_reconciles():
    r = reconcile_matte(dict(Cu=55, Fe=20, S=25)); assert sum(r["species"].values()) == pytest.approx(1); assert max(abs(z) for z in r["z"].values()) < 3; assert any(abs(v) > 1e-3 for v in r["adjustment_pct"].values())
@pytest.mark.parametrize("a,code", [(dict(Cu=55, Fe=20), "MISSING_ASSAY"), (dict(Cu=80, Fe=20, S=30), "ASSAY_CLOSURE"), (dict(Cu=58, Fe=17, S=23, Cu2S=70), "MIXED_ASSAY_BASIS"), (dict(Cu=20, Fe=30, S=45), "ASSAY_IRRECONCILABLE"), (dict(Cu=58, Fe=17, S=23, As=0.2), "UNSUPPORTED_ELEMENT")])
def test_bad_assays_are_rejected(a, code):
    with pytest.raises(InvalidInput) as e: reconcile_matte(a)
    assert e.value.reason == code
def test_compound_off_total_rejected():
    with pytest.raises(InvalidInput): compound_fractions(dict(SiO2=80, FeO=5))
def test_plant_profile_without_approved_limits_is_rejected():
    r = C.raw(); p = copy.deepcopy(r["plant"]); p["profile"].update(synthetic=False, approved=True)
    with pytest.raises(ConfigError) as e: C.validate_plant_profile(p, r["limits"])
    assert e.value.reason == "CRITICAL_LIMITS_NOT_APPROVED"
    l = copy.deepcopy(r["limits"]); [v.update(status="plant-approved") for v in l["limits"].values()]; assert C.validate_plant_profile(p, l)
@pytest.mark.parametrize("ov", [{"geometry": {"nope": 1}}, {"xx": {}}, {"geometry": {"shell_inner_diameter_m": 99}}, {"geometry": {"tuyeres_available": 60}}, {"geometry": {"shell_inner_diameter_m": 2.0, "working_lining_m": 0.6}}])
def test_bad_overrides(ov):
    with pytest.raises(ConfigError): C.flat(ov)
def test_every_parameter_has_provenance():
    for s in C.SECTION_FOR:
        for k, v in C.raw()["plant"][s].items(): assert v["unit"] and v["provenance"] and v["status"], (s, k)
def test_capacity_and_mass_rejection():
    t = ConverterTwin(recipe=[], auto=False)
    with pytest.raises(InvalidInput): t.charge_matte(399000)
    with pytest.raises(InvalidInput): t.charge_matte(-5)
    with pytest.raises(InvalidTransition): t.add_solid(100, "silica_flux")
def test_csv_parser():
    ok = "time_s,event,mass_kg\n0,,\n5,,\n5,,\n"; assert len(parse(ok)) == 2
    for bad in ("a,b\n1,2\n", "time_s,event\n5,\n1,\n", "time_s,event\n0,BOOM\n", "time_s,so2_pct\n0,nan\n"):
        with pytest.raises(InvalidInput): parse(bad)
