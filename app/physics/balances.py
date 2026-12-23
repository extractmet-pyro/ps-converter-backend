"""Independent boundary ledgers. They see only what crosses the vessel boundary, never reaction extents."""
from .species import ELEMENTS, element_kg, element_kg_gas

class ElementLedger:
    """Cumulative element masses (kg). Residual = initial + in - out - inventory."""
    def __init__(self, n0):
        self.initial = list(map(float, element_kg(n0)))
        self.inn = {}; self.out = {}
    def add_in(self, stream, vec):
        cur = self.inn.setdefault(stream, [0.0] * len(ELEMENTS))
        for i, v in enumerate(vec): cur[i] += float(v)
    def add_out(self, stream, vec):
        cur = self.out.setdefault(stream, [0.0] * len(ELEMENTS))
        for i, v in enumerate(vec): cur[i] += float(v)
    def close(self, n, gas_in, gas_out, dust, refr_mgo):
        """gas_in/gas_out: cumulative kmol by gas; dust: cumulative condensed kmol; refr_mgo: kmol MgO from lining."""
        inn = {k: list(v) for k, v in self.inn.items()}; out = {k: list(v) for k, v in self.out.items()}
        inn["blast"] = list(map(float, element_kg_gas(gas_in)))
        r = [0.0] * len(ELEMENTS); r[ELEMENTS.index("Mg")] = 24.305 * refr_mgo; r[ELEMENTS.index("O")] = 15.999 * refr_mgo
        inn["refractory"] = r
        out["offgas"] = list(map(float, element_kg_gas(gas_out)))
        out["dust"] = list(map(float, element_kg(dust)))
        inv = list(map(float, element_kg(n)))
        table = []
        for i, e in enumerate(ELEMENTS):
            ti = sum(v[i] for v in inn.values()); to = sum(v[i] for v in out.values())
            res = self.initial[i] + ti - to - inv[i]
            scale = max(self.initial[i] + ti, 1.0)     # 1 kg floor for near-zero elements
            table.append(dict(element=e, initial=self.initial[i], inputs={k: v[i] for k, v in inn.items()}, outputs={k: v[i] for k, v in out.items()},
                              total_in=ti, total_out=to, inventory=inv[i], residual_kg=res, residual_pct=100 * res / scale))
        return table
    def dump(self): return dict(initial=self.initial, inn=self.inn, out=self.out)
    @classmethod
    def load(cls, d):
        o = cls.__new__(cls); o.initial, o.inn, o.out = list(d["initial"]), {k: list(v) for k, v in d["inn"].items()}, {k: list(v) for k, v in d["out"].items()}
        return o

class EnergyLedger:
    """Cumulative MJ on the absolute enthalpy basis; reaction heat is implicit in species enthalpies and is never added again."""
    def __init__(self, h0):
        self.h0 = h0; self.inn = {}; self.out = {}
    def add_in(self, k, v): self.inn[k] = self.inn.get(k, 0.0) + v
    def add_out(self, k, v): self.out[k] = self.out.get(k, 0.0) + v
    def close(self, h_now, flows_in, flows_out, scale):
        inn = dict(self.inn); out = dict(self.out)
        for k, v in flows_in.items(): inn[k] = inn.get(k, 0.0) + v
        for k, v in flows_out.items(): out[k] = out.get(k, 0.0) + v
        res = self.h0 + sum(inn.values()) - sum(out.values()) - h_now
        return dict(initial=self.h0, inputs=inn, outputs=out, inventory=h_now, residual_MJ=res, scale_MJ=scale, residual_pct=100 * res / max(scale, 1.0),
                    scale_basis="gross heat released by oxidation reactions, for reference only")
    def dump(self): return dict(h0=self.h0, inn=self.inn, out=self.out)
    @classmethod
    def load(cls, d):
        o = cls(d["h0"]); o.inn, o.out = dict(d["inn"]), dict(d["out"]); return o
