"""Compare the default synthetic batch with published ranges, and one published copper blow with the model. Writes data/demo/literature_benchmark.json.

This is a plausibility check on published numbers. It is not a plant validation: see the 'assumptions' field."""
import json, yaml
from _common import ROOT
from app.physics.converter import ConverterTwin
from app.physics import slag as slagmod
from app.physics.thermo import dh_rxn, h_gas, h_cond, h_solid
from app.physics.reactions import REACTIONS

L = yaml.safe_load((ROOT / "config/literature.yaml").read_text(encoding="utf-8"))

def default_batch():
    t = ConverterTwin(); t.run(20 * 3600); H = t.hist; blow = lambda s: [i for i in range(len(H["t_min"])) if H["stage"][i] == s and (H["blast"][i] or 0) > 0]
    sb, cb = blow("SLAG_BLOW"), blow("COPPER_BLOW"); mean = lambda k, ix: sum(H[k][i] for i in ix if H[k][i] is not None) / max(1, sum(H[k][i] is not None for i in ix)); sk = [p for p in t.products if p["stream"] == "converter slag"]; p = t.products[-1]["composition_pct"]; n = t.cfg["geometry"]["tuyeres_available"]
    sp = t.P["slag"]; settled = lambda ix: [i for i in ix if H["t_min"][i] - H["t_min"][ix[0]] > 5]
    return dict(eta_slag=[mean("o2_eff", sb)], eta_copper=[mean("o2_eff", cb)], blister_s=[p["S"]], blister_o=[p["O"]], fe_sio2=[1 / q["sio2_over_fe"] for q in sk], fe3o4=[q["composition_pct"]["Fe3O4"] for q in sk], cu_slag=[q["cu_total_pct"] for q in sk],
                q_tuyere=[H["blast"][sb[5]] / n, H["blast"][cb[5]] / n], blast=[H["blast"][sb[5]], H["blast"][cb[5]]], enrichment=[H["blast_O2_pct"][sb[5]], H["blast_O2_pct"][cb[5]]], t_mean=[mean("T_C", sb), mean("T_C", cb)], so2=[mean("an_SO2", settled(sb)), mean("an_SO2", settled(cb))],
                mu_1250=[slagmod.viscosity(1523.15, 28.0, 0.0, sp)], dh_fes=[dh_rxn(REACTIONS["R1"]["nu"], 1500.0)], dh_cu2s=[dh_rxn(REACTIONS["R5"]["nu"], 1500.0)])

def copper_blow(cu2s_share, factor=None, ntu=None, T0=1493.0):
    """Blow the white metal of the published cycle to its reported blister sulfur, and count the blast needed."""
    c = L["plant_cycle"]; cu = sum(m * p / 100 for m, p in c["matte"]) * 1000; from app.domain import config as C
    cfg = C.flat(preset="large"); k = cfg["kinetics"]
    if factor: k["ntu_cu_factor"] = factor
    if ntu: k["ntu_ref"] = ntu
    t = ConverterTwin(cfg=cfg, preset="large", recipe=[], auto=False); wm = cu * cu2s_share * 159.152 / 127.092
    t.charge_matte(wm, T0, {"Cu": 79.4, "Fe": 0.4, "S": 20.2}, "matte_demo"); o2 = (0.21 * c["air_nm3"] + c["oxygen_nm3"]) / (c["air_nm3"] + c["oxygen_nm3"]); t.start_blow("copper", c["rate_nm3min"], o2)
    extra = cu * (1 - cu2s_share); loads = [c["cold_t"] * 1000 / 11] * 11; loads[0] += extra; vol = 0.0; T = []; eff = []; nxt = 10.0
    while t.bulk_s_pct() > c["blister_s_pct"] and t.s.t < 8 * 3600:
        if loads and t.s.t / 60 >= nxt: t.add_solid(min(60000, loads.pop(0)), "copper_scrap"); nxt += 20
        r = t.advance(30.0); vol += c["rate_nm3min"] / 2; T.append(t.T - 273.15); eff.append(100 * r["eta"])
    act = c["air_nm3"] + c["oxygen_nm3"]
    return dict(cu2s_share=cu2s_share, blast_nm3=vol, plant_blast_nm3=act, error_pct=100 * (vol / act - 1), minutes=t.s.t / 60, eff_pct=sum(eff) / len(eff), T_start=T[0], T_max=max(T), T_end=T[-1], blister_t=t.mass("metal") / 1000, O_pct=t.metal_pct()["O"], cold_t=c["cold_t"] - sum(loads) / 1000)

def heat_budget(T=1493.15):
    """Can the reported blast heat the reported cold charge? GJ, with every Cu2S from the matte oxidised and clean copper as the cold charge."""
    c = L["plant_cycle"]; cu = sum(m * p / 100 for m, p in c["matte"]) * 1000; o2 = (0.21 * c["air_nm3"] + c["oxygen_nm3"]) / 22.414; n2 = 0.79 * c["air_nm3"] / 22.414; dh = lambda g: h_gas(g, T) - h_gas(g, 338.0)
    rel = -cu / 127.092 * dh_rxn(REACTIONS["R5"]["nu"], T) / 1000; blast = (o2 * dh("O2") + n2 * dh("N2")) / 1000; loss = 1.13e-3 * 60 * (c["air_nm3"] + c["oxygen_nm3"]) / c["rate_nm3min"]; cold = c["cold_t"] * 1000 / 63.546 * (h_cond("Cu", T) - h_solid("Cu", 303.15)) / 1000
    return dict(released_GJ=rel, heating_blast_GJ=blast, losses_GJ=loss, left_GJ=rel - blast - loss, cold_charge_needs_GJ=cold, note="Losses are the model's 1.13 MW from mouth and lining. Blast enters at 338 K.")

def main():
    d = default_batch(); rows = []
    for r in L["ranges"]:
        v = d[r["key"]]; inside = sum(r["low"] - 1e-9 <= round(x, 3) <= r["high"] + 1e-9 for x in v); rows.append({**r, "model": v, "status": "inside" if inside == len(v) else "partly inside" if inside else "outside", "sources": [L["sources"][s]["cite"] for s in r["src"]], "access": ["full" if L["sources"][s]["access"] == "full" else "extract" for s in r["src"]]})
    wm = L["plant_cycle"]["white_metal_pct"]; share = (wm["S"] / wm["Cu"]) / (32.06 / 127.092)
    cu = sum(m * p / 100 for m, p in L["plant_cycle"]["matte"]) * 1000 / 127.092; o2 = (0.21 * L["plant_cycle"]["air_nm3"] + L["plant_cycle"]["oxygen_nm3"]) / 22.414
    out = dict(checked=L["checked"], model=ConverterTwin.MODEL_VERSION, ranges=rows, sources=L["sources"], unsupported=L["unsupported"],
               plant_cycle=dict(heat_budget=heat_budget(), name=L["plant_cycle"]["name"], source=L["sources"]["lennartsson"], white_metal_sulfur_share=share, implied_eff_pct=[100 * cu * share / o2, 100 * cu / o2], blister_t=L["plant_cycle"]["blister_t"], runs=dict(all_cu_as_cu2s=copper_blow(1.0), sulfur_as_assayed=copper_blow(share)),
                                
                                assumptions=["Vessel size is not reported; the 'large' preset was used", "Starting temperature 1220 C is assumed", "All matte copper reaches the copper blow", "Cold charge is treated as clean copper in eleven equal loads", "Pb, Zn, residual slag and the 7 t of copper-blow slag are ignored", "The slag blows were not compared because matte Fe and S were not reported"]))
    (ROOT / "data/demo/literature_benchmark.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    for r in rows: print(f"{r['name']:38s} {[round(x, 3) for x in r['model']]!s:28s} {r['low']}-{r['high']} {r['unit']:8s} {r['status']}")
    print({k: round(v, 1) for k, v in out["plant_cycle"]["heat_budget"].items() if k != "note"}); print({a: {q: round(z, 1) for q, z in b.items()} for a, b in out["plant_cycle"]["runs"].items()})

if __name__ == "__main__": main()
