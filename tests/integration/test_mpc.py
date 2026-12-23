import pytest
from app.physics.converter import ConverterTwin
from app.control import mpc, guards
from app.control.prediction import Predictor
from app.control.scheduling import schedule
from app.domain import config as C
def at(minute, **k): t = ConverterTwin(**k); t.run(minute * 60); return t
def test_feasible_case_respects_everything():
    t = at(30); o = mpc.solve(t, deadline_s=60); assert o["status"] in ("OPTIMAL", "FEASIBLE_SUBOPTIMAL") and o["actionable"]; L = t.cfg["limits"]; r = o["recommended"]
    assert L["blast_flow_nm3min"]["min"] <= r["flow"] <= L["blast_flow_nm3min"]["max"]; assert .21 <= r["o2"] <= .29; c = o["current"]
    for k, l in (("flow", "blast_flow_nm3min"), ("o2", "o2_fraction"), ("flux", "flux_rate_kgmin"), ("coolant", "coolant_rate_kgmin")): assert abs(r[k] - c[k]) <= L[l]["ramp_per_min"] * 1.01 + 1e-6
    assert all(x["satisfied"] for x in o["constraints"]); assert o["objective"] <= o["hold_objective"] + 1e-6; assert len(o["plan"]) == 4
def test_only_metered_variables_are_proposed(): o = mpc.solve(at(30), deadline_s=60); assert set(o["recommended"]) == {"flow", "o2", "flux", "coolant"}
def test_no_flux_advice_in_copper_blow(): o = mpc.solve(at(300), deadline_s=60); assert o["recommended"]["flux"] == 0
def test_timeout_suppresses(): o = mpc.solve(at(30), deadline_s=0.05); assert o["status"] == "TIMEOUT" and not o["actionable"] and "recommended" not in o
def test_cancel(): o = mpc.solve(at(30), cancel=lambda: True); assert o["status"] == "CANCELLED" and not o["actionable"]
def test_infeasible_is_reported():
    t = at(30); t.cfg = {**t.cfg, "limits": {**t.cfg["limits"], "acid_plant": {**t.cfg["limits"]["acid_plant"], "max_flow_nm3min": 200}}}; o = mpc.solve(t, deadline_s=60); assert o["status"].startswith("INFEASIBLE") and not o["actionable"]
OKH = dict(ok=True, flags=[])
@pytest.mark.parametrize("kw,code", [(dict(acid_ok=False), "ACID_PLANT_PERMISSIVE"), (dict(hood_ok=False), "HOOD_PERMISSIVE"), (dict(interlocks_ok=False), "INTERLOCK_DENIED"), (dict(data_fresh=False), "STALE_DATA"), (dict(failure="X"), "MODEL_FAILURE")])
def test_guards(kw, code): assert code in [x["code"] for x in guards.check(at(30), OKH, **kw)]
def test_guard_blocks_when_not_blowing(): assert guards.check(at(2), OKH)[0]["code"] == "NOT_BLOWING"
def test_internal_model_matches_high_fidelity():
    t = at(30); p = Predictor(t, 20.0); c = t.ctl; m = [(c["flow"], c["o2"], 90.0, 300.0)]; r = p.rollout(m, [1200.0], stop=False); u = ConverterTwin.load(t.dump()); u.auto = False; u.recipe = []; u.cool_mat = "solid_returns"; u.set_controls(flux=90.0, coolant=300.0, log=False); u.advance(1200); assert r["T"][-1] == pytest.approx(u.T, abs=4); assert r["fe"][-1] == pytest.approx(u.matte_pct()["Fe"], abs=.12)
def test_schedule_relieves_gas_conflict():
    prof = [(1500.0, 10.0)] * 24; s = schedule(prof, 2, 2000.0, matte_ready_min=(0, 0)); assert max(s["naive_gas_nm3min"]) == 3000 and max(s["gas_nm3min"]) <= 2000 and s["feasible"]


def test_hot_bath_gets_recovery_advice():
    """A bath already above its limit must still get a feasible plan that ends cooler, and the reason must say so."""
    t = at(30); n = t.s.n; from app.physics.thermo import CP_V
    t.s.h_bath += sum(n[i] * CP_V[i] for i in range(15)) * (1565.0 - t.T); assert t.T > t.cfg["limits"]["bath_temperature_K"]["max"]
    o = mpc.solve(t, deadline_s=60); assert o["actionable"], o["status"]
    assert o["prediction"]["T_C"][-1] < t.T - 273.15 and "above its limit" in " ".join(o["rationale"])
    assert not next(c for c in o["constraints"] if c["name"] == "Bath temperature, maximum")["satisfied"]
