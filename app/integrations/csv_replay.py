"""Replay and shadow source: drives a nominal twin from recorded events and tags. Causal by construction: a row is visible only at its receipt time."""
import csv, io, math
from datetime import datetime
from ..physics.converter import ConverterTwin, BLOW
from ..domain.exceptions import InvalidInput

COLS = ["time_s", "event", "mass_kg", "material", "Cu", "Fe", "S", "temperature_K", "fraction", "blast_nm3min", "o2_fraction", "flux_kgmin", "coolant_kgmin", "so2_pct", "o2_pct", "bath_T_K", "fe_lab_pct", "sample_time_s", "quality"]
EVENTS = {"", "MATTE_CHARGE", "FLUX_CHARGE", "COOLANT_CHARGE", "SLAG_BLOW", "COPPER_BLOW", "BLOW_STOP", "SKIM", "HOLD", "TAP"}

def parse(text):
    rd = csv.DictReader(io.StringIO(text)); 
    if not rd.fieldnames or "time_s" not in rd.fieldnames: raise InvalidInput("BAD_CSV", "missing time_s column")
    unk = set(rd.fieldnames) - set(COLS)
    if unk: raise InvalidInput("BAD_CSV", f"unknown columns {sorted(unk)}")
    out = []; last = -1.0; seen = set()
    for i, r in enumerate(rd):
        if i > 200000: raise InvalidInput("BAD_CSV", "too many rows")
        d = {}
        for k in COLS:
            v = (r.get(k) or "").strip()
            if k in ("event", "material", "quality"): d[k] = v
            else:
                try: d[k] = float(v) if v else None
                except ValueError: raise InvalidInput("BAD_CSV", f"row {i + 2}: {k} is not a number")
                if d[k] is not None and not math.isfinite(d[k]): raise InvalidInput("BAD_CSV", f"row {i + 2}: {k} is not finite")
        if d["time_s"] is None or d["time_s"] < last - 1e-9: raise InvalidInput("BAD_CSV", f"row {i + 2}: time_s must not decrease")
        if d["event"] not in EVENTS: raise InvalidInput("BAD_CSV", f"row {i + 2}: unknown event '{d['event']}'")
        key = tuple(d.items())
        if key in seen: continue                                             # exact duplicates are dropped
        seen.add(key); last = d["time_s"]; out.append(d)
    if not out: raise InvalidInput("BAD_CSV", "no rows")
    return out

class ReplayPlant:
    """Same interface as SyntheticPlant. The driven twin holds model values; sensors() returns only recorded readings."""
    util_true = None; hidden = False; fault = None
    def __init__(self, twin: ConverterTwin, rows, live=False):
        self.t = twin; self.rows = rows; self.i = 0; self.live = live; self.cur = None; self.log = []; twin.auto = False
    def _apply(self, r):
        t = self.t; e = r["event"]
        if e == "MATTE_CHARGE": t.charge_matte(r["mass_kg"], r["temperature_K"], dict(Cu=r["Cu"], Fe=r["Fe"], S=r["S"]) if r["Cu"] else None, r["material"] or "matte_demo", source="replay")
        elif e in ("FLUX_CHARGE", "COOLANT_CHARGE"): t.add_solid(r["mass_kg"], r["material"], source="replay")
        elif e in ("SLAG_BLOW", "COPPER_BLOW"): t.start_blow("slag" if e == "SLAG_BLOW" else "copper", r["blast_nm3min"], r["o2_fraction"], source="replay")
        elif e == "BLOW_STOP": t.stop_blow("HOLD", "replay", source="replay")
        elif e == "SKIM": t.skim(r["fraction"], source="replay")
        elif e == "HOLD": t._goto("HOLD")
        elif e == "TAP": t.stage == "BLISTER_TAP" or t._goto("BLISTER_TAP"); t.tap(r["fraction"], source="replay")
        if t.stage in BLOW and r["blast_nm3min"] is not None:
            t.ctl.update(flow=r["blast_nm3min"], o2=r["o2_fraction"] or t.ctl["o2"], flux=r["flux_kgmin"] or 0.0, coolant=r["coolant_kgmin"] or 0.0); t.cool_mat = t.cfg["policy"]["slag_blow_coolant" if t.stage == "SLAG_BLOW" else "coolant_material"]
    def advance(self, seconds):
        end = self.t.s.t + seconds
        while self.i < len(self.rows) and self.rows[self.i]["time_s"] <= end + 1e-9:
            r = self.rows[self.i]; dt = r["time_s"] - self.t.s.t
            if dt > 1e-6: self.t.advance(dt)
            try: self._apply(r)
            except Exception as ex: self.log.append(dict(row=self.i, time_s=r["time_s"], error=str(ex)))
            self.cur = dict(r) if self.cur is None else {**self.cur, **{k: v for k, v in r.items()}}; self.i += 1
        if self.i >= len(self.rows):
            if not self.live: self.t.done = True
            return
        if self.t.s.t < end - 1e-6 and not self.live: self.t.advance(end - self.t.s.t)
    def sensors(self):
        r = self.cur; age = self.t.s.t - r["time_s"] if r else 1e9; q = (r or {}).get("quality") or "GOOD"
        if r is None or age > 120 or q in ("BAD", "STALE", "MISSING"): return dict(so2=None, o2=None, T=None, quality="STALE" if age > 120 else q)
        out = dict(so2=r["so2_pct"], o2=r["o2_pct"], T=r["bath_T_K"], quality=q)
        if r["fe_lab_pct"] is not None: out.update(fe_pct=r["fe_lab_pct"], t_sample=r["sample_time_s"] if r["sample_time_s"] is not None else r["time_s"])
        self.cur = dict(r, bath_T_K=None, fe_lab_pct=None); return out

def record(plant, step=60.0):
    """Run a synthetic plant and write the equivalent historian extract (used for the bundled replay example)."""
    tw = plant.t; rows = []; seen = 0; blank = dict.fromkeys(COLS, "")
    while not tw.done:
        plant.advance(step); s = plant.sensors()
        for e in tw.events[seen:]:
            p = e["payload"]; r = dict(blank, time_s=round(e["t"], 2), quality="GOOD"); k = e["type"]
            if k == "MATTE_CHARGE": a = p["assay_pct"]; r.update(event=k, mass_kg=p["mass_kg"], Cu=a["Cu"], Fe=a["Fe"], S=a["S"], temperature_K=p["T_K"])
            elif k in ("FLUX_CHARGE", "COOLANT_CHARGE"): r.update(event=k, mass_kg=p["mass_kg"], material=p["material"])
            elif k == "BLOW_START": r.update(event="SLAG_BLOW" if p["kind"] == "slag" else "COPPER_BLOW", blast_nm3min=p["flow_nm3min"], o2_fraction=p["o2_fraction"])
            elif k == "BLOW_STOP": r.update(event=k)
            elif k == "SLAG_SKIM": r.update(event="SKIM", fraction=p["fraction"])
            elif k == "BLISTER_TAP": r.update(event="TAP", fraction=p["fraction"])
            else: continue
            rows.append(r)
        seen = len(tw.events); f = lambda v, n: "" if v is None else round(v, n); bl = tw.stage in BLOW
        rows.append(dict(blank, time_s=round(tw.s.t, 2), blast_nm3min=f(tw.ctl["flow"], 1) if bl else "", o2_fraction=f(tw.ctl["o2"], 4) if bl else "", flux_kgmin=f(tw.ctl["flux"], 1) if bl else "", coolant_kgmin=f(tw.ctl["coolant"], 1) if bl else "", so2_pct=f(s["so2"], 3), o2_pct=f(s["o2"], 3), bath_T_K=f(s["T"], 1), fe_lab_pct=f(s.get("fe_pct"), 3), sample_time_s=f(s.get("t_sample"), 1), quality=s["quality"]))
    rows.sort(key=lambda r: r["time_s"]); b = io.StringIO(); w = csv.DictWriter(b, COLS); w.writeheader(); w.writerows(rows); return b.getvalue()
