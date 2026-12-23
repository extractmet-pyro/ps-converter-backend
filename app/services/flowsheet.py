"""Plant flowsheet on a one-converter-cycle basis: Cu, Fe and S close exactly around each unit. Upstream and downstream units are
steady-state, illustrative balances (not models of those furnaces); converter streams come from the live batch."""
CONC = dict(Cu=0.285, Fe=0.275, S=0.315, SiO2=0.075)
from ..physics.species import MW_V

def build(tw):
    t = tw.element_table(); E = {r["element"]: r for r in t}; M = tw.totals["matte"] / 1000 or 1e-9; g = lambda e, d, k: E[e][d].get(k, 0.0) / 1000
    mCu, mFe, mS = (g(e, "inputs", "matte") for e in ("Cu", "Fe", "S")); sl_cu = 0.012          # flash slag at 1.2 % Cu
                                                                                        # concentrate C, slag S:  Cu: .285 C = mCu + .012 S ; Fe: .275 C = mFe + .40 S
    S = (CONC["Fe"] * mCu / CONC["Cu"] - mFe) / (0.40 - CONC["Fe"] * sl_cu / CONC["Cu"]) if mCu else 0.0; S = max(S, 0.0); Cc = (mCu + sl_cu * S) / CONC["Cu"]
    s_gas = CONC["S"] * Cc - mS - 0.008 * S; so2_f = s_gas * 64.058 / 32.06
    cap = tw.cfg["blast"]["capture_fraction"]; so2_c = tw.totals["so2_kg"] / 1000; acid = (0.985 * so2_f + cap * so2_c) * 0.997 * 98.072 / 64.058
    b = [p for p in tw.products if p["stream"] == "blister copper"]; bt = sum(p["mass_kg"] for p in b) / 1000; bcu = sum(p["elements_kg"]["Cu"] for p in b) / 1000
    csl = tw.totals["slag_out"] / 1000; csl_cu = g("Cu", "outputs", "slag"); rec = 0.92 * (csl_cu + sl_cu * S)
    U = [dict(id="feed", name="Concentrate + flux", streams=dict(concentrate_t=Cc, Cu_pct=28.5, Fe_pct=27.5, S_pct=31.5)),
         dict(id="flash", name="Flash smelting furnace", streams=dict(matte_t=M, matte_Cu_pct=100 * mCu / M, slag_t=S, SO2_t=so2_f)),
         dict(id="converter", name="Peirce-Smith converter", streams=dict(matte_in_t=M, flux_t=tw.totals["flux"] / 1000, coolant_t=tw.totals["coolant"] / 1000, oxygen_t=tw.s.gas_in[0] * 32 / 1000, slag_out_t=csl, blister_t=bt, SO2_t=so2_c, dust_t=sum(d * w for d, w in zip(tw.s.dust, MW_V)) / 1000)),
         dict(id="slagclean", name="Slag cleaning", streams=dict(slag_in_t=S + csl, Cu_in_t=sl_cu * S + csl_cu, Cu_recovered_t=rec, discard_Cu_t=sl_cu * S + csl_cu - rec)),
         dict(id="anode", name="Anode furnace", streams=dict(blister_in_t=bt, anode_t=bcu / 0.995 if bcu else 0.0, anode_Cu_pct=99.5)),
         dict(id="gas", name="Gas cleaning", streams=dict(SO2_converter_captured_t=cap * so2_c, SO2_fugitive_t=(1 - cap) * so2_c)),
         dict(id="acid", name="Acid plant", streams=dict(SO2_in_t=0.985 * so2_f + cap * so2_c, H2SO4_t=acid))]
    chk = {e: 100 * (CONC[e] * Cc - x - y) / max(CONC[e] * Cc, 1e-9) for e, x, y in (("Cu", mCu, sl_cu * S), ("Fe", mFe, 0.40 * S), ("S", mS, 0.008 * S + s_gas))}
    return dict(basis="one converter cycle, cumulative", units=U, closure_pct=chk, note="Flash furnace, slag cleaning, anode furnace and acid plant are illustrative steady balances. SO2 generated, captured and fugitive are separate; no stack emission is inferred.")
