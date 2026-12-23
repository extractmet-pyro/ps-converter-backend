"""Registry of live batches, the real-time ticker, checkpoints and long-running analyses."""
import threading, time, uuid
from ..domain import config as C
from ..domain.exceptions import *      # noqa: F401,F403
from ..physics.converter import ConverterTwin
from ..control import mpc
from ..control.scheduling import cycle_from_history, schedule
from .batch_service import BatchRuntime
from .job_service import Jobs
from .report_service import kpis, material_table

class SimulationService:
    def __init__(self, repo, st):
        self.repo, self.st = repo, st; self.live = {}; self.jobs = Jobs(st.job_workers); self.lock = threading.Lock(); self.stop = threading.Event(); self.cycle = None
        self.th = threading.Thread(target=self._loop, daemon=True, name="ticker"); self.th.start()
    def _loop(self):
        last = time.time()
        while not self.stop.wait(0.5):
            now = time.time(); w = min(2.0, now - last); last = now
            for r in list(self.live.values()):
                try:
                    if r.status == "RUNNING": r.tick(w)
                    if r.tw.version != r.saved_v and (now - r.saved_wall > self.st.checkpoint_s or r.status != "RUNNING"): self.save(r)
                except Exception as e: r.status = "FAILED"; r.failure = dict(reason="INTERNAL", message=type(e).__name__)
            if len(self.live) > self.st.max_live_batches:
                for r in sorted((r for r in self.live.values() if r.status != "RUNNING"), key=lambda r: r.touch)[:len(self.live) - self.st.max_live_batches]: self.save(r); self.live.pop(r.id, None)
    def save(self, r):
        with r.lock:
            v = r.tw.version; self.repo.save(dict(id=r.id, tenant=r.tenant, name=r.name, mode=r.mode, status=r.status, stage=r.tw.stage, version=v, config_hash=C.config_hash(r.tw.cfg), model_version=r.tw.MODEL_VERSION), r.dump(), r.tw.events); r.saved_v = v; r.saved_wall = time.time()
    def create(self, tenant, o):
        if len(self.repo.list(tenant)) >= self.st.max_batches_per_session: raise Forbidden("BATCH_QUOTA", f"this session may keep {self.st.max_batches_per_session} batches; delete one first")
        r = BatchRuntime.create("b-" + uuid.uuid4().hex[:10], tenant, o); r._alarms(); self.save(r); self.live[r.id] = r; return r
    def get(self, bid, tenant) -> BatchRuntime:
        r = self.live.get(bid)
        if r is None:
            if self.repo.tenant_of(bid) != tenant: raise NotFound("BATCH_NOT_FOUND", "no such batch")
            _, d = self.repo.load(bid); r = BatchRuntime.restore(bid, tenant, d); r.saved_v = r.tw.version
            with self.lock: r = self.live.setdefault(bid, r)
        if r.tenant != tenant: raise NotFound("BATCH_NOT_FOUND", "no such batch")
        r.touch = time.time(); return r
    def delete(self, bid, tenant): r = self.get(bid, tenant); r.status = "PAUSED"; self.live.pop(bid, None); self.repo.delete(bid)
    # ---------- jobs
    def run_to_end(self, r):
        r.status = "RUNNING_FAST"
        def fn(cancel, prog):
            n = 0; est = 26000
            while not r.tw.done and not cancel() and r.status == "RUNNING_FAST": r.step(300); n += 1; prog(min(0.99, r.tw.s.t / est), r.tw.stage); time.sleep(0.002)
            if r.status == "RUNNING_FAST": r.status = "COMPLETE" if r.tw.done else "PAUSED"
            self.save(r); return dict(status=r.status, t_min=r.tw.s.t / 60)
        return self.jobs.submit(r.tenant, "run_to_end", fn, r.id)
    def mpc_job(self, r, use_hybrid=True, deadline=None, T_ref=None):
        gate = r.gate()
        if gate:
            rec = dict(id=str(uuid.uuid4()), status="SUPPRESSED", actionable=False, reasons=gate, t_min=r.tw.s.t / 60, stage=r.tw.stage, expiry_min=0, message="No new move is offered. Follow the plant-approved procedure.", model_version=r.tw.MODEL_VERSION); r.rec = rec; self.repo.save_rec(rec, r.id, r.tenant)
            return self.jobs.submit(r.tenant, "mpc", lambda c, p: rec, r.id)
        with r.lock:
            m, h = r.tr.advice_twin(); ml = r.tr.last_ml; util, loss = m.P["kin"]["util_mult"], m.P["kin"]["loss_mult"]; m.P["kin"]["util_mult"] = m.P["kin"]["loss_mult"] = 1.0
            c = ConverterTwin.load(m.dump()); c.s = m.s.copy(); c.last = m.last; c.recipe, c.ip, c.auto = [dict(x) for x in r.tw.recipe], r.tw.ip, r.tw.auto; c.ctl = dict(r.tw.ctl)
        if use_hybrid and ml and ml["active"]: util = 0.5 * (util + ml["mult"])            # estimator and learned correction agree within their bands; average them
        c.P["kin"]["util_mult"], c.P["kin"]["loss_mult"] = (util, loss) if use_hybrid else (1.0, 1.0); sd = h["sd_ln_util"]
        def fn(cancel, prog):
            o = mpc.solve(c, sd_util=sd, deadline_s=deadline, cancel=cancel, progress=prog, T_ref=T_ref); o.update(expiry_min=5.0, estimate_source="estimator + hybrid ML" if use_hybrid and ml and ml["active"] else "estimator" if use_hybrid else "physics only", util_used=util if use_hybrid else 1.0)
            if not o["actionable"]: o["reasons"] = [dict(code=o["status"], message="No new move is offered. Follow the plant-approved procedure.")]
            r.rec = o; self.repo.save_rec(o, r.id, r.tenant); return o
        return self.jobs.submit(r.tenant, "mpc", fn, r.id)
    def scenario_job(self, tenant, o, base=None):
        """What-if branch: always a separate object, never the active batch."""
        if base is not None:
            with base.lock: d = base.dump(); keep = base.tw.s.t
            b = BatchRuntime.restore("branch", tenant, d)
            ch = o.get("changes", {}); 
            for x in b.tw.recipe[b.tw.ip:]:
                if x["op"] in ("slag_blow", "copper_blow"):
                    for k in ("flow", "o2"):
                        if k in ch: x[k] = ch[k]
            if b.tw.stage in ("SLAG_BLOW", "COPPER_BLOW"): b.tw.set_controls(ch.get("flow"), ch.get("o2"), log=False)
            for k, v in (o.get("policy") or {}).items():
                if k in b.tw.cfg["policy"]: b.tw.cfg["policy"][k] = v
        else: b = BatchRuntime.create("branch", tenant, o); keep = 0.0
        def fn(cancel, prog):
            while not b.tw.done and not cancel() and b.tw.s.t < 16 * 3600: b.plant.advance(300); prog(min(0.99, b.tw.s.t / 26000), b.tw.stage); time.sleep(0.001)
            h = b.tw.hist; st = max(1, len(h["t_min"]) // 300); ks = ["t_min", "stage", "T_C", "matte_Fe", "matte_Cu", "blister_S", "blister_O", "slag_Fe3O4", "slag_SiO2_Fe", "matte_kg", "metal_kg", "slag_kg", "hood_SO2", "coolant_rate", "cu_in_slag_kg"]
            return dict(label=o.get("label", "scenario"), branched_at_min=keep / 60, kpis=kpis(b.tw), products=material_table(b.tw)["outputs"], trends={k: h[k][::st] for k in ks})
        return self.jobs.submit(tenant, "scenario", fn)
    def schedule(self, r, n, cap, ready):
        if r and r.tw.done: prof = cycle_from_history(r.tw.hist)
        else:
            if self.cycle is None: t = ConverterTwin(); t.run(20 * 3600, dt=10.0); self.cycle = cycle_from_history(t.hist)
            prof = self.cycle
        return schedule(prof, n, cap, matte_ready_min=ready)
