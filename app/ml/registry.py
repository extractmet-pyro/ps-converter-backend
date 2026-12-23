"""Safe JSON artifact store: tree ensembles are plain arrays (no pickle), SHA-256 pinned in registry.json."""
import hashlib, json, pathlib
from ..domain.exceptions import ConfigError
DIR = pathlib.Path(__file__).resolve().parents[2] / "data" / "models"

def export_gbr(m):
    trees = []
    for e in m.estimators_[:, 0]:
        t = e.tree_; trees.append([t.feature.tolist(), [round(float(x), 6) for x in t.threshold], t.children_left.tolist(), t.children_right.tolist(), [round(float(x), 7) for x in t.value[:, 0, 0]]])
    import numpy as np
    base = float(np.ravel(m.init_.predict(np.zeros((1, m.n_features_in_))))[0])
    return dict(kind="gbr", base=base, lr=float(m.learning_rate), trees=trees)

def eval_gbr(g, x):
    s = 0.0
    for f, th, l, r, v in g["trees"]:
        i = 0
        while l[i] != -1: i = l[i] if x[f[i]] <= th[i] else r[i]
        s += v[i]
    return g["base"] + g["lr"] * s

def digest(path): return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()
def save(name, art):
    DIR.mkdir(parents=True, exist_ok=True); p = DIR / f"{name}.json"; p.write_text(json.dumps(art, separators=(",", ":")))
    reg = load_registry(); reg[name] = dict(file=p.name, sha256=digest(p), version=art["version"], trained=art["trained"], synthetic=art["synthetic"], approved_for=["SIMULATION", "REPLAY"], metrics=art.get("metrics", {}), card=art.get("card", {}))
    (DIR / "registry.json").write_text(json.dumps(reg, indent=1)); return p
def load_registry():
    p = DIR / "registry.json"; return json.loads(p.read_text()) if p.exists() else {}
def load(name):
    reg = load_registry()
    if name not in reg: return None
    p = DIR / reg[name]["file"]
    if digest(p) != reg[name]["sha256"]: raise ConfigError("MODEL_HASH_MISMATCH", f"artifact {name} does not match its registered SHA-256")
    return json.loads(p.read_text())
