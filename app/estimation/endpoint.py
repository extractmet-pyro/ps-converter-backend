"""Endpoint prediction: rolls the physics forward at three uptake levels and reports a time distribution, not a timer."""
import math
from ..physics import solver
from ..physics.species import M_FES, M_CU2S, B_S, MW_V, B_CU, B_O

def fe_pct(n):
    m = n[0] * MW_V[0] + n[1] * MW_V[1]
    return 100 * n[1] * 55.845 / m if m > 1 else 0.0
def bulk_s(n):
    m = n[0] * MW_V[0] + n[1] * MW_V[1] + n[2] * 63.546 + n[3] * 32.06 + n[4] * 15.999
    return 100 * (n[0] + n[1] + n[3]) * 32.06 / m if m > 1 else 0.0
def blister_o(n):
    m = n[2] * 63.546 + n[3] * 32.06 + n[4] * 15.999
    return 100 * n[4] * 15.999 / m if m > 1 else 0.0

def _feeds(tw, slag):
    """Metered solids continuing at the present rate: (rate kg/min, slot vector per kg, enthalpy per kg, pool, seconds to continue)."""
    out = []; p = tw.cfg["policy"]
    for rate, mat, pool, dur in ((tw.ctl["flux"] if slag else 0.0, tw.flux_mat, "h_flux", 1e9), (tw.ctl["coolant"], p["slag_blow_coolant"] if slag else p["coolant_material"], "h_cool", 1e9 if slag else 900.0)):
        if rate > 0:
            add, h, _, _ = tw._solid(1.0, mat, ""); out.append((rate, [(i, v) for i, v in enumerate(add) if v], h, pool, dur))
    return out

def time_to_target(tw, util, target, max_min=300, dt=20.0):
    """Minutes to reach the stage quality target at constant present blast and metered additions."""
    st = tw.s.copy(); u, _, _ = tw._blast(); kin = tw.P["kin"]; b = kin["util_mult"]; kin["util_mult"] = b * util
    slag = tw.stage == "SLAG_BLOW"; t = 0.0; f = fe_pct if slag else bulk_s; prev = f(st.n); feeds = _feeds(tw, slag)
    try:
        while t < max_min * 60:
            if prev <= target: return t / 60
            h = (3 * dt if prev > 4 * target + 1.5 else dt) if slag else (3 * dt if prev > 3.0 else dt if prev > 0.9 else 6.0)
            for rate, add, hh, pool, dur in feeds:
                if t < dur:
                    m = rate * h / 60
                    for i, v in add: st.n[i] += v * m
                    setattr(st, pool, getattr(st, pool) + hh * m)
            solver.step(st, u, h, tw.P); t += h; prev = f(st.n)
        return None
    except Exception: return None
    finally: kin["util_mult"] = b

def _phi(z): return 0.5 * (1 + math.erf(z / math.sqrt(2)))

def predict(tw, sd_util=0.05, util=1.0, extra_sd_min=1.0):
    if tw.stage not in ("SLAG_BLOW", "COPPER_BLOW") or tw.ctl["flow"] <= 0: return None
    slag = tw.stage == "SLAG_BLOW"; target = tw.cfg["targets"]["slag_blow_fe_pct" if slag else "blister_s_pct"]
    if slag and tw.auto and tw.ip < len(tw.recipe): target = tw.recipe[tw.ip].get("until_fe_pct", target)
    k = 1.28 * max(0.02, sd_util)
    mid = time_to_target(tw, util, target); lo = time_to_target(tw, util * math.exp(k), target); hi = time_to_target(tw, util * math.exp(-k), target)
    if mid is None: return dict(kind="iron" if slag else "sulfur", target=target, remaining_min=None, reason="target not reached within the look-ahead at present blast")
    lo = mid if lo is None else lo; hi = hi if hi is not None else mid * 1.3
    sd = math.hypot(max(0.05, (hi - lo) / 2.56), extra_sd_min)
    out = dict(kind="iron" if slag else "sulfur", target=target, target_unit="wt% Fe in matte" if slag else "wt% S in bath", remaining_min=mid, p10_min=max(0.0, mid - 1.28 * sd), p90_min=mid + 1.28 * sd, sd_min=sd,
               p_complete_5min=_phi((5 - mid) / sd), p_complete_10min=_phi((10 - mid) / sd), current=fe_pct(tw.s.n) if slag else bulk_s(tw.s.n))
    if not slag:
        o = blister_o(tw.s.n); out.update(blister_o=o, overblow_risk=_phi((o - tw.cfg["targets"]["blister_o_max_pct"]) / 0.12) if mid < 6 else 0.0, underblow_if_stopped_now=1 - _phi((0.5 - mid) / sd))
    return out

def diagnose_so2(blowing, an_so2_slope, an_o2_slope, flow_ok, quality, sulfide_kmol):
    """Separate true sulfur depletion from interruption, leakage or an analyser fault."""
    if quality != "GOOD": return "ANALYSER_FAULT_OR_POOR_SAMPLE"
    if not blowing or not flow_ok: return "BLAST_INTERRUPTED"
    if an_so2_slope < -0.15 and an_o2_slope > 0.10: return "SULFUR_DEPLETION" if sulfide_kmol < 60 else "UPTAKE_LOSS_OR_LEAKAGE"
    if an_so2_slope < -0.15: return "DILUTION_OR_HOOD_CHANGE"
    return "NORMAL"
