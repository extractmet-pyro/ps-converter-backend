"""KPIs, reconciliation and exports (JSON, CSV, XLSX, printable HTML). Bases are stated next to every ratio."""
import csv, html, io, math
from datetime import datetime, timezone
from ..domain import config as C
from ..physics.species import N, MW_V, MW_G, ELEMENTS

def kpis(tw):
    E = {r["element"]: r for r in tw.element_table()}; T = tw.totals; bl = [p for p in tw.products if p["stream"] == "blister copper"]; bt = sum(p["mass_kg"] for p in bl) / 1000; metal = bt or tw.mass("metal") / 1000
    cu = E["Cu"]; cin = cu["initial"] + cu["total_in"]; f = E["Fe"]; s = E["S"]; d = lambda a, b: a / b if b and b > 1e-9 else None; h = tw.hist
    q = lambda k: 0.5 * sum((h[k][i] + h[k][i - 1]) * (h["t_min"][i] - h["t_min"][i - 1]) * 60 for i in range(1, len(h["t_min"]))) / 1000 if len(h["t_min"]) > 1 else 0.0     # GJ
    cu_sl = cu["outputs"].get("slag", 0.0); cu_du = cu["outputs"].get("dust", 0.0); cu_bl = cu["outputs"].get("blister", 0.0); g = lambda name, v, u, basis: dict(name=name, value=v, unit=u, basis=basis)
    return [g("Cycle time", tw.s.t / 60, "min", "batch clock"), g("Active blow time", tw.s.blow_s / 60, "min", "blast on"), g("Blister tapped", bt, "t", "tapped metal"), g("Productivity", d(bt, tw.s.t / 3600), "t/h", "tapped metal / cycle time"),
            g("Copper recovery to blister", 100 * d(cu_bl, cin) if cin else None, "%", "Cu in tapped metal / (heel + all Cu inputs)"), g("Copper retained in vessel", 100 * d(cu["inventory"], cin) if cin else None, "%", "final inventory / (heel + all Cu inputs)"), g("Copper to slag", 100 * d(cu_sl, cin) if cin else None, "%", "Cu in skimmed slag / (heel + all Cu inputs)"), g("Copper to dust", 100 * d(cu_du, cin) if cin else None, "%", "Cu in dust / (heel + all Cu inputs)"),
            g("Copper loss", d(cu_sl + cu_du, metal), "kg/t", "slag + dust Cu per t blister"), g("Iron removal", h["fe_removal"][-1], "%", "1 - FeS iron left / all Fe inputs"), g("Sulfur to gas", h["s_removal"][-1], "%", "S in off-gas / all S inputs"),
            g("Specific oxygen", d(T["o2_nm3"], metal), "Nm³/t", "all O2 in blast per t blister"), g("Added oxygen", d(T["ox_nm3"], metal), "Nm³/t", "industrial O2 stream per t blister"), g("Oxygen efficiency", 100 * (1 - tw.s.gas_out[0] / tw.s.gas_in[0]) if tw.s.gas_in[0] else None, "%", "reacted / blown O2"),
            g("Flux", d(T["flux"], metal), "kg/t", "wet flux per t blister"), g("Coolant", d(T["coolant"], metal), "kg/t", "scrap and returns per t blister"), g("Slag", d(T["slag_out"], metal), "kg/t", "skimmed slag per t blister"), g("SO₂ generated", d(T["so2_kg"], metal), "kg/t", "at the converter mouth"),
            g("Reaction heat", d(q("q_reaction_MW"), metal), "GJ/t", "released by oxidation; not purchased energy"), g("External fuel", 0.0, "GJ/t", "no burner configured"), g("Peak temperature", max([x for x in h["T_C"] if x is not None], default=None), "°C", "bath"), g("Refractory wear", 1000 * tw.s.wear, "mm", "area-mean proxy, not a measurement")]

def heat_summary(tw):
    """Sensible-basis heat flows (GJ), integrated from the trajectory, for the Sankey."""
    h = tw.hist; t = h["t_min"]; q = lambda k: 0.5 * sum((h[k][i] + h[k][i - 1]) * (t[i] - t[i - 1]) * 60 for i in range(1, len(t))) / 1000 if len(t) > 1 else 0.0
    out = dict(reaction=q("q_reaction_MW"), blast=q("q_blast_MW"), offgas=q("q_offgas_MW"), mouth=q("q_mouth_MW"), lining=q("q_lining_MW"), shell=q("q_shell_MW"))
    out["bath_coolant_products"] = out["reaction"] + out["blast"] - out["offgas"] - out["mouth"] - out["lining"]; return out

def material_table(tw):
    inp = [dict(t_min=f["t"] / 60, stream=f["stream"], material=f["material"], mass_kg=f["mass_kg"], T_C=f["T_K"] - 273.15, composition_pct=f["assay_pct"], adjustment_pct=f.get("adjustment_pct")) for f in tw.feeds]
    batch = {}; 
    for f in tw.feeds: batch[f["stream"]] = batch.get(f["stream"], 0) + f["mass_kg"]
    for k, m in (("flux", tw.flux_mat), ("coolant", tw.cool_mat)):
        d = tw.totals[k] - batch.get(k, 0)
        if d > 1: inp.append(dict(t_min=None, stream=k + " (metered during blow)", material=m if k == "flux" else "solid returns / copper scrap", mass_kg=d, T_C=30.0, composition_pct=tw.materials[m]["assay_pct"] if k == "flux" else None))
    gi = tw.s.gas_in; tot = sum(gi); mg = MW_G
    if tot: inp.append(dict(t_min=None, stream="blast", material="air + industrial oxygen", mass_kg=sum(a * b for a, b in zip(gi, mg)), T_C=tw.cfg["blast"]["blast_temperature_K"] - 273.15, composition_pct={k: 100 * v / tot for k, v in zip(("O2", "N2", "SO2", "H2O", "Ar"), gi) if v}, basis="vol%"))
    out = [dict(t_min=p["t"] / 60, stream=p["stream"], mass_kg=p["mass_kg"], T_C=p["T_K"] - 273.15, composition_pct=p["composition_pct"], cu_total_pct=p.get("cu_total_pct"), cu_oxidic_pct=p.get("cu_oxidic_pct"), cu_entrained_pct=p.get("cu_entrained_pct"), sio2_over_fe=p.get("sio2_over_fe")) for p in tw.products]
    go = tw.s.gas_out; tot = sum(go)
    if tot: out.append(dict(t_min=None, stream="off-gas (converter mouth)", mass_kg=sum(a * b for a, b in zip(go, mg)), T_C=None, composition_pct={k: 100 * v / tot for k, v in zip(("O2", "N2", "SO2", "H2O", "Ar"), go) if v}, basis="vol%"))
    du = sum(tw.s.dust[i] * MW_V[i] for i in range(N))
    if du > 0.1: out.append(dict(t_min=None, stream="dust", mass_kg=du, T_C=None, composition_pct=dict(Cu=100 * (2 * tw.s.dust[0] + tw.s.dust[2]) * 63.546 / du, Fe=100 * tw.s.dust[1] * 55.845 / du, S=100 * (tw.s.dust[0] + tw.s.dust[1]) * 32.06 / du)))
    held = []
    for ph, lab, comp in (("matte", "matte / white metal", tw.matte_pct()), ("metal", "blister", tw.metal_pct()), ("slag", "slag", (tw.slag_comp() or {}).get("wt"))):
        m = tw.mass(ph) + (tw.mass("entrained") if ph == "slag" else 0)
        if m > 1: held.append(dict(stream=f"in vessel: {lab}", mass_kg=m, T_C=tw.T - 273.15 if tw.T else None, composition_pct=comp))
    und = tw.mass("flux") + tw.mass("coolant")
    if und > 1: held.append(dict(stream="in vessel: undissolved solids", mass_kg=und, T_C=None, composition_pct=None))
    mi = sum(x["mass_kg"] for x in inp); mo = sum(x["mass_kg"] for x in out); mh = sum(x["mass_kg"] for x in held); mw = tw.s.refr_mgo * 40.304
    return dict(inputs=inp, outputs=out, held=held, totals=dict(inputs_kg=mi, outputs_kg=mo, held_kg=mh, lining_MgO_kg=mw, closure_kg=mi + mw - mo - mh, closure_pct=100 * (mi + mw - mo - mh) / mi if mi else 0.0))

def cost(tw, rates):
    """Only with user-supplied unit rates. rates: {item: price per unit}, currency, date."""
    T = tw.totals; q = dict(oxygen_nm3=T["ox_nm3"], flux_t=T["flux"] / 1000, blast_air_1000nm3=T["air_nm3"] / 1000, coolant_t=T["coolant"] / 1000)
    lines = [dict(item=k, quantity=v, rate=rates[k], cost=v * rates[k]) for k, v in q.items() if k in rates and rates[k] is not None]
    return dict(lines=lines, total=sum(x["cost"] for x in lines), missing_rates=[k for k in q if k not in rates])

def report(tw, meta):
    return dict(meta=dict(meta, generated_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), synthetic=True, model_version=tw.MODEL_VERSION, config_hash=C.config_hash(tw.cfg), disclaimer="Synthetic demonstration. Not a plant record, not an operating instruction."),
                kpis=kpis(tw), materials=material_table(tw), elements=tw.element_table(), energy=tw.energy_table(), heat=heat_summary(tw), events=tw.events, stages=tw.stage_log, geometry=tw.cfg["geometry"], targets=tw.cfg["targets"])

def to_csv(tw):
    f = io.StringIO(); w = csv.writer(f); ks = list(tw.hist); w.writerow(["synthetic"] + ks)
    for i in range(len(tw.hist["t_min"])): w.writerow(["true"] + [("" if tw.hist[k][i] is None else (f"{tw.hist[k][i]:.6g}" if isinstance(tw.hist[k][i], float) else tw.hist[k][i])) for k in ks])
    return f.getvalue()

def _safe(v):
    """Neutralise spreadsheet formula injection in user-supplied strings."""
    return "'" + v if isinstance(v, str) and v[:1] in "=+-@" else v
def to_xlsx(tw, meta):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.chart import ScatterChart, Reference, Series
    r = report(tw, meta); wb = Workbook(); hf = Font(bold=True, color="FFFFFF"); fill = PatternFill("solid", fgColor="7A3B1D")
    def sheet(name, head, rows, widths=None):
        ws = wb.create_sheet(name); ws.append(head)
        for c in ws[1]: c.font = hf; c.fill = fill
        for row in rows: ws.append([_safe(x) if not isinstance(x, float) or math.isfinite(x) else None for x in row])
        ws.freeze_panes = "A2"
        for i, _ in enumerate(head): ws.column_dimensions[ws.cell(1, i + 1).column_letter].width = (widths or {}).get(i, 18)
        return ws
    wb.remove(wb.active); j = lambda c: ", ".join(f"{k} {v:.2f}" for k, v in (c or {}).items() if v is not None)
    sheet("Summary", ["Item", "Value", "Unit", "Basis"], [[k, str(v), "", ""] for k, v in r["meta"].items()] + [[k["name"], k["value"], k["unit"], k["basis"]] for k in r["kpis"]], {0: 30, 1: 34, 3: 50})
    m = r["materials"]; sheet("Materials", ["Direction", "Time min", "Stream", "Material", "Mass kg", "T °C", "Composition (wt%, gases vol%)"], [["IN", x["t_min"], x["stream"], x["material"], x["mass_kg"], x["T_C"], j(x["composition_pct"])] for x in m["inputs"]] + [["OUT", x["t_min"], x["stream"], "", x["mass_kg"], x["T_C"], j(x["composition_pct"])] for x in m["outputs"]] + [["HELD", None, x["stream"], "", x["mass_kg"], x["T_C"], j(x["composition_pct"])] for x in m["held"]], {2: 30, 3: 30, 6: 90})
    si = sorted({k for e in r["elements"] for k in e["inputs"]}); so = sorted({k for e in r["elements"] for k in e["outputs"]})
    sheet("Element balance", ["Element", "Initial kg"] + ["IN " + k for k in si] + ["OUT " + k for k in so] + ["Inventory kg", "Residual kg", "Residual %"], [[e["element"], e["initial"]] + [e["inputs"].get(k, 0.0) for k in si] + [e["outputs"].get(k, 0.0) for k in so] + [e["inventory"], e["residual_kg"], e["residual_pct"]] for e in r["elements"]])
    en = r["energy"]; sheet("Energy balance", ["Term", "MJ (absolute enthalpy basis)"], [["Initial", en["initial"]]] + [["IN " + k, v] for k, v in en["inputs"].items()] + [["OUT " + k, v] for k, v in en["outputs"].items()] + [["Inventory", en["inventory"]], ["Residual", en["residual_MJ"]], ["Residual % of reaction heat", en["residual_pct"]]] + [["Sensible basis GJ: " + k, v] for k, v in r["heat"].items()], {0: 44, 1: 30})
    sheet("Events", ["Seq", "Time min", "Type", "User", "Source", "Payload"], [[e["seq"], e["t"] / 60, e["type"], e["user"], e["source"], str({k: v for k, v in e["payload"].items() if k != "reconciliation"})] for e in r["events"]], {5: 100})
    ks = list(tw.hist); ws = sheet("Trajectory", ks, zip(*[tw.hist[k] for k in ks])); n = len(tw.hist["t_min"])
    ch = ScatterChart(); ch.title = "Bath temperature, °C"; ch.style = 13; ch.height = 9; ch.width = 22; c = ks.index("T_C") + 1; sr = Series(Reference(ws, min_col=c, min_row=2, max_row=n + 1), Reference(ws, min_col=1, min_row=2, max_row=n + 1), title="T bath"); sr.marker.symbol = "none"; sr.smooth = False; ch.series.append(sr); ch.y_axis.scaling.min = 1100; ch.x_axis.delete = False; ch.y_axis.delete = False; wb["Summary"].add_chart(ch, "F3")
    b = io.BytesIO(); wb.save(b); return b.getvalue()

def _svg(h, keys, colors, title, w=720, hh=210):
    t = h["t_min"]; vs = [v for k in keys for v in h[k] if v is not None]
    if not vs or t[-1] <= 0: return ""
    lo, hi = min(vs), max(vs); hi = hi if hi > lo else lo + 1; X = lambda x: 52 + (w - 70) * x / t[-1]; Y = lambda y: hh - 28 - (hh - 58) * (y - lo) / (hi - lo); p = [f'<text x="52" y="18" class="t">{html.escape(title)}</text>']
    for i in range(5): y = lo + (hi - lo) * i / 4; p.append(f'<line x1="52" x2="{w-18}" y1="{Y(y):.1f}" y2="{Y(y):.1f}" stroke="#ddd"/><text x="46" y="{Y(y)+4:.1f}" text-anchor="end">{y:.4g}</text>')
    for i in range(7): x = t[-1] * i / 6; p.append(f'<text x="{X(x):.0f}" y="{hh-8}" text-anchor="middle">{x:.0f}</text>')
    for n, (k, c) in enumerate(zip(keys, colors)):
        seg = []; cur = []
        for a, v in zip(t, h[k]):
            if v is None: seg.append(cur); cur = []
            else: cur.append(f"{X(a):.1f},{Y(v):.1f}")
        seg.append(cur); p += [f'<polyline fill="none" stroke="{c}" stroke-width="1.8" points="{" ".join(s)}"/>' for s in seg if len(s) > 1]; p.append(f'<text x="{w-24-110*(len(keys)-1-n)}" y="18" text-anchor="end" fill="{c}">{html.escape(k.replace("_"," "))}</text>')
    return f'<svg viewBox="0 0 {w} {hh}">{"".join(p)}</svg>'
def to_html(tw, meta):
    r = report(tw, meta); e = html.escape; h = tw.hist; f = lambda v, d=2: "—" if v is None else f"{v:,.{d}f}"; j = lambda c: ", ".join(f"{k} {v:.2f}" for k, v in (c or {}).items() if v is not None); m = r["materials"]
    row = lambda *c: "<tr>" + "".join(f"<td>{x}</td>" for x in c) + "</tr>"
    charts = [_svg(h, ["T_C"], ["#b5451b"], "Bath temperature, °C, against time in minutes"), _svg(h, ["matte_kg", "metal_kg", "slag_kg"], ["#5b6b2f", "#b5651d", "#2f5d73"], "Phase inventories, kg"), _svg(h, ["matte_Cu", "matte_Fe", "matte_S"], ["#b5651d", "#2f5d73", "#8a7a12"], "Matte composition, wt%"), _svg(h, ["blister_S", "blister_O"], ["#8a7a12", "#b5451b"], "Dissolved S and O in blister, wt%"), _svg(h, ["slag_FeO", "slag_Fe3O4", "slag_SiO2"], ["#2f5d73", "#111111", "#8a7a12"], "Slag composition, wt%"), _svg(h, ["hood_SO2", "hood_O2"], ["#8a7a12", "#2f5d73"], "Captured hood gas, vol% wet")]
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Batch report {e(tw.batch_id)}</title><style>body{{font:13px/1.45 system-ui,sans-serif;color:#1c1c1c;max-width:1000px;margin:24px auto;padding:0 20px}}h1{{font-size:22px;margin:0}}h2{{font-size:15px;margin:22px 0 6px;border-bottom:1px solid #999}}table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #ddd;padding:3px 8px 3px 0;text-align:left;vertical-align:top}}.w{{background:#fff3cd;border:1px solid #d9a400;padding:8px 12px;margin:12px 0}}svg{{width:100%;break-inside:avoid}}svg text{{font:11px system-ui;fill:#444}}svg .t{{font-weight:600}}@media print{{body{{margin:0}}}}</style>
<h1>Peirce–Smith converter batch report</h1><div>{e(str(meta.get('name','')))} · batch {e(tw.batch_id)} · {r['meta']['generated_utc']} UTC</div><div class="w"><b>SYNTHETIC DEMONSTRATION.</b> Model {tw.MODEL_VERSION}, configuration {r['meta']['config_hash']}. Kinetic, slag and heat-transfer parameters are illustrative and uncalibrated. Not an operating instruction.</div>
<h2>Key results</h2><table>{''.join(row(e(k['name']), f(k['value']) + ' ' + e(k['unit']), e(k['basis'])) for k in r['kpis'])}</table>
<h2>Inputs: weight and composition</h2><table><tr><th>min</th><th>Stream</th><th>kg</th><th>°C</th><th>Composition, wt% (gas vol%)</th></tr>{''.join(row(f(x['t_min'],0), e(x['stream']+' · '+x['material']), f(x['mass_kg'],0), f(x['T_C'],0), j(x['composition_pct'])) for x in m['inputs'])}</table>
<h2>Outputs and material held in the vessel</h2><table><tr><th>min</th><th>Stream</th><th>kg</th><th>°C</th><th>Composition, wt% (gas vol%)</th></tr>{''.join(row(f(x.get('t_min'),0), e(x['stream']), f(x['mass_kg'],0), f(x['T_C'],0), j(x['composition_pct'])) for x in m['outputs']+m['held'])}</table><p>Overall mass closure: {m['totals']['closure_kg']:.3g} kg on {f(m['totals']['inputs_kg'],0)} kg in.</p>
<h2>Trajectories</h2>{''.join(charts)}
<h2>Element balance, kg</h2><table><tr><th>Element</th><th>In</th><th>Out</th><th>Inventory</th><th>Residual</th><th>Residual %</th></tr>{''.join(row(x['element'], f(x['initial']+x['total_in'],1), f(x['total_out'],1), f(x['inventory'],1), f"{x['residual_kg']:.2e}", f"{x['residual_pct']:.1e}") for x in r['elements'])}</table>
<h2>Events</h2><table>{''.join(row(e_['seq'], f(e_['t']/60,1)+' min', e(e_['type']), e(str({k:(round(v,3) if isinstance(v,float) else v) for k,v in e_['payload'].items() if k!='reconciliation'}))) for e_ in r['events'])}</table></html>"""
