"""ConverterTwin: hybrid batch model = continuous solver + discrete, conservative events + configured sequencer.

It has no actuator outputs. 'set_controls' changes the simulated blast only.
"""
import math, uuid
from collections import deque
from datetime import datetime, timedelta, timezone
from . import solver, thermal, slag as slagmod, gas as gasmod
from .species import *            # noqa: F401,F403
from .species import N, MW, MW_V, PHASES, ELEMENTS, element_kg, SLOTS, ATOMIC, IDX
from .thermo import h_cond, h_solid, H2O_L298, H15_V, CP_V, TREF, h_gas, dg0, HG15, CPG
from .kinetics import lnk
from .reactions import REACTIONS
from .geometry import Geometry
from .balances import ElementLedger, EnergyLedger
from ..domain.units import R_KJ, VM_NORMAL
from ..domain import config as C
from ..domain.exceptions import InvalidTransition, InvalidInput, SolverFailure
from ..estimation.reconciliation import reconcile_matte, compound_fractions

BLOW = ("SLAG_BLOW", "COPPER_BLOW")
STAGES = ["IDLE", "MATTE_CHARGE", "SLAG_BLOW", "SKIM", "HOLD", "COPPER_BLOW", "ENDPOINT_HOLD", "BLISTER_TAP", "POST_TAP", "INTERRUPTED", "ABORTED"]
TRANSITIONS = {
    "IDLE": {"MATTE_CHARGE", "ABORTED"},
    "MATTE_CHARGE": {"MATTE_CHARGE", "SLAG_BLOW", "COPPER_BLOW", "HOLD", "ABORTED"},
    "SLAG_BLOW": {"SKIM", "HOLD", "INTERRUPTED", "ABORTED"},
    "SKIM": {"MATTE_CHARGE", "SLAG_BLOW", "COPPER_BLOW", "HOLD", "SKIM", "ABORTED"},
    "HOLD": {"MATTE_CHARGE", "SLAG_BLOW", "SKIM", "COPPER_BLOW", "BLISTER_TAP", "HOLD", "ABORTED"},
    "COPPER_BLOW": {"ENDPOINT_HOLD", "SKIM", "HOLD", "INTERRUPTED", "ABORTED"},
    "ENDPOINT_HOLD": {"BLISTER_TAP", "COPPER_BLOW", "SKIM", "HOLD", "ABORTED"},
    "BLISTER_TAP": {"POST_TAP", "BLISTER_TAP", "ABORTED"},
    "POST_TAP": {"MATTE_CHARGE", "IDLE", "ABORTED"},
    "INTERRUPTED": {"SLAG_BLOW", "COPPER_BLOW", "HOLD", "SKIM", "ABORTED"},
    "ABORTED": {"HOLD", "SKIM", "MATTE_CHARGE", "SLAG_BLOW", "COPPER_BLOW"},
}
RXN_LIVE = ["R1", "R3", "R4", "R7", "R10"]

def build_params(cfg):
    geo = Geometry(cfg["geometry"])
    return dict(kin=dict(cfg["kinetics"]), th=dict(cfg["thermal"]), slag=dict(cfg["slag"]), rho=dict(cfg["density"]), geo=geo,
                lin=thermal.build(cfg["geometry"], cfg["thermal"], geo))

class ConverterTwin:
    MODEL_VERSION = "ps-core-1.1.0"
    def __init__(self, cfg=None, batch_id="demo-001", recipe=None, start=None, preset=None, lining_T=None, auto=True):
        self.cfg = cfg or C.flat(preset=preset)
        self.P = build_params(self.cfg); self.materials = {**C.materials(), **self.cfg.get("materials", {})}
        self.batch_id = batch_id; self.t0 = start or datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.s = solver.State(); self.s.n_tuy = int(self.cfg["geometry"]["tuyeres_available"])
        if lining_T: self.s.tn = list(lining_T)
        self.stage = "IDLE"; self.stage_t0 = 0.0; self.stage_log = [dict(stage="IDLE", t=0.0)]
        self.ctl = dict(flow=0.0, o2=0.21, flux=0.0, coolant=0.0); self.flux_mat = self.cfg["policy"]["flux_material"]; self.cool_mat = self.cfg["policy"]["coolant_material"]
        self.covered = False
        self.ledger = ElementLedger(self.s.n); self.energy = EnergyLedger(0.0)
        self.h_lin0 = self._lining_h()
        self.totals = dict(matte=0.0, flux=0.0, coolant=0.0, slag_out=0.0, blister=0.0, dust=0.0, o2_nm3=0.0, air_nm3=0.0, ox_nm3=0.0, so2_kg=0.0, moisture=0.0, heat_gen=0.0, cu_slag=0.0)
        self.products = []; self.feeds = []; self.events = []; self.seq = 0; self.keys = {}
        self.hist = {}; self.last = None; self.version = 0; self._tel_next = 0.0
        self.an_buf = deque(maxlen=400)
        self.recipe = [dict(x) for x in (recipe if recipe is not None else self.scaled_recipe(preset))]; self.ip = 0; self.step_state = {}; self.auto = auto
        self.policy = "fixed"; self.done = False; self.acid_ok = True; self.gas_quality = "GOOD"; self.last_valid = None; self.failure = None
        self.util_true = 1.0
        self._record(None)

    # ---------- configuration helpers
    def scaled_recipe(self, preset):
        r = [dict(x) for x in C.raw()["plant"]["default_recipe"]]
        pr = C.presets().get(preset) if preset else None
        if pr:
            for x in r:
                if "mass_kg" in x: x["mass_kg"] = round(x["mass_kg"] * pr["charge_scale"], -1)
                if "flow" in x: x["flow"] = round(x["flow"] * pr["flow_scale"], 0)
        return r
    def flow_scale(self):
        g = self.cfg["geometry"]; return g["tuyeres_available"] * g["tuyere_diameter_m"] ** 2 / (44 * 0.0508 ** 2)
    def _lining_h(self): return sum(c * t for c, t in zip(self.P["lin"]["c"], self.s.tn)) / 1e6

    # ---------- properties
    @property
    def T(self): return solver.bath_temperature(self.s.n, self.s.h_bath)
    def mass(self, ph): return sum(self.s.n[i] * MW_V[i] for i in PHASES[ph])
    def fill(self):
        return sum(solver.volumes(self.s.n, self.P["rho"])) / self.P["geo"].volume
    def matte_pct(self, ent=False):
        n = self.s.n; m = self.mass("matte")
        if m < 1.0: return dict(Cu=None, Fe=None, S=None)
        return dict(Cu=100 * n[0] * 2 * 63.546 / m, Fe=100 * n[1] * 55.845 / m, S=100 * (n[0] + n[1]) * 32.06 / m)
    def metal_pct(self):
        n = self.s.n; m = self.mass("metal")
        if m < 1.0: return dict(Cu=None, S=None, O=None)
        return dict(Cu=100 * n[2] * 63.546 / m, S=100 * n[3] * 32.06 / m, O=100 * n[4] * 15.999 / m)
    def slag_comp(self):
        n = self.s.n
        return slagmod.composition({k: n[IDX["slag." + k]] * MW[k] for k in ("FeO", "Fe3O4", "SiO2", "CaO", "MgO", "Al2O3", "Cu2O")})
    def slag_cu(self):
        """Slag copper split: chemically dissolved (Cu2O) and mechanically entrained (sulfide/metal), kg Cu."""
        n = self.s.n
        return n[S_CU2O] * 127.092, (n[E_CU2S] * 2 + n[E_CU]) * 63.546
    def bulk_s_pct(self):
        """S in the copper-bearing bath (metal + residual sulfide), used for the copper-blow endpoint."""
        n = self.s.n; m = self.mass("metal") + self.mass("matte")
        return 100 * (n[3] + n[0] + n[1]) * 32.06 / m if m > 1 else None

    # ---------- events
    def _goto(self, st):
        if st not in TRANSITIONS[self.stage]: raise InvalidTransition("INVALID_TRANSITION", f"{self.stage} -> {st} is not a configured transition")
        self.stage = st; self.stage_t0 = self.s.t; self.stage_log.append(dict(stage=st, t=self.s.t))
        if st not in BLOW: self.ctl.update(flow=0.0, flux=0.0, coolant=0.0)
    def _event(self, kind, payload, pre, key=None, user="simulator", source="recipe"):
        self.seq += 1; self.version += 1
        ev = dict(seq=self.seq, id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{self.batch_id}/{self.seq}")), type=kind, t=self.s.t, time_utc=(self.t0 + timedelta(seconds=self.s.t)).isoformat(),
                  payload=payload, pre=pre, post=self._mini(), user=user, source=source, quality="SYNTHETIC", idempotency_key=key)
        self.events.append(ev)
        if key: self.keys[key] = ev["seq"]
        return ev
    def _mini(self):
        T = self.T
        return dict(stage=self.stage, T_K=T, matte_kg=self.mass("matte"), metal_kg=self.mass("metal"), slag_kg=self.mass("slag") + self.mass("entrained"), fill=self.fill())
    def _capacity(self, dv):
        f = self.fill() + dv / self.P["geo"].volume; lim = self.cfg["limits"]["fill_fraction"]["max"]
        if f > lim: raise InvalidInput("VESSEL_CAPACITY", f"charge would raise fill to {100*f:.0f} % (demo limit {100*lim:.0f} %)", fill=f)

    def charge_matte(self, mass_kg, T_K=None, assay=None, material="matte_demo", key=None, user="simulator", source="recipe", ladle=None):
        if key and key in self.keys: return self.events[self.keys[key] - 1]
        if not 10 <= mass_kg <= 400000: raise InvalidInput("BAD_MASS", "matte mass must be 10-400000 kg")
        mat = self.materials.get(material)
        if assay is None:
            if not mat or mat["kind"] != "molten_matte": raise InvalidInput("UNKNOWN_MATERIAL", f"'{material}' is not a molten matte")
            assay = mat["assay_pct"]
        T_K = T_K or (mat["temperature_K"] if mat else 1473.0)
        if not 1373 <= T_K <= 1623: raise InvalidInput("BAD_TEMPERATURE", "molten matte temperature must be 1373-1623 K")
        rec = reconcile_matte(assay); pre = self._mini()
        self._capacity(mass_kg / 4700)
        if self.stage != "MATTE_CHARGE": self._goto("MATTE_CHARGE")
        n = self.s.n; add = [0.0] * N
        for sp, i in (("Cu2S", M_CU2S), ("FeS", M_FES), ("Fe3O4", S_MT), ("SiO2", S_SIO2)): add[i] = rec["species"][sp] * mass_kg / MW[sp]
        h = sum(add[i] * (H15_V[i] + CP_V[i] * (T_K - TREF)) for i in range(N))
        for i in range(N): n[i] += add[i]
        self.s.h_bath += h
        self.ledger.add_in("matte", element_kg(add)); self.energy.add_in("matte", h); self.totals["matte"] += mass_kg
        self.feeds.append(dict(t=self.s.t, stream="matte", material=material, mass_kg=mass_kg, T_K=T_K, assay_pct=dict(assay), species=rec["species"], adjustment_pct=rec["adjustment_pct"]))
        return self._event("MATTE_CHARGE", dict(mass_kg=mass_kg, T_K=T_K, assay_pct=dict(assay), reconciliation=rec, ladle_id=ladle or f"M{sum(f['stream'] == 'matte' for f in self.feeds)}"), pre, key, user, source)

    def _solid(self, mass_kg, material, stream, log=True):
        mat = self.materials.get(material)
        if not mat or mat["kind"] not in ("flux", "coolant"): raise InvalidInput("UNKNOWN_MATERIAL", f"'{material}' is not an approved solid addition")
        if mat["moisture_pct"] > self.cfg["limits"]["max_feed_moisture_pct"]["max"]: raise InvalidInput("FEED_MOISTURE", "moisture above the configured charge-suitability limit")
        fr = compound_fractions(mat["assay_pct"]); dry = mass_kg * (1 - mat["moisture_pct"] / 100); w = mass_kg - dry
        T = mat["temperature_K"]; add = [0.0] * N; h = 0.0; tgt = "flux" if mat["kind"] == "flux" else "coolant"
        for sp, f in fr.items():
            i = IDX.get(f"{tgt}.{sp}")
            if i is None: raise InvalidInput("UNSUPPORTED_COMPOUND", f"{sp} cannot be booked in the {tgt} inventory")
            add[i] = f * dry / MW[sp]; h += add[i] * h_solid(sp, T)
        return add, h, w / 18.015, tgt
    def add_solid(self, mass_kg, material, key=None, user="simulator", source="recipe", log=True):
        """Weighed solid addition. Moisture flashes to the off-gas at once and its heat is taken from the bath."""
        if key and key in self.keys: return self.events[self.keys[key] - 1]
        if not 0 < mass_kg <= 60000: raise InvalidInput("BAD_MASS", "solid addition must be 0-60000 kg")
        if self.T is None: raise InvalidTransition("NO_BATH", "solids need a molten bath")
        mat = self.materials.get(material)
        if log and mat and self.stage not in mat["stages"] and self.stage not in ("SKIM", "HOLD", "MATTE_CHARGE"): raise InvalidTransition("MATERIAL_STAGE", f"{material} is not permitted in {self.stage}")
        add, h, nw, tgt = self._solid(mass_kg, material, "x"); pre = self._mini() if log else None
        if log: self._capacity(mass_kg / 3000)
        for i in range(N): self.s.n[i] += add[i]
        if tgt == "flux": self.s.h_flux += h
        else: self.s.h_cool += h
        T = self.T; ew = element_kg(add); ew[ELEMENTS.index("H")] += nw * 2 * ATOMIC["H"]; ew[ELEMENTS.index("O")] += nw * ATOMIC["O"]
        self.ledger.add_in(tgt, ew)
        if nw > 0:
            hl = nw * (H2O_L298[0] + H2O_L298[1] * (298.15 - 298.15) / 1000); hv = nw * (HG15[3] + CPG[3] / 1000 * (T - TREF))
            self.s.h_bath += hl - hv; self.s.gas_out[3] += nw; self.energy.add_in(tgt, hl); self.s.heat["offgas_out"] += hv; self.totals["moisture"] += nw * 18.015
        self.energy.add_in(tgt, h); self.totals[tgt] += mass_kg
        if log:
            self.feeds.append(dict(t=self.s.t, stream=tgt, material=material, mass_kg=mass_kg, T_K=mat["temperature_K"], assay_pct=dict(mat["assay_pct"])))
            return self._event("FLUX_CHARGE" if tgt == "flux" else "COOLANT_CHARGE", dict(mass_kg=mass_kg, material=material), pre, key, user, source)

    def set_controls(self, flow=None, o2=None, flux=None, coolant=None, flux_mat=None, cool_mat=None, user="simulator", source="recipe", log=True):
        L = self.cfg["limits"]; pre = self._mini() if log else None; sc = self.flow_scale()
        def chk(v, name, lo, hi):
            if v is not None and not (lo - 1e-9 <= v <= hi + 1e-9): raise InvalidInput("CONTROL_LIMIT", f"{name} {v:.4g} outside demo limits [{lo:.4g}, {hi:.4g}]")
        chk(flow, "blast flow", L["blast_flow_nm3min"]["min"] * sc * 0.5, L["blast_flow_nm3min"]["max"] * sc)
        chk(o2, "blast O2 fraction", 0.2095, L["o2_fraction"]["max"]); chk(flux, "flux rate", 0, L["flux_rate_kgmin"]["max"]); chk(coolant, "coolant rate", 0, L["coolant_rate_kgmin"]["max"])
        for k, v in (("flow", flow), ("o2", o2), ("flux", flux), ("coolant", coolant)):
            if v is not None: self.ctl[k] = float(v)
        if flux_mat: self.flux_mat = flux_mat
        if cool_mat: self.cool_mat = cool_mat
        if log: return self._event("CONTROL_CHANGE", dict(self.ctl), pre, None, user, source)

    def start_blow(self, kind, flow, o2, key=None, user="simulator", source="recipe"):
        if key and key in self.keys: return self.events[self.keys[key] - 1]
        st = "SLAG_BLOW" if kind == "slag" else "COPPER_BLOW"
        if self.mass("matte") + self.mass("metal") < 100: raise InvalidTransition("NO_BATH", "no molten charge to blow")
        if not self.acid_ok: raise InvalidTransition("ACID_PLANT_PERMISSIVE", "acid-plant permissive is absent in the simulated plant status")
        if self.P["geo"].tuyere_height(0) > self.level(): raise InvalidTransition("TUYERES_NOT_SUBMERGED", "bath level is below the tuyere line at blowing position")
        pre = self._mini(); self._goto(st); self.set_controls(flow, o2, 0.0, 0.0, log=False)
        return self._event("BLOW_START", dict(kind=kind, flow_nm3min=flow, o2_fraction=o2), pre, key, user, source)
    def stop_blow(self, to="HOLD", reason="", key=None, user="simulator", source="recipe"):
        if self.stage not in BLOW: raise InvalidTransition("NOT_BLOWING", "no blow in progress")
        pre = self._mini(); k = self.stage; self._goto(to)
        return self._event("BLOW_STOP" if to != "INTERRUPTED" else "INTERRUPTION", dict(from_stage=k, reason=reason), pre, key, user, source)

    def level(self): return self.P["geo"].level(sum(solver.volumes(self.s.n, self.P["rho"])))

    def _remove(self, slots, frac):
        n = self.s.n; T = self.T; rem = [0.0] * N; h = 0.0
        for i in slots:
            d = n[i] * frac; rem[i] = d
            if i < 15: h += d * (H15_V[i] + CP_V[i] * (T - TREF))
        for i in slots: n[i] -= rem[i]
        self.s.h_bath -= h
        return rem, h
    def skim(self, fraction, matte_carry=0.004, key=None, user="simulator", source="recipe"):
        """Remove a fraction of the slag phase with its suspended droplets, plus a small matte carry-over booked separately."""
        if key and key in self.keys: return self.events[self.keys[key] - 1]
        if not 0 < fraction <= 1: raise InvalidInput("BAD_FRACTION", "skim fraction must be in (0, 1]")
        sl = self.mass("slag")
        if sl < 50: raise InvalidTransition("NO_SLAG", "no slag phase available to skim")
        pre = self._mini(); comp = self.slag_comp(); cu_d, cu_e = self.slag_cu(); T = self.T
        if self.stage != "SKIM": self._goto("SKIM")
        rem, h = self._remove(PHASES["slag"] + PHASES["entrained"], fraction)
        fsol, _ = [0.0] * N, 0
        if sum(self.s.n[i] for i in PHASES["flux"]) > 0:                       # floating undissolved flux leaves with the slag
            hf = self.s.h_flux * fraction; self.s.h_flux -= hf
            for i in PHASES["flux"]: d = self.s.n[i] * fraction; self.s.n[i] -= d; fsol[i] = d
            h += hf
        mm = self.mass("matte"); mc = min(matte_carry * sl * fraction, 0.02 * mm); rc = [0.0] * N; hc = 0.0
        if mm > 1000: rc, hc = self._remove([M_CU2S, M_FES], mc / mm)
        vec = element_kg([a + b + c for a, b, c in zip(rem, rc, fsol)]); mass = sum((rem[i] + rc[i] + fsol[i]) * MW_V[i] for i in range(N))
        self.ledger.add_out("slag", vec); self.energy.add_out("slag", h + hc); self.totals["slag_out"] += mass
        cu = float(vec[0]); self.totals["cu_slag"] += cu
        wt = dict(comp["wt"]); self.products.append(dict(t=self.s.t, stream="converter slag", mass_kg=mass, T_K=T, composition_pct=wt, cu_total_pct=100 * cu / mass, cu_oxidic_pct=100 * cu_d * fraction / mass,
                 cu_entrained_pct=100 * (cu_e * fraction + sum(rc[i] * 2 * 63.546 for i in (0,))) / mass, sio2_over_fe=comp["sio2_over_fe"], fe_total_pct=comp["fe_total_pct"], elements_kg=dict(zip(ELEMENTS, map(float, vec)))))
        return self._event("SLAG_SKIM", dict(fraction=fraction, mass_kg=mass, cu_pct=100 * cu / mass, matte_carry_kg=sum(rc[i] * MW_V[i] for i in range(N))), pre, key, user, source)
    def tap(self, fraction, key=None, user="simulator", source="recipe"):
        """Tap blister: metallic phase with dissolved S and O; retained metal stays as heel."""
        if key and key in self.keys: return self.events[self.keys[key] - 1]
        if not 0 < fraction <= 1: raise InvalidInput("BAD_FRACTION", "tap fraction must be in (0, 1]")
        if self.mass("metal") < 100: raise InvalidTransition("NO_METAL", "no metallic copper phase to tap")
        pre = self._mini(); pc = self.metal_pct(); T = self.T
        if self.stage != "BLISTER_TAP": self._goto("BLISTER_TAP")
        rem, h = self._remove(PHASES["metal"], fraction); rs, hs = self._remove(PHASES["matte"], fraction)     # unconverted sulfide leaves with the metal
        vec = element_kg([a + b for a, b in zip(rem, rs)]); mass = sum((rem[i] + rs[i]) * MW_V[i] for i in range(N))
        self.ledger.add_out("blister", vec); self.energy.add_out("blister", h + hs); self.totals["blister"] += mass
        el = dict(zip(ELEMENTS, map(float, vec)))
        self.products.append(dict(t=self.s.t, stream="blister copper", mass_kg=mass, T_K=T, composition_pct=dict(Cu=100 * el["Cu"] / mass, S=100 * el["S"] / mass, O=100 * el["O"] / mass, Fe=100 * el["Fe"] / mass), elements_kg=el))
        return self._event("BLISTER_TAP", dict(fraction=fraction, mass_kg=mass, composition_pct=pc), pre, key, user, source)
    def punch(self, user="simulator", source="recipe"):
        """Record a tuyere-punch event reported by the plant; resets most of the restriction proxy."""
        pre = self._mini(); self.s.accretion *= 0.25
        return self._event("TUYERE_PUNCH", {}, pre, None, user, source)

    # ---------- integration
    def _blast(self):
        b = self.cfg["blast"]; q = self.ctl["flow"] if self.stage in BLOW else 0.0
        if q <= 0: return dict(gas=[0.0] * 5, h_gas=0.0, q=0.0, tilt=self.cfg["stage_tilt_deg"].get(self.stage, 0), covered=self.covered), 0.0, 0.0
        air, ox = gasmod.blast_split(q, self.ctl["o2"], b["oxygen_purity"])
        g = gasmod.blast_molar(air, ox, b["oxygen_purity"], b["humidity_g_nm3"])
        return dict(gas=g, h_gas=gasmod.gas_enthalpy(g, b["blast_temperature_K"]), q=q, tilt=0.0, covered=False, copper=self.stage == "COPPER_BLOW"), air, ox

    def advance(self, seconds, dt=None, record=True):
        """Integrate for a given time with constant controls. On failure: roll back, halve dt, retry; then raise with last valid state kept."""
        dt0 = dt or self.cfg["numerics"]["dt_s"]; left = seconds; tel = self.cfg["numerics"]["telemetry_s"]
        u, air, ox = self._blast(); r = None; tot = self.totals; add = self.ctl["flux"] > 0 or self.ctl["coolant"] > 0
        while left > 1e-9:
            h = min(dt0, left)
            if record: h = min(h, max(1e-6, self._tel_next - self.s.t)) if self._tel_next > self.s.t + 1e-9 else h
            keep = self.s.copy() if self.failure is not None else None
            if add and self.stage in BLOW:
                for rate, mat in ((self.ctl["flux"], self.flux_mat), (self.ctl["coolant"], self.cool_mat)):
                    if rate > 0: self.add_solid(rate * h / 60, mat, log=False)
            try:
                r = solver.step(self.s, u, h, self.P)
            except SolverFailure as e:
                self.failure = dict(reason=e.reason, message=e.message, t=self.s.t); raise
            if u["q"] > 0:
                m = h / 60; tot["air_nm3"] += air * m; tot["ox_nm3"] += ox * m; tot["o2_nm3"] += u["gas"][0] * h * VM_NORMAL
                tot["so2_kg"] += r["so2"] * h * 64.058
                al = r["alloc"]; tot["heat_gen"] += h * (al[0] / 1.5 * 484 + al[1] * 2 * 356 + al[2] / 1.5 * 348 + al[3] * 223 + al[4] * 150)
            left -= h; self.last = r; self.last_u = (u, air, ox)
            if record and self.s.t >= self._tel_next - 1e-9: self._record(r)
        self.version += 1
        return r

    # ---------- automatic sequencer (simulation only; stands in for operator actions)
    def _policy(self):
        """Fixed baseline policy: ratio flux feed and a proportional coolant response to bath temperature."""
        p = self.cfg["policy"]; T = self.T; sc = self.flow_scale(); fl = co = 0.0
        if self.stage == "SLAG_BLOW" and self.last and self.last.get("alloc"):
            fe = self.last["alloc"][0] / 1.5 * 55.845 * 60                       # kg Fe oxidised per min
            c = self.slag_comp(); tgt = self.cfg["targets"]["sio2_fe_target"]
            err = (tgt - (c["sio2_over_fe"] or tgt)) if c else 0.0
            und = self.mass("flux")
            fl = max(0.0, min(p["flux_max_kgmin"] * sc, fe * tgt / 0.92 * (1 + 6.0 * err))) if und < 2500 * sc else 0.0
        und = self.mass("coolant"); ok = self.s.n[0] + self.s.n[1] > p["coolant_cutoff_sulfide_kmol"] * sc or self.stage == "SLAG_BLOW"
        if T and ok and und < 4000 * sc: co = max(0.0, min(p["coolant_max_kgmin"] * sc, p["coolant_gain_kgmin_per_K"] * sc * (T - p["coolant_start_K" if self.stage == "SLAG_BLOW" else "copper_blow_coolant_start_K"])))
        self.cool_mat = p["slag_blow_coolant"] if self.stage == "SLAG_BLOW" else p["coolant_material"]
        self.ctl["flux"] = fl; self.ctl["coolant"] = co

    def run(self, seconds, dt=None):
        """Advance in real recipe order for up to `seconds`; returns when time is used or the recipe ends."""
        end = self.s.t + seconds; chunk = 30.0
        while self.s.t < end - 1e-6 and not self.done:
            if not self.auto or self.ip >= len(self.recipe):
                if self.auto and self.ip >= len(self.recipe): self.done = True; break
                self.advance(min(chunk, end - self.s.t), dt); continue
            st = self.recipe[self.ip]; ss = self.step_state; op = st["op"]; D = self.cfg["stage_duration_s"]
            if not ss.get("started"):
                ss.update(started=True, t0=self.s.t)
                if op == "charge_matte": self.charge_matte(st["mass_kg"], st.get("T_K"), st.get("assay_pct"), st.get("material", "matte_demo")); ss["dur"] = D["MATTE_CHARGE"]
                elif op in ("flux", "coolant"): self.add_solid(st["mass_kg"], st["material"]); ss["dur"] = 0
                elif op in ("slag_blow", "copper_blow"): self.start_blow("slag" if op == "slag_blow" else "copper", st["flow"], st["o2"]); ss["dur"] = st["max_min"] * 60
                elif op == "skim": self.skim(st["fraction"]); ss["dur"] = D["SKIM"] * (0.6 + 0.4 * min(1, self.products[-1]["mass_kg"] / 30000))
                elif op == "hold": self.stage == "HOLD" or self._goto("HOLD"); ss["dur"] = st["minutes"] * 60
                elif op == "endpoint_hold": self.stage == "ENDPOINT_HOLD" or self._goto("ENDPOINT_HOLD"); ss["dur"] = st["minutes"] * 60
                elif op == "interrupt": self.stop_blow("INTERRUPTED", st.get("reason", "scenario")) if self.stage in BLOW else None; ss["dur"] = st["minutes"] * 60
                elif op == "tap": self._goto("BLISTER_TAP"); ss["dur"] = D["BLISTER_TAP"]
                else: raise InvalidInput("UNKNOWN_RECIPE_OP", op)
            rem = ss["t0"] + ss["dur"] - self.s.t; fin = rem <= 1e-6
            if op in ("slag_blow", "copper_blow") and not fin:
                if op == "slag_blow" and self.s.n[1] > 0 and (self.matte_pct()["Fe"] or 0) <= st.get("until_fe_pct", -1): fin = True
                if op == "copper_blow" and (self.bulk_s_pct() or 9) <= st.get("until_s_pct", -1): fin = True
                if st.get("max_o2_pct") and self.mass("metal") > self.mass("matte") and (self.metal_pct()["O"] or 0) >= st["max_o2_pct"]: fin = True
                if not fin and self.policy == "fixed": self._policy()
            if fin:
                nxt = self.recipe[self.ip + 1]["op"] if self.ip + 1 < len(self.recipe) else None
                if op in ("slag_blow", "copper_blow"):
                    self.stop_blow("ENDPOINT_HOLD" if nxt == "endpoint_hold" else "HOLD", reason="recipe condition met")
                if op == "tap": self.tap(st["fraction"]); self._goto("POST_TAP"); self._record(None)
                self.ip += 1; self.step_state = {}; continue
            dt_op = min(chunk, rem, end - self.s.t)
            near = op == "copper_blow" and self.s.n[0] + self.s.n[1] < 40 * self.flow_scale()
            self.advance(min(dt_op, 10.0) if near else dt_op, dt)
        if self.ip >= len(self.recipe) and self.auto: self.done = True
        return self

    # ---------- telemetry
    def potentials(self, r):
        """Bath oxygen/sulfur potentials (log10 atm) from the controlling sulfide or dissolved-oxygen equilibrium."""
        T = r["T"]; ln10 = 2.302585; ps = r["p_so2"]; n = self.s.n
        lk = lambda k: -dg0(REACTIONS[k]["nu"], T) / (R_KJ * T)
        if r["a_fes"] > 0.004 and r["a_feo"] > 0: lo = (math.log(r["a_feo"] * ps / r["a_fes"]) - lk("R1")) / 1.5
        elif n[0] > 1 and n[2] > 1: lo = math.log(ps) - lk("R5")
        elif n[2] > 1:
            w = max(1e-4, self.metal_pct()["O"]); lo = 2 * (math.log(w) - lk("R11"))
        else: return None, None
        gs = 361.7 - 0.07268 * T                                            # 0.5 S2 + O2 = SO2
        return lo / ln10, 2 * (math.log(ps) - lo - gs / (R_KJ * T)) / ln10
    def driving(self, r):
        """Actual Gibbs energy change (kJ per extent) at bath activities."""
        T = r["T"]; RT = R_KJ * T; ps = r["p_so2"]; po, _ = self.potentials(r); c = self.slag_comp(); n = self.s.n; out = {}
        if po is None or c is None: return {k: None for k in RXN_LIVE}
        L = lambda x: math.log(max(x, 1e-9)); lo2 = L(max(0.002, (1 - r["eta"]) * 0.21))
        nsl = n[5] + 2 * n[6] + n[7] + n[8] + n[9] + n[10] * 2 + 2 * n[11]; a2 = self.P["kin"]["g_cu2o"] * 2 * n[11] / nsl
        q = {"R1": L(r["a_feo"]) + L(ps) - L(r["a_fes"]) - 1.5 * lo2, "R3": L(a2) + L(ps) - L(r["a_cu2s"]) - 1.5 * lo2, "R4": L(ps) - 2 * L(a2) - L(r["a_cu2s"]),
             "R7": 10 * L(r["a_feo"]) + L(ps) - L(r["a_fes"]) - 3 * L(r["a_mt"]), "R10": L(r["a_cu2s"]) + L(r["a_feo"]) - L(a2) - L(r["a_fes"])}
        return {k: dg0(REACTIONS[k]["nu"], T) + RT * q[k] for k in RXN_LIVE}

    def _record(self, r):
        s = self.s; self._tel_next = s.t + self.cfg["numerics"]["telemetry_s"]; row = self.telemetry(r)
        for k, v in row.items(): self.hist.setdefault(k, []).append(v)

    def telemetry(self, r=None):
        s = self.s; n = s.n; T = self.T; b = self.cfg["blast"]; tot = self.totals; geo = self.P["geo"]
        blowing = self.stage in BLOW and self.ctl["flow"] > 0
        mp, bp, sc = self.matte_pct(), self.metal_pct(), self.slag_comp(); cu_d, cu_e = self.slag_cu()
        msl = self.mass("slag") + self.mass("entrained"); vols = solver.volumes(n, self.P["rho"])
        row = dict(t_min=s.t / 60, stage=self.stage, T_C=T - 273.15 if T else None, matte_kg=self.mass("matte"), metal_kg=self.mass("metal"), slag_kg=msl, flux_solid_kg=self.mass("flux"), coolant_solid_kg=self.mass("coolant"),
                   matte_Cu=mp["Cu"], matte_Fe=mp["Fe"], matte_S=mp["S"], blister_Cu=bp["Cu"], blister_S=bp["S"], blister_O=bp["O"], bulk_S=self.bulk_s_pct())
        for k in ("FeO", "Fe3O4", "SiO2", "CaO", "MgO", "Al2O3", "Cu2O"): row["slag_" + k] = sc["wt"][k] if sc and msl > 200 else None
        ok = sc and msl > 200
        row.update(slag_SiO2_Fe=sc["sio2_over_fe"] if ok else None, slag_Fe3_Fe=sc["fe3_over_fe"] if ok else None, slag_Fe_total=sc["fe_total_pct"] if ok else None,
                   slag_Cu_total=100 * (cu_d + cu_e) / msl if ok else None, slag_Cu_oxidic=100 * cu_d / msl if ok else None, slag_Cu_entrained=100 * cu_e / msl if ok else None)
        liq = slagmod.liquidus(sc["wt"], self.P["slag"]) if ok else None
        row.update(slag_liquidus_C=liq - 273.15 if liq else None, superheat_K=T - liq if liq and T else None, slag_visc=r["mu"] if ok and r and r.get("mu") else None, slag_solid_pct=100 * r["solid"] if ok and r and r.get("T") else None)
        L = geo.level(sum(vols)); row.update(level_m=L, level_metal_m=geo.level(vols[1]), level_matte_m=geo.level(vols[1] + vols[0]), fill_pct=100 * sum(vols) / geo.volume)
        g = r["gas"] if r and blowing else [0.0] * 5; gt = sum(g); al = r["alloc"] if r and blowing else [0.0] * 6
        u, air, ox = getattr(self, "last_u", (None, 0.0, 0.0)) if blowing else (None, 0.0, 0.0)
        oin = r["o2_in"] if r and blowing else 0.0
        row.update(blast=self.ctl["flow"] if blowing else 0.0, blast_O2_pct=100 * self.ctl["o2"] if blowing else None, air=air, oxygen=ox, flux_rate=self.ctl["flux"] if blowing else 0.0, coolant_rate=self.ctl["coolant"] if blowing else 0.0,
                   o2_eff=100 * r["eta"] if blowing and r else None, tuyere_submergence_m=r["sub"] if blowing and r else None, accretion=s.accretion)
        for i, k in enumerate(("o2_FeS", "o2_magnetite", "o2_Cu2S_oxide", "o2_Cu2S_net", "o2_dissolved")): row[k] = 100 * al[i] / oin if oin else 0.0
        row["o2_slip"] = max(0.0, 100 - sum(row[k] for k in ("o2_FeS", "o2_magnetite", "o2_Cu2S_oxide", "o2_Cu2S_net", "o2_dissolved"))) if oin else 0.0
        # blast pressure: hydrostatic head + orifice loss, using actual density at the tuyere
        if blowing and r:
            avail = max(0.05, 1 - self.P["kin"]["accr_block"] * s.accretion); rhoL = (row["matte_kg"] + row["metal_kg"] + msl) / max(1e-6, sum(vols)); head = rhoL * 9.81 * max(0, r["sub"]) / 1000
            a = math.pi / 4 * geo.d_tuy ** 2 * s.n_tuy * avail; pabs = 101.3 + head + 40
            for _ in range(3):
                w = self.ctl["flow"] / 60 * (b["blast_temperature_K"] / 273.15) * (101.325 / pabs) / a; rg = 1.293 * 273.15 / b["blast_temperature_K"] * pabs / 101.325; pabs = 101.3 + head + 2.6 * 0.5 * rg * w * w / 1000
            row.update(blast_kPa=pabs - 101.3, tuyere_velocity=w)
        else: row.update(blast_kPa=0.0, tuyere_velocity=0.0)
        cap, fug, tcap = gasmod.capture(g, T or 300.0, b["capture_fraction"], b["ingress_ratio"], self.cfg["thermal"]["t_amb"])
        ct = sum(cap); dry = ct - cap[3]
        row.update(gas_nm3min=gt * VM_NORMAL * 60, gas_SO2=100 * g[2] / gt if gt else 0.0, gas_O2=100 * g[0] / gt if gt else 0.0, gas_N2=100 * g[1] / gt if gt else 0.0, gas_H2O=100 * g[3] / gt if gt else 0.0,
                   hood_nm3min=ct * VM_NORMAL * 60, hood_SO2=100 * cap[2] / ct if ct else 0.0, hood_SO2_dry=100 * cap[2] / dry if dry else 0.0, hood_O2=100 * cap[0] / ct if ct else 0.0, hood_T_C=tcap - 273.15,
                   fugitive_SO2_kgmin=fug[2] * 64.058 * 60, so2_kgmin=g[2] * 64.058 * 60)
        # analyser: transport delay then first-order lag on the captured stream
        self.an_buf.append((s.t, row["hood_SO2"], row["hood_O2"])); d = b["analyzer_delay_s"]; src = self.an_buf[0]
        for e in self.an_buf:
            if e[0] <= s.t - d: src = e
        f = 1 - math.exp(-self.cfg["numerics"]["telemetry_s"] / b["analyzer_lag_s"]); s.an_so2 += f * (src[1] - s.an_so2); s.an_o2 += f * (src[2] - s.an_o2)
        row.update(an_SO2=s.an_so2, an_O2=s.an_o2)
        # heat flows in MW
        if r and r.get("T"):
            hin = (u["h_gas"] if u else 0.0); hg = sum(g[i] * (HG15[i] + CPG[i] / 1000 * (T - TREF)) for i in range(5)); ref = sum(g[i] * (h_gas(GASES[i], 298.15)) for i in range(5)); rb = sum(u["gas"][i] * h_gas(GASES[i], 298.15) for i in range(5)) if u else 0.0
            a1 = al; row.update(q_reaction_MW=a1[0] / 1.5 * 484 + a1[1] * 2 * 356 + a1[2] / 1.5 * 348 + a1[3] * 223 + a1[4] * 150, q_offgas_MW=hg - ref, q_blast_MW=hin - rb, q_mouth_MW=r["q_mouth"] / 1e6, q_lining_MW=r["q_lining"] / 1e6, q_shell_MW=r["q_shell"] / 1e6)
        else: row.update(q_reaction_MW=0.0, q_offgas_MW=0.0, q_blast_MW=0.0, q_mouth_MW=0.0, q_lining_MW=0.0, q_shell_MW=0.0)
        row.update(T_face_C=s.tface - 273.15, T_ref1_C=s.tn[0] - 273.15, T_ref2_C=s.tn[1] - 273.15, T_ref3_C=s.tn[2] - 273.15, T_shell_C=s.tn[3] - 273.15, wear_mm=1000 * s.wear)
        if r and blowing and r.get("T"):
            po, ps = self.potentials(r); dg = self.driving(r)
        else: po = ps = None; dg = {k: None for k in RXN_LIVE}
        row.update(log_pO2=po, log_pS2=ps, **{"dG_" + k: v for k, v in dg.items()})
        for k in solver.R_KEYS: row["ext_" + k] = s.ext[k]
        tab = self.element_table(); by = {x["element"]: x for x in tab}
        cuin = by["Cu"]["initial"] + by["Cu"]["total_in"]; fein = by["Fe"]["initial"] + by["Fe"]["total_in"]; sin = by["S"]["initial"] + by["S"]["total_in"]
        so2S = by["S"]["outputs"].get("offgas", 0.0)
        feS = (n[M_FES] + n[E_FES] + n[C_FES]) * 55.845
        fe_out_ox = by["Fe"]["outputs"].get("slag", 0.0)
        row.update(fe_removal=100 * (1 - feS / fein) if fein > 1 else None, s_removal=100 * so2S / sin if sin > 1 else None,
                   cu_in_slag_kg=by["Cu"]["outputs"].get("slag", 0.0) + cu_d + cu_e, cu_recovery=100 * (1 - (by["Cu"]["outputs"].get("slag", 0.0) + cu_d + cu_e + by["Cu"]["outputs"].get("dust", 0.0)) / cuin) if cuin > 1 else None,
                   so2_total_t=tot["so2_kg"] / 1000, o2_total_nm3=tot["o2_nm3"], flux_total_kg=tot["flux"], coolant_total_kg=tot["coolant"], matte_total_kg=tot["matte"], slag_out_kg=tot["slag_out"], blister_out_kg=tot["blister"],
                   dust_kg=sum(s.dust[i] * MW_V[i] for i in range(N)), blow_min=s.blow_s / 60, res_mass_pct=max(abs(x["residual_pct"]) for x in tab), res_energy_pct=abs(self.energy_table()["residual_pct"]))
        return row

    # ---------- balances
    def element_table(self): return self.ledger.close(self.s.n, self.s.gas_in, self.s.gas_out, self.s.dust, self.s.refr_mgo)
    def energy_table(self):
        h = self.s.heat; hnow = self.s.h_bath + self.s.h_flux + self.s.h_cool
        d = self.energy.close(hnow, {"blast": h["blast_in"], "refractory MgO": h["refr_mgo_in"]}, {"offgas": h["offgas_out"], "mouth": h["mouth_out"], "lining": h["lining_out"], "dust": h["dust_out"]}, max(self.totals["heat_gen"], 1.0))
        lin = self._lining_h(); d["lining"] = dict(initial=self.h_lin0, received=h["lining_out"] - h["lining_to_mouth"], shell_loss=h["shell_amb"], stored=lin, residual_MJ=self.h_lin0 + h["lining_out"] - h["lining_to_mouth"] - h["shell_amb"] - lin)
        return d
    def refractory_profile(self): return thermal.profile(self.P["lin"], self.s.tn, self.s.tface, self.s.wear)

    # ---------- checkpoint
    KEEP = ["cfg", "batch_id", "stage", "stage_t0", "stage_log", "ctl", "flux_mat", "cool_mat", "covered", "h_lin0", "totals", "products", "feeds", "events", "seq", "keys", "hist", "version", "_tel_next", "recipe", "ip", "step_state", "auto", "policy", "done", "acid_ok", "gas_quality"]
    def dump(self):
        d = {k: getattr(self, k) for k in self.KEEP}
        d.update(state=self.s.dump(), ledger=self.ledger.dump(), energy=self.energy.dump(), t0=self.t0.isoformat(), an_buf=list(self.an_buf), model=self.MODEL_VERSION)
        return d
    @classmethod
    def load(cls, d):
        o = cls.__new__(cls)
        for k in cls.KEEP: setattr(o, k, d[k])
        o.P = build_params(o.cfg); o.materials = {**C.materials(), **o.cfg.get("materials", {})}; o.s = solver.State.load(d["state"]); o.ledger = ElementLedger.load(d["ledger"]); o.energy = EnergyLedger.load(d["energy"])
        o.t0 = datetime.fromisoformat(d["t0"]); o.an_buf = deque([tuple(x) for x in d["an_buf"]], maxlen=400); o.last = None; o.failure = None; o.last_valid = None; o.util_true = 1.0
        return o
