"""Synthetic plant: the same conservative physics with hidden, deliberately unmodelled behaviour plus noisy, delayed sensors.
Used for training, estimator tests and the demo's 'measured' signals. synthetic = true, always."""
import math, random
from ..physics.converter import ConverterTwin, BLOW

class SyntheticPlant:
    def __init__(self, twin: ConverterTwin, seed=7, util=1.0, loss=1.0, hidden=True, noise=True):
        self.t = twin; self.rng = random.Random(seed); self.util0 = util; self.loss0 = loss; self.hidden = hidden; self.noise = noise; self.util_true = util; self.lab = []; self.next_T = 0.0; self.next_lab = 0.0; self.bias_so2 = 0.0; self.fault = None
    def hidden_util(self):
        """Hidden structure for the ML to learn: tuyere restriction, solids in slag, jet regime. Not known to the nominal model."""
        if not self.hidden: return self.util0
        tw = self.t; r = tw.last or {}; s = tw.s
        q = tw.ctl["flow"] / max(1, s.n_tuy) / 14.5 * (0.0508 / tw.P["geo"].d_tuy) ** 2
        x = -0.32 * max(0.0, s.accretion - 0.08) - 0.9 * (r.get("solid") or 0.0) + 0.07 * math.tanh(3 * (q - 1)) - (0.045 if tw.stage == "COPPER_BLOW" and s.n[2] > 1200 else 0.0)
        return self.util0 * math.exp(max(-0.3, min(0.15, x)))
    def advance(self, seconds):
        """Run the plant (with its own recipe if auto) in <= 30 s pieces, refreshing the hidden parameters."""
        k = self.t.P["kin"]; k["loss_mult"] = self.loss0; left = seconds
        while left > 1e-6 and not self.t.done:
            self.util_true = self.hidden_util(); k["util_mult"] = self.util_true; h = min(30.0, left); self.t.run(h); left -= h
    def sensors(self):
        """Readings available NOW. None = missing. Lab assays carry their sample time."""
        tw = self.t; h = tw.hist; g = self.rng.gauss if self.noise else (lambda a, b: a); out = dict(quality="GOOD")
        blowing = tw.stage in BLOW
        if self.fault == "analyser_failed": out.update(so2=None, o2=None, quality="BAD")
        else:
            drift = 0.0
            if self.fault == "analyser_drift": self.bias_so2 = min(2.5, self.bias_so2 + 0.02); drift = self.bias_so2
            out.update(so2=max(0.0, h["an_SO2"][-1] + g(0, 0.18) - drift), o2=max(0.0, h["an_O2"][-1] + g(0, 0.25)))
        out["T"] = None
        if tw.T and tw.s.t >= self.next_T and not self.fault == "pyrometer_failed": out["T"] = tw.T + g(0, 6.0); self.next_T = tw.s.t + 300
        if blowing and tw.stage == "SLAG_BLOW" and tw.s.t >= self.next_lab and tw.mass("matte") > 500:
            self.lab.append(dict(t_sample=tw.s.t, release=tw.s.t + 720, fe_pct=max(0.0, tw.matte_pct()["Fe"] + g(0, 0.20)))); self.next_lab = tw.s.t + 1500
        rel = [x for x in self.lab if x["release"] <= tw.s.t]
        if rel: x = rel[0]; self.lab.remove(x); out.update(fe_pct=x["fe_pct"], t_sample=x["t_sample"])
        return out
