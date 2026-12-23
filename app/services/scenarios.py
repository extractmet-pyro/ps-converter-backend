"""Named demonstration scenarios. Each returns batch-creation options; none is an operating instruction."""
from ..domain import config as C
def _r(): return [dict(x) for x in C.raw()["plant"]["default_recipe"]]
def _assay(cu, fe, s):
    r = _r()
    for x in r:
        if x["op"] == "charge_matte": x["assay_pct"] = dict(Cu=cu, Fe=fe, S=s)
    return r
def _ins(r, before, item):
    k = next(i for i, x in enumerate(r) if x["op"] == before); r.insert(k, item); return r
def _low_grade():
    """Low-grade matte releases more heat: air blast only and a weighed cold-matte charge with each flux addition."""
    out = []
    for x in _assay(45.0, 27.0, 24.6):
        if x["op"] == "slag_blow": x.update(o2=0.21, flow=520, max_min=110)
        if x["op"] == "copper_blow": x["o2"] = 0.24
        out.append(x)
        if x["op"] == "flux": out.append(dict(op="coolant", mass_kg=[16000, 13000, 10000][min(2, sum(y['op'] == 'coolant' for y in out))], material="cold_matte"))
    return out
def _flow(k):
    r = _r()
    for x in r:
        if "flow" in x: x["flow"] = round(x["flow"] * k); x["max_min"] = round(x["max_min"] / k)
        if x["op"] == "copper_blow": x["o2"] = 0.265
    return r
def _interrupt():
    r = _r(); k = next(i for i, x in enumerate(r) if x["op"] == "copper_blow"); a = dict(r[k]); a["max_min"] = 70; r[k:k + 1] = [a, dict(op="interrupt", minutes=25, reason="blower trip (scenario)"), dict(r[k])]; return r
def _premature():
    r = _r()
    for x in r:
        if x["op"] == "copper_blow": x["until_s_pct"] = 0.9
    return r
def _over():
    r = _r()
    for x in r:
        if x["op"] == "copper_blow": x["until_s_pct"] = 0.0005; x["max_o2_pct"] = 1.4
    return r
def _low_flux():
    r = _r()
    for x in r:
        if x["op"] == "flux": x["material"] = "silica_flux_low"
    return r
SC = {
    "standard": dict(label="Standard cycle", note="Three slag blows, one copper blow, 58 % Cu matte", f=lambda: dict(recipe=_r())),
    "low_grade": dict(label="Low matte grade", note="45 % Cu matte: more slag, more heat", f=lambda: dict(recipe=_low_grade())),
    "high_grade": dict(label="High matte grade", note="68 % Cu matte: short slag stage, tight heat balance", f=lambda: dict(recipe=_assay(68.0, 8.4, 21.2))),
    "heat_deficit": dict(label="Heat deficit", note="Cold lining and high heat loss", f=lambda: dict(recipe=_r(), lining_T=[1173, 980, 700, 440], plant=dict(loss=1.9))),
    "high_magnetite": dict(label="High magnetite", note="Low-grade flux and weak magnetite reduction", f=lambda: dict(recipe=_low_flux(), overrides=dict(kinetics=dict(w_feo=0.12, k7=0.0015)), flux_material="silica_flux_low")),
    "partial_tuyeres": dict(label="Partial tuyere availability", note="30 of 46 tuyeres open", f=lambda: dict(recipe=_flow(0.72), overrides=dict(geometry=dict(tuyeres_available=30)), accretion=0.35)),
    "interrupted": dict(label="Interrupted copper blow", note="25 min blower trip after 70 min", f=lambda: dict(recipe=_interrupt())),
    "analyser_drift": dict(label="SO2 analyser drift", note="Reading decays by up to 2.5 vol%", f=lambda: dict(recipe=_r(), plant=dict(fault="analyser_drift"))),
    "analyser_failed": dict(label="Gas analyser failed", note="No SO2 or O2 reading: advice must stop", f=lambda: dict(recipe=_r(), plant=dict(fault="analyser_failed"))),
    "acid_unavailable": dict(label="Acid plant unavailable", note="Permissive absent: blowing and advice are blocked", f=lambda: dict(recipe=_r(), acid_ok=False)),
    "premature_endpoint": dict(label="Premature copper endpoint", note="Blow stops at 0.9 % S", f=lambda: dict(recipe=_premature())),
    "overblow": dict(label="Overblown copper", note="Blow continues to 1.4 % O", f=lambda: dict(recipe=_over())),
}
def listing(): return [dict(id=k, label=v["label"], note=v["note"]) for k, v in SC.items()]
def get(k): return SC[k]["f"]()
