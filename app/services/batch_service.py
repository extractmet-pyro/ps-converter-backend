"""BatchRuntime: one batch = plant source (synthetic, replay or shadow) + tracker + advice layers, guarded by one lock."""
import math, random, threading, time, uuid
from ..domain import config as C
from ..domain.exceptions import *        # noqa: F401,F403
from ..physics.converter import ConverterTwin, BLOW, STAGES, TRANSITIONS
from ..integrations.synthetic import SyntheticPlant
from ..integrations.csv_replay import ReplayPlant, parse
from ..estimation import endpoint
from ..estimation.filter import BatchEstimator
from ..ml.inference import HybridModel
from ..control import guards
from .tracker import Tracker
from .report_service import kpis, material_table, heat_summary
from . import scenarios
import numpy as np

HY = None
def hybrid():
    global HY
    if HY is None: HY = HybridModel()
    return HY

class BatchRuntime:
    def __init__(self, bid, tenant, name, mode, twin, plant):
        self.id, self.tenant, self.name, self.mode = bid, tenant, name, mode; self.tw = twin; self.plant = plant; self.tr = Tracker(twin, hybrid()); self.lock = threading.RLock()
        self.status = "PAUSED"; self.speed = 60.0; self.carry = 0.0; self.ep = None; self.ep_t = -1e9; self.rec = None; self.alarms = {}; self.acks = set(); self.hood_ok = True; self.interlocks_ok = True; self.saved_v = -1; self.saved_wall = 0.0; self.touch = time.time(); self.seq = 0; self.last_meas = {}; self.opts = {}; self.failure = None; self.diag = "NOT_BLOWING"
    # ---------- construction
    @classmethod
    def create(cls, bid, tenant, o):
        sc = scenarios.get(o.get("scenario") or "standard") if not o.get("recipe") or o.get("scenario") else {}
        preset = o.get("preset") or None; ov = dict(sc.get("overrides", {}))
        for k, v in (o.get("overrides") or {}).items(): ov[k] = {**ov.get(k, {}), **v}
        cfg = C.flat(ov, preset)
        if o.get("materials"): cfg["materials"] = check_materials(o["materials"])
        if sc.get("flux_material"): cfg["policy"]["flux_material"] = sc["flux_material"]
        for k, v in (o.get("policy") or {}).items():
            if k not in cfg["policy"]: raise ConfigError("UNKNOWN_PARAMETER", f"unknown policy parameter {k}")
            cfg["policy"][k] = v
        rec = o.get("recipe") or sc.get("recipe"); mode = o.get("mode", "SIMULATION"); rows = None
        if mode == "REPLAY": rows = parse(o["replay_csv"]) if o.get("replay_csv") else parse((C.ROOT / "data/demo/replay_example.csv").read_text()); rec = []
        if mode == "SHADOW": rows = []; rec = []
        if rec and preset and not o.get("recipe"):
            p = C.presets()[preset]
            for x in rec:
                if "mass_kg" in x: x["mass_kg"] = round(x["mass_kg"] * p["charge_scale"], -1)
                if "flow" in x: x["flow"] = round(x["flow"] * p["flow_scale"])
        check_recipe(rec or [], cfg)
        tw = ConverterTwin(cfg=cfg, batch_id=bid, recipe=rec, preset=preset, lining_T=sc.get("lining_T"), auto=mode == "SIMULATION" and o.get("auto", True)); tw.acid_ok = sc.get("acid_ok", True); tw.s.accretion = sc.get("accretion", tw.s.accretion)
        pl = sc.get("plant", {}); pl = {**pl, **(o.get("plant") or {})}
        plant = SyntheticPlant(tw, seed=int(o.get("seed", 7)), util=pl.get("util", 1.0), loss=pl.get("loss", 1.0), hidden=pl.get("hidden", True), noise=pl.get("noise", True)) if mode == "SIMULATION" else ReplayPlant(tw, rows, live=mode == "SHADOW")
        plant.fault = pl.get("fault"); r = cls(bid, tenant, o.get("name") or "Batch", mode, tw, plant); r.opts = dict(scenario=o.get("scenario") or ("custom" if o.get("recipe") else "standard"), preset=preset); return r
    # ---------- advance
    def step(self, seconds):
        """Advance the plant clock and everything that follows it. Any failure keeps the last valid snapshot and stops advice."""
        with self.lock:
            left = seconds
            try:
                while left > 1e-6 and not self.tw.done:
                    h = left if getattr(self.plant, "live", False) else min(60.0, left); t0 = self.tw.s.t; self.plant.advance(h); left -= max(h, self.tw.s.t - t0)
                    self.last_meas = m = self.plant.sensors(); self.tr.update(m)
                    if self.tw.s.t - self.ep_t >= (120 if self.status != "RUNNING_FAST" else 600) or self.tw.stage not in BLOW: self._endpoint()
            except InvalidTransition as e: self.failure = dict(reason=e.reason, message=e.message); self.status = "BLOCKED"
            except TwinError as e: self.failure = dict(reason=e.reason, message=e.message); self.status = "FAILED"
            self.seq += 1; self._alarms()
            if self.tw.done and self.status == "RUNNING": self.status = "COMPLETE"
            elif self.tw.done: self.status = "COMPLETE"
    def tick(self, wall):
        self.carry += wall * self.speed; n = min(self.carry, 900.0)
        if n >= 15 or self.speed < 30: self.carry -= n; self.step(n)
    def _endpoint(self):
        m, h = self.tr.advice_twin(); self.ep_t = self.tw.s.t; m.recipe, m.ip, m.auto = self.tw.recipe, self.tw.ip, self.tw.auto
        try: self.ep = endpoint.predict(m, max(0.03, h["sd_ln_util"]))
        finally: m.auto = False; m.recipe = []; m.ip = 0; k = m.P["kin"]; k["util_mult"] = k["loss_mult"] = 1.0
        q = self.last_meas.get("quality", "GOOD"); t = self.tr.trace; n = min(6, len(t["so2_meas"]) - 1); sl = lambda k: ((t[k][-1] or 0) - (t[k][-1 - n] or 0)) / max(1, n) if n > 0 else 0.0
        self.diag = endpoint.diagnose_so2(self.tw.stage in BLOW, sl("so2_meas"), sl("o2_meas"), self.tw.ctl["flow"] > 0, "GOOD" if q == "GOOD" else "BAD", m.s.n[0] + m.s.n[1])
        if self.ep: self.ep.update(diagnosis=self.diag, est_t_min=self.tw.s.t / 60)
    # ---------- alarms (data / model / constraint advisories, separate from certified plant alarms)
    def _alarms(self):
        tw = self.tw; h = tw.hist; A = tw.cfg["alarms"]; g = lambda k: h[k][-1]; T = (g("T_C") or 0) + 273.15; on = {}
        def a(c, k, lvl, msg):
            if c: on[k] = dict(code=k, level=lvl, message=msg, t_min=self.alarms.get(k, {}).get("t_min", tw.s.t / 60))
        bl = tw.stage in BLOW
        a(bl and T > A["temp_high_K"], "BATH_TEMP_HIGH", "constraint", f"Bath {T-273.15:.0f} °C above the {A['temp_high_K']-273.15:.0f} °C demo advisory"); a(g("T_C") and T < A["temp_low_K"] and tw.mass("matte") + tw.mass("metal") > 5000, "BATH_TEMP_LOW", "constraint", f"Bath {T-273.15:.0f} °C below the {A['temp_low_K']-273.15:.0f} °C demo advisory")
        a(bl and tw.stage == "SLAG_BLOW" and (g("slag_Fe3O4") or 0) > A["magnetite_high_pct"] and g("slag_kg") > 6000, "MAGNETITE_HIGH", "constraint", f"Slag magnetite {g('slag_Fe3O4') or 0:.0f} wt%"); a(g("T_shell_C") + 273.15 > A["shell_high_K"], "SHELL_TEMP_HIGH", "constraint", f"Shell {g('T_shell_C'):.0f} °C")
        a(tw.s.accretion > A["accretion_high"], "TUYERE_RESTRICTION_RISK", "model", f"Restriction proxy {tw.s.accretion:.2f}"); a(g("fill_pct") > 100 * A["fill_high"], "FILL_HIGH", "constraint", f"Fill {g('fill_pct'):.0f} %")
        a(g("res_mass_pct") > A["residual_pct"], "BALANCE_RESIDUAL", "model", "Element residual above 0.1 %"); a(not tw.acid_ok, "ACID_PLANT_PERMISSIVE", "data", "Acid-plant permissive absent"); a(not self.hood_ok, "HOOD_PERMISSIVE", "data", "Hood permissive absent"); a(self.last_meas.get("quality") not in (None, "GOOD"), "ANALYSER_QUALITY", "data", f"Gas analyser quality {self.last_meas.get('quality')}")
        for f in self.tr.est.health()["flags"]: a(True, "EST_" + f, "data", f.replace("_", " ").capitalize())
        ml = self.tr.last_ml; a(bool(ml and not ml["active"] and "OUT_OF_DISTRIBUTION" in ml["reasons"]), "ML_OUT_OF_DISTRIBUTION", "model", "Learned correction disabled: " + ", ".join((ml or {}).get("reasons", [])[1:4]))
        if self.failure: a(True, "MODEL_" + self.failure["reason"], "model", self.failure["message"])
        self.acks &= set(on)
        for k, v in on.items(): v["acknowledged"] = k in self.acks
        self.alarms = on
    def gate(self): return guards.check(self.tw, self.tr.est.health(), data_fresh=self.last_meas.get("quality", "GOOD") == "GOOD", acid_ok=self.tw.acid_ok, hood_ok=self.hood_ok, interlocks_ok=self.interlocks_ok, failure=self.failure and self.failure["reason"])
    # ---------- views
    def state(self):
        with self.lock:
            tw = self.tw; h = tw.hist; cur = {k: v[-1] for k, v in h.items()}; m = self.tr.m; e = tw.metal_pct(); ph = {}
            for p, comp in (("matte", tw.matte_pct()), ("metal", e), ("slag", (tw.slag_comp() or {}).get("wt"))): ph[p] = dict(mass_kg=tw.mass(p) + (tw.mass("entrained") if p == "slag" else 0), composition_wt_pct=comp, source="simulated" if self.mode == "SIMULATION" else "model")
            step = tw.recipe[tw.ip] if tw.ip < len(tw.recipe) else None; est = self.tr.est.health(); rec = self.rec
            if rec: rec = dict(rec, expired=tw.s.t / 60 > rec["t_min"] + rec["expiry_min"] or rec["stage"] != tw.stage)
            return dict(batch_id=self.id, name=self.name, status=self.status, speed=self.speed, stage=tw.stage, stage_elapsed_min=(tw.s.t - tw.stage_t0) / 60, t_min=tw.s.t / 60, n=len(h["t_min"]), current=cur, phases=ph, estimate=dict(T_C=m.T - 273.15 if m.T else None, matte=m.matte_pct(), metal=m.metal_pct(), **est), measured={k: v for k, v in self.last_meas.items()}, ml=self.tr.last_ml, endpoint=self.ep, so2_diagnosis=self.diag,
                        gate=self.gate(), recommendation=rec, alarms=sorted(self.alarms.values(), key=lambda a: a["t_min"]), geometry=geometry_view(tw), refractory=[(round(x, 4), round(t - 273.15, 1)) for x, t in tw.refractory_profile()], recipe=tw.recipe, recipe_index=tw.ip, recipe_step=step, auto=tw.auto, policy=tw.policy, allowed=sorted(TRANSITIONS[tw.stage]), permissives=dict(acid_plant=tw.acid_ok, hood=self.hood_ok, interlocks=self.interlocks_ok), options=self.opts, failure=self.failure, controls=dict(tw.ctl), products=len(tw.products), mode_flags=dict(simulated_only=True, actuator_output=False))
    def balances(self):
        with self.lock: tw = self.tw; return dict(elements=tw.element_table(), energy=tw.energy_table(), heat=heat_summary(tw), materials=material_table(tw), kpis=kpis(tw))
    # ---------- persistence
    def dump(self):
        with self.lock:
            p = self.plant; e = self.tr.est
            pl = dict(kind="synthetic", util0=p.util0, loss0=p.loss0, hidden=p.hidden, noise=p.noise, lab=p.lab, next_T=p.next_T, next_lab=p.next_lab, bias=p.bias_so2, fault=p.fault, rng=p.rng.getstate()) if isinstance(p, SyntheticPlant) else dict(kind="replay", rows=p.rows, i=p.i, live=p.live, cur=p.cur, log=p.log)
            return dict(v=1, name=self.name, mode=self.mode, speed=self.speed, opts=self.opts, twin=self.tw.dump(), model=self.tr.m.dump(), plant=pl, trace=self.tr.trace, seen=self.tr.seen, est=dict(z=e.z.tolist(), P=e.P.tolist(), last_T=e.last_T_meas, last_gas=e.last_gas, bias=e.bias_kg, snap={str(k): v for k, v in e.snap.items()}), acks=list(self.acks), hood=self.hood_ok, seq=self.seq, meas=self.last_meas, status=self.status)
    @classmethod
    def restore(cls, bid, tenant, d):
        tw = ConverterTwin.load(d["twin"]); p = d["plant"]
        if p["kind"] == "synthetic":
            pl = SyntheticPlant(tw, 0, p["util0"], p["loss0"], p["hidden"], p["noise"]); pl.lab, pl.next_T, pl.next_lab, pl.bias_so2, pl.fault = p["lab"], p["next_T"], p["next_lab"], p["bias"], p["fault"]; st = p["rng"]; pl.rng.setstate((st[0], tuple(st[1]), st[2]))
        else:
            done, auto = tw.done, tw.auto; pl = ReplayPlant(tw, p["rows"], p["live"]); pl.i, pl.cur, pl.log = p["i"], p["cur"], p["log"]; tw.done = done
        r = cls(bid, tenant, d["name"], d["mode"], tw, pl); r.tr.m = ConverterTwin.load(d["model"]); r.tr.est = e = BatchEstimator(r.tr.m); e.z = np.array(d["est"]["z"]); e.P = np.array(d["est"]["P"]); e.last_T_meas, e.last_gas, e.bias_kg = d["est"]["last_T"], d["est"]["last_gas"], d["est"]["bias"]; e.snap = {int(k): v for k, v in d["est"]["snap"].items()}
        r.tr.trace, r.tr.seen, r.speed, r.opts, r.hood_ok, r.seq, r.last_meas = d["trace"], d["seen"], d["speed"], d["opts"], d["hood"], d["seq"], d["meas"]; r.acks = set(d["acks"])
        r.status = "COMPLETE" if tw.done else "PAUSED"          # a restart never resumes integration by itself
        r._alarms(); return r

def geometry_view(tw):
    g = tw.P["geo"]; c = tw.cfg["geometry"]; h = tw.hist; b = tw.stage in BLOW
    return dict(inner_d=g.d, inner_l=g.l, shell_d=g.shell_d, shell_l=g.shell_l, working_lining=c["working_lining_m"], safety_lining=c["safety_lining_m"], end_lining=c["end_wall_lining_m"], shell_t=c["shell_thickness_m"], mouth_l=g.mouth_l, mouth_w=g.mouth_w, mouth_angle=math.degrees(g.mouth_angle), tuyere_angle=math.degrees(g.tuy_angle), n_tuyeres=g.n_tuy, tuyeres_available=tw.s.n_tuy, d_tuyere=g.d_tuy, volume=g.volume, tilt=tw.cfg["stage_tilt_deg"].get(tw.stage, 0), level=h["level_m"][-1], level_metal=h["level_metal_m"][-1], level_matte=h["level_matte_m"][-1], tuyere_height=g.tuyere_height(0), wear=tw.s.wear)

def check_materials(ms):
    out = {}
    for k, v in ms.items():
        if not k.replace("_", "").isalnum() or len(k) > 40: raise ConfigError("BAD_MATERIAL", "material id must be alphanumeric")
        if v.get("kind") not in ("molten_matte", "flux", "coolant"): raise ConfigError("BAD_MATERIAL", "kind must be molten_matte, flux or coolant")
        from ..estimation.reconciliation import reconcile_matte, compound_fractions
        reconcile_matte(v["assay_pct"]) if v["kind"] == "molten_matte" else compound_fractions(v["assay_pct"])
        mo = float(v.get("moisture_pct", 0)); lim = C.raw()["limits"]["limits"]["max_feed_moisture_pct"]["max"]
        if not 0 <= mo <= lim: raise InvalidInput("FEED_MOISTURE", f"moisture {mo} % outside the configured 0-{lim} % charge-suitability limit")
        t = float(v.get("temperature_K", 1473.0 if v["kind"] == "molten_matte" else 303.15)); out[k] = dict(name=str(v.get("name", k))[:80], kind=v["kind"], lot=str(v.get("lot", "USER"))[:40], basis="dry", moisture_pct=mo, assay_pct={a: float(b) for a, b in v["assay_pct"].items()}, assay_sigma_pct=0.5, temperature_K=t, stages=["MATTE_CHARGE", "SLAG_BLOW", "COPPER_BLOW", "HOLD", "IDLE"], synthetic=True)
    return out
OPS = {"charge_matte": {"mass_kg"}, "flux": {"mass_kg", "material"}, "coolant": {"mass_kg", "material"}, "slag_blow": {"flow", "o2", "max_min"}, "copper_blow": {"flow", "o2", "max_min"}, "skim": {"fraction"}, "hold": {"minutes"}, "endpoint_hold": {"minutes"}, "interrupt": {"minutes"}, "tap": {"fraction"}}
OPT = {"T_K", "assay_pct", "material", "until_fe_pct", "until_s_pct", "max_o2_pct", "reason"}
def check_recipe(rec, cfg):
    if len(rec) > 60: raise InvalidInput("BAD_RECIPE", "at most 60 steps")
    for i, s in enumerate(rec):
        op = s.get("op")
        if op not in OPS: raise InvalidInput("BAD_RECIPE", f"step {i + 1}: unknown operation '{op}'")
        miss = OPS[op] - set(s); extra = set(s) - OPS[op] - OPT - {"op"}
        if miss or extra: raise InvalidInput("BAD_RECIPE", f"step {i + 1} ({op}): missing {sorted(miss)}, unknown {sorted(extra)}")
        if "max_min" in s and not 0 < s["max_min"] <= 600: raise InvalidInput("BAD_RECIPE", f"step {i + 1}: max_min must be 0-600")
        if "minutes" in s and not 0 <= s["minutes"] <= 240: raise InvalidInput("BAD_RECIPE", f"step {i + 1}: minutes must be 0-240")
