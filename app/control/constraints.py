"""Hard constraints evaluated on a rollout: g >= 0 means satisfied. All limits come from config/limits.yaml."""
def _avg(v, k=3):
    """One-minute moving mean at the 20 s internal step: the acid plant sees mixed gas, not a single solver step."""
    v = v[1:]; return [sum(v[max(0, i - k + 1):i + 1]) / len(v[max(0, i - k + 1):i + 1]) for i in range(len(v))][min(k - 1, len(v) - 1):]

def evaluate(r, cfg, sc, geo_fill, margin=0.0, refs=None, slag=True):
    L = cfg["limits"]; a = L["acid_plant"]; T = r["T"][1:]; g = []; gas, so2, o2o = _avg(r["gas"]), _avg(r["so2"]), _avg(r["o2out"])
    def add(name, val, lim, slackv, unit, scale): g.append(dict(name=name, value=val, limit=lim, margin=slackv, unit=unit, g=slackv / scale))
    lo, hi, t0 = L["bath_temperature_K"]["min"], L["bath_temperature_K"]["max"], r["T"][0]
    top = hi - margin                                                                        # a bath already too hot may still be brought back:
    room = top - max(T) if t0 <= top else min(t0 + 6.0 - max(T), t0 - 0.5 - T[-1])           # it may overshoot by 6 K while controls ramp, and must end cooler
    add("Bath temperature, maximum", max(T), hi, room, "K", 20)
    eff = min(lo + margin, t0 - 0.0 if t0 < lo + margin else lo + margin)                      # a cold start may not get colder
    add("Bath temperature, minimum", min(T), lo, min(T) - eff + (1.5 if t0 < lo + margin else 0), "K", 20)
    add("Hood gas to acid plant", max(gas), a["max_flow_nm3min"] * sc, a["max_flow_nm3min"] * sc - max(gas), "Nm³/min", 200 * sc)
    add("Hood SO2, maximum", max(so2), a["max_so2_pct"], a["max_so2_pct"] - max(so2), "vol%", 3)
    add("Hood O2, minimum", min(o2o), a["min_o2_pct"], min(o2o) - a["min_o2_pct"], "vol%", 3)
    if refs: add("Terminal temperature band", T[-1], refs["T_ref"], refs["T_band"] - abs(T[-1] - refs["T_ref"]), "K", 20)
    return g
