"""Bounded, cancellable background jobs on a thread pool, off the event loop."""
import threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from ..domain.exceptions import NotFound, Unavailable, TwinError
class Jobs:
    def __init__(self, workers=2, cap=64): self.ex = ThreadPoolExecutor(workers, thread_name_prefix="job"); self.jobs = {}; self.cap = cap; self.lock = threading.Lock()
    def submit(self, tenant, kind, fn, batch_id=None):
        with self.lock:
            if sum(j["status"] in ("QUEUED", "RUNNING") for j in self.jobs.values()) >= 16: raise Unavailable("QUEUE_FULL", "too many jobs in progress; try again shortly")
            for k in [k for k, j in self.jobs.items() if j["status"] not in ("QUEUED", "RUNNING")][:max(0, len(self.jobs) - self.cap)]: del self.jobs[k]
            jid = str(uuid.uuid4()); j = dict(id=jid, tenant=tenant, kind=kind, batch_id=batch_id, status="QUEUED", progress=0.0, note="", result=None, error=None, created=time.time(), cancel=False); self.jobs[jid] = j
        def run():
            if j["cancel"]: j["status"] = "CANCELLED"; return
            j["status"] = "RUNNING"
            def prog(p, note=""): j["progress"], j["note"] = p, note
            try: j["result"] = fn(lambda: j["cancel"], prog); j["status"] = "CANCELLED" if j["cancel"] else "DONE"; j["progress"] = 1.0
            except TwinError as e: j["status"], j["error"] = "FAILED", dict(code=e.reason, message=e.message)
            except Exception as e: j["status"], j["error"] = "FAILED", dict(code="INTERNAL", message=type(e).__name__)
        self.ex.submit(run); return j
    def get(self, jid, tenant):
        j = self.jobs.get(jid)
        if not j or j["tenant"] != tenant: raise NotFound("JOB_NOT_FOUND", "no such job")
        return j
    def cancel(self, jid, tenant): j = self.get(jid, tenant); j["cancel"] = True; return j
    @staticmethod
    def view(j): return {k: v for k, v in j.items() if k not in ("tenant", "cancel")}
