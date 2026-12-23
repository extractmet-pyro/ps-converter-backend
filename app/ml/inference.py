"""Hybrid correction service. Returns a bounded multiplier for oxygen uptake, or exactly 1.0 with reasons when it must fall back."""
import math
from . import registry, features, ood
CAP = 0.35          # |ln multiplier| cap on the learned correction
class HybridModel:
    def __init__(self, name="uptake_hybrid"):
        self.err = None
        try: self.art = registry.load(name)
        except Exception as e: self.art, self.err = None, str(e)
    @property
    def ready(self): return self.art is not None
    def predict(self, h, i, n_tuy, sc=1.0, est_ln_util=0.0, fresh=True):
        if not self.ready: return dict(mult=1.0, active=False, reasons=[self.err or "NO_MODEL"], lo=None, hi=None, ood=None)
        if self.art["features"] != features.NAMES: return dict(mult=1.0, active=False, reasons=["FEATURE_SCHEMA_MISMATCH"], lo=None, hi=None, ood=None)
        if not fresh: return dict(mult=1.0, active=False, reasons=["STALE_INPUT"], lo=None, hi=None, ood=None)
        x = features.build(h, i, n_tuy, sc, est_ln_util); o = ood.check(self.art["ood"], x, features.NAMES)
        mid = registry.eval_gbr(self.art["mean"], x); q = self.art["conformal_q"]["COPPER_BLOW" if x[0] else "SLAG_BLOW"]
        lo = registry.eval_gbr(self.art["q10"], x) - q; hi = registry.eval_gbr(self.art["q90"], x) + q
        if o["ood"]: return dict(mult=1.0, active=False, reasons=["OUT_OF_DISTRIBUTION"] + o["outside"], lo=math.exp(lo), hi=math.exp(hi), ood=o)
        m = max(-CAP, min(CAP, mid))
        return dict(mult=math.exp(m), active=True, reasons=["CAPPED"] if m != mid else [], lo=math.exp(lo), hi=math.exp(hi), ood=o, sd_ln=max(0.01, (hi - lo) / 2.56), version=self.art["version"])
