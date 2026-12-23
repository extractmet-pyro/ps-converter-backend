"""Receding-horizon controller: SciPy SLSQP on the reduced-order rollout, constraint back-off from a scenario ensemble,
only the first block is offered as advice. Never writes to an actuator."""
import math, time, uuid
import numpy as np
from scipy.optimize import minimize
from .prediction import Predictor
from .objective import cost
from .constraints import evaluate

class Deadline(Exception): pass
class Cancelled(Exception): pass

def bounds_for(tw):
    L = tw.cfg["limits"]; sc = tw.flow_scale(); slag = tw.stage == "SLAG_BLOW"
    b = [(L["blast_flow_nm3min"]["min"] * sc, L["blast_flow_nm3min"]["max"] * sc), (L["o2_fraction"]["min"], L["o2_fraction"]["max"]),
         (0.0, L["flux_rate_kgmin"]["max"] * sc if slag else 0.0), (0.0, L["coolant_rate_kgmin"]["max"] * sc)]
    ramp = [L["blast_flow_nm3min"]["ramp_per_min"] * sc, L["o2_fraction"]["ramp_per_min"], L["flux_rate_kgmin"]["ramp_per_min"] * sc, L["coolant_rate_kgmin"]["ramp_per_min"] * sc]
    return b, ramp

def solve(tw, sd_util=0.03, deadline_s=None, cancel=None, progress=None, ml=None, T_ref=None):
    cfg = tw.cfg; M = cfg["mpc"]; t0 = time.perf_counter(); dl = deadline_s or M["deadline_s"]; sc = tw.flow_scale(); pred = Predictor(tw, M["internal_dt_s"])
    dur = [60.0 * x for x in M["block_min"][:M["horizon_blocks"]]]; nb = len(dur); bnd, ramp = bounds_for(tw)
    if not pred.slag:
        left = (tw.s.n[0] + tw.s.n[1])
        if left < cfg["policy"]["coolant_cutoff_sulfide_kmol"] * sc: bnd[3] = (0.0, 0.0)
    lo = np.array([b[0] for b in bnd]); hi = np.array([b[1] for b in bnd]); act = [i for i in range(4) if hi[i] - lo[i] > 1e-9]; span = np.where(hi - lo > 1e-9, hi - lo, 1.0)
    u0 = (tw.ctl["flow"], tw.ctl["o2"], tw.ctl["flux"] if pred.slag else 0.0, tw.ctl["coolant"])
    fill = tw.fill(); tg = cfg["targets"]
    refs = dict(T_ref=T_ref or tg["temp_target_K"], T_band=M["terminal_T_band_K"], ratio=tg["sio2_fe_target"], o_max=tg["blister_o_max_pct"], mt_max=tg["magnetite_max_pct"], horizon_min=sum(dur) / 60, o2_scale=0.25 * 650 * sc * sum(dur) / 60, move_scale=[60 * sc, 0.02, 80 * sc, 120 * sc])
    if tw.T > refs["T_ref"] + refs["T_band"] or tw.T < refs["T_ref"] - refs["T_band"]: refs["T_band"] = abs(tw.T - refs["T_ref"]) + 5.0
    nfev = [0]; cache = {}
    def mv(z):
        z = z.reshape(nb, len(act)); out = []
        for k in range(nb):
            v = lo.copy()
            v[act] = lo[act] + np.clip(z[k], 0, 1) * span[act]; out.append(tuple(float(a) for a in v))
        return out
    def sim(z):
        key = z.tobytes()
        if key in cache: return cache[key]
        if cancel and cancel(): raise Cancelled()
        if time.perf_counter() - t0 > dl: raise Deadline()
        nfev[0] += 1; m = mv(z); r = pred.rollout(m, dur); J, parts = cost(r, m, u0, cfg, pred, refs); cache[key] = (r, J, parts, m); return cache[key]
    # warm start: hold present controls, clipped to the envelope and first-move ramp
    zc = np.clip((np.array(u0) - lo) / span, 0, 1)[act]; z0 = np.tile(zc, nb)
    rl = np.array(ramp)[act] / span[act] * 1.0        # one minute of ramp per move
    A = []
    for k in range(nb):
        for j in range(len(act)):
            row = np.zeros(nb * len(act)); row[k * len(act) + j] = 1
            if k: row[(k - 1) * len(act) + j] = -1
            A.append((row, zc[j] if k == 0 else 0.0, rl[j] * (1.0 if k == 0 else M["block_min"][k - 1])))
    AM = np.array([a[0] for a in A]); c0 = np.array([a[1] for a in A]); rr = np.array([a[2] for a in A])
    u_env = all(lo[i] - 1e-6 <= u0[i] <= hi[i] + 1e-6 for i in range(4))
    margin = M["temp_margin_K"]; status = None; best = None; msg = ""; it = 0; scen = []
    def cons(z): return np.array([c["g"] for c in evaluate(sim(z)[0], cfg, sc, fill, margin, refs, pred.slag)])
    try:
        zs = z0; base = sim(z0)
        for rnd in range(2):
            res = minimize(lambda z: sim(z)[1], zs, jac="2-point", method="SLSQP", bounds=[(0, 1)] * len(z0), options=dict(maxiter=M["max_iter"], ftol=2e-3, eps=0.02), constraints=[dict(type="ineq", fun=cons), dict(type="ineq", fun=lambda z: rr - (AM @ z - c0)), dict(type="ineq", fun=lambda z: rr + (AM @ z - c0))])
            it += int(res.nit); z = np.clip(res.x, 0, 1)
            if progress: progress(0.45 * (rnd + 1), f"optimisation pass {rnd + 1}")
            m = mv(z); scen = []
            for s in M["scenarios"]:
                r = pred.rollout(m, dur, util=s["util"] * (1 - 0.5 * sd_util if s["util"] < 1 else 1 + 0.5 * sd_util if s["util"] > 1 else 1), loss=s["loss"]); scen.append((s, r, evaluate(r, cfg, sc, fill, 0.0, refs, pred.slag)))
            worst = min(c["margin"] for s, r, cs in scen for c in cs if c["name"].startswith("Bath temperature")); viol = [c for s, r, cs in scen for c in cs if c["g"] < -1e-3 and not c["name"].startswith("Terminal")]
            nomviol = [c for c in evaluate(sim(z)[0], cfg, sc, fill, 0.0, refs, pred.slag) if c["g"] < -1e-3]
            best = (z, m, sim(z), scen, viol, nomviol, res)
            if not viol: break
            margin += max(2.0, -worst + 2.0); zs = z
        z, m, (r, J, parts, _), scen, viol, nomviol, res = best
        ramp_ok = bool(np.all(np.abs(AM @ z - c0) <= rr + 1e-3))
        if nomviol or not ramp_ok: status = "INFEASIBLE_NOW" if not (cfg["limits"]["bath_temperature_K"]["min"] <= tw.T <= cfg["limits"]["bath_temperature_K"]["max"]) else "INFEASIBLE_PREDICTED"
        elif viol: status = "FEASIBLE_NOMINAL_ONLY"
        else: status = "OPTIMAL" if res.success else "FEASIBLE_SUBOPTIMAL"
        msg = str(res.message)
    except Deadline: status, msg = "TIMEOUT", f"no answer inside {dl:.0f} s"
    except Cancelled: status, msg = "CANCELLED", "cancelled by user"
    el = time.perf_counter() - t0
    out = dict(id=str(uuid.uuid4()), algorithm="SLSQP single shooting, move blocking, ensemble back-off", status=status, message=msg, solve_time_s=el, deadline_s=dl, evaluations=nfev[0], iterations=it, t_min=tw.s.t / 60, stage=tw.stage, internal_dt_s=M["internal_dt_s"], horizon_min=sum(dur) / 60, model_version=tw.MODEL_VERSION, current=dict(zip(("flow", "o2", "flux", "coolant"), u0)), actionable=False, inputs_in_envelope=u_env)
    if status in ("TIMEOUT", "CANCELLED"): return out
    ok = status in ("OPTIMAL", "FEASIBLE_SUBOPTIMAL"); hold = base[0]
    table = []
    for i, c in enumerate(evaluate(r, cfg, sc, fill, 0.0, refs, pred.slag)):
        w = min((cs[i] for s, _, cs in scen), key=lambda q: q["margin"]); table.append(dict(name=c["name"], unit=c["unit"], limit=c["limit"], nominal=c["value"], worst=w["value"], worst_margin=w["margin"], binding=w["g"] < 0.1, satisfied=w["g"] >= -1e-3 and not (c["name"] == "Bath temperature, maximum" and w["value"] > c["limit"]) and not (c["name"] == "Bath temperature, minimum" and w["value"] < c["limit"])))
    for j, nm, key in ((0, "Blast flow", "flow"), (1, "Oxygen fraction", "o2"), (2, "Flux rate", "flux"), (3, "Coolant rate", "coolant")):
        if j in act:
            v = m[0][j]; at = "upper" if v > hi[j] - 0.01 * span[j] else "lower" if v < lo[j] + 0.01 * span[j] else None
            rmp = abs(v - u0[j]) > 0.98 * ramp[j]
            if at or rmp: table.append(dict(name=f"{nm}: " + (f"{at} bound" if at else "ramp limit"), unit="", limit=hi[j] if at == "upper" else lo[j] if at == "lower" else ramp[j], nominal=v, worst=v, worst_margin=0.0, binding=True, satisfied=True))
    dom = sorted(parts.items(), key=lambda q: -q[1]); Ts = [x[1]["T"] for x in scen]; n = min(len(x) for x in Ts)
    out.update(actionable=ok, objective=J, objective_parts=parts, hold_objective=base[1], recommended=dict(zip(("flow", "o2", "flux", "coolant"), m[0])), plan=[dict(zip(("flow", "o2", "flux", "coolant"), x), minutes=d / 60) for x, d in zip(m, dur)], constraints=table, dominant=[k for k, _ in dom[:3]], scenarios=[dict(name=s["name"], T_end=r2["T"][-1], end_min=r2["end"]) for s, r2, _ in scen],
               prediction=dict(t=r["t"], T_C=[x - 273.15 for x in r["T"]], T_lo_C=[min(x[i] for x in Ts) - 273.15 for i in range(n)], T_hi_C=[max(x[i] for x in Ts) - 273.15 for i in range(n)], fe=r["fe"], s=r["s"], o=r["o"], ratio=r["ratio"], mt=r["mt"], gas=r["gas"], end_min=r["end"]),
               hold=dict(t=hold["t"], T_C=[x - 273.15 for x in hold["T"]], fe=hold["fe"], s=hold["s"], ratio=hold["ratio"], mt=hold["mt"], end_min=hold["end"]), targets=dict(T_C=refs["T_ref"] - 273.15, quality=pred.target, ratio=refs["ratio"]))
    out["rationale"] = rationale(out, u0, m[0], tw, r, hold)
    return out

def rationale(o, u0, m, tw, r, hold):
    t = []; d = [b - a for a, b in zip(u0, m)]; ref = o["targets"]["T_C"]
    t.append(f"Bath is {tw.T - 273.15:.0f} °C against a {ref:.0f} °C reference; holding present settings gives {hold['T'][-1] - 273.15:.0f} °C at the end of the horizon, the plan gives {r['T'][-1] - 273.15:.0f} °C.")
    L = tw.cfg["limits"]["bath_temperature_K"]
    if not L["min"] <= tw.T <= L["max"]: t.append(f"The bath is {'above' if tw.T > L['max'] else 'below'} its limit. This advice aims to bring it back; follow the site procedure for an excursion first.")
    if abs(d[3]) > 10: t.append(f"{'Raise' if d[3] > 0 else 'Cut'} coolant by {abs(d[3]):.0f} kg/min to {'absorb' if d[3] > 0 else 'conserve'} heat.")
    if abs(d[2]) > 5 and r["ratio"][-1]: t.append(f"Move flux by {d[2]:+.0f} kg/min; slag SiO2/Fe ends at {r['ratio'][-1]:.2f}.")
    if abs(d[0]) > 5: t.append(f"Blast {d[0]:+.0f} Nm³/min.")
    if abs(d[1]) > 0.002: t.append(f"Oxygen {100 * d[1]:+.1f} vol% points.")
    b = [c["name"] for c in o["constraints"] if c["binding"]]
    t.append("Binding: " + ", ".join(b) + "." if b else "No constraint is binding.")
    return t
