"""Configuration loading and validation. Every physical parameter is a record with value, unit, provenance, range and status."""
import copy, hashlib, json, pathlib
from functools import lru_cache
from typing import Any, Literal, Optional
import yaml
from pydantic import BaseModel, ConfigDict, model_validator
from .exceptions import ConfigError

ROOT = pathlib.Path(__file__).resolve().parents[2]
CFG_DIR = ROOT / "config"

class Param(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: float
    unit: str
    provenance: Literal["measured", "literature", "fitted", "illustrative"]
    source: str = ""
    min: float
    max: float
    uncertainty_pct: float = 20.0
    status: Literal["demo-unapproved", "plant-approved", "calibrated"] = "demo-unapproved"
    effective: Optional[str] = None
    critical: bool = False
    @model_validator(mode="after")
    def _range(self):
        if not (self.min <= self.value <= self.max):
            raise ValueError(f"value {self.value} outside admissible range [{self.min}, {self.max}]")
        return self

class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str; synthetic: bool; approved: bool; revision: str; effective: Optional[str] = None

class PlantConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: Profile
    geometry: dict[str, Param]; thermal: dict[str, Param]; blast: dict[str, Param]; density: dict[str, Param]
    kinetics: dict[str, Param]; numerics: dict[str, Param]; targets: dict[str, Param]
    stage_tilt_deg: dict[str, float]; stage_duration_s: dict[str, float]
    default_policy: dict[str, Any]; default_recipe: list[dict[str, Any]]

def _yaml(name):
    with open(CFG_DIR / name, encoding="utf-8") as f: return yaml.safe_load(f)

@lru_cache
def raw():
    plant = _yaml("demo_plant.yaml")
    try: PlantConfig.model_validate(plant)
    except Exception as e: raise ConfigError("INVALID_PLANT_CONFIG", str(e))
    return dict(plant=plant, thermo=_yaml("thermo.yaml"), limits=_yaml("limits.yaml"), mpc=_yaml("mpc.yaml"), materials=_yaml("materials.yaml"),
                presets=_yaml("presets.yaml"), tags=_yaml("tags.yaml") if (CFG_DIR / "tags.yaml").exists() else {})

def required_keys():
    p = raw()["plant"]
    return {s: list(p[s]) for s in ("geometry", "thermal", "blast", "density", "kinetics", "numerics", "targets")}

def validate_plant_profile(plant: dict, limits: dict):
    """A non-synthetic profile must carry approved critical limits. Demo limits are never accepted for a plant."""
    cfg = PlantConfig.model_validate(plant)
    req = required_keys()
    for sec, keys in req.items():
        miss = set(keys) - set(plant[sec]); extra = set(plant[sec]) - set(keys)
        if miss or extra: raise ConfigError("CONFIG_KEYS", f"{sec}: missing {sorted(miss)}, unknown {sorted(extra)}")
    if not cfg.profile.synthetic:
        bad = [k for k, v in limits["limits"].items() if v.get("critical") and v.get("status") != "plant-approved"]
        if bad or not cfg.profile.approved:
            raise ConfigError("CRITICAL_LIMITS_NOT_APPROVED", f"plant profile rejected; unapproved critical limits: {bad}")
    return True

SECTION_FOR = ("geometry", "thermal", "blast", "density", "kinetics", "numerics", "targets")

def flat(overrides: dict | None = None, preset: str | None = None) -> dict:
    """Flattened numeric configuration with validated overrides: {'geometry': {...}, ...}."""
    r = raw(); plant = r["plant"]
    out = {s: {k: v["value"] for k, v in plant[s].items()} for s in SECTION_FOR}
    out["slag"] = {k: v["value"] for k, v in r["thermo"]["slag"].items()}
    ov = copy.deepcopy(overrides or {})
    if preset:
        pr = r["presets"]["presets"].get(preset)
        if pr is None: raise ConfigError("UNKNOWN_PRESET", f"no preset '{preset}'")
        ov["geometry"] = {**pr["geometry"], **ov.get("geometry", {})}
    for sec, vals in ov.items():
        ref = plant.get(sec) if sec != "slag" else r["thermo"]["slag"]
        if sec not in out: raise ConfigError("UNKNOWN_SECTION", f"unknown configuration section '{sec}'")
        for k, v in vals.items():
            if k not in ref: raise ConfigError("UNKNOWN_PARAMETER", f"unknown parameter {sec}.{k}")
            if not isinstance(v, (int, float)) or isinstance(v, bool) or v != v: raise ConfigError("BAD_VALUE", f"{sec}.{k} must be a number")
            if not (ref[k]["min"] <= v <= ref[k]["max"]):
                raise ConfigError("OUT_OF_RANGE", f"{sec}.{k} = {v} outside [{ref[k]['min']}, {ref[k]['max']}] {ref[k]['unit']}")
            out[sec][k] = float(v)
    if out["geometry"]["tuyeres_available"] > out["geometry"]["tuyere_count"]:
        raise ConfigError("INCONSISTENT", "tuyeres_available exceeds tuyere_count")
    if out["geometry"]["shell_inner_diameter_m"] - 2 * (out["geometry"]["working_lining_m"] + out["geometry"]["safety_lining_m"]) < 0.8:
        raise ConfigError("INCONSISTENT", "lining leaves less than 0.8 m working diameter")
    if out["geometry"]["mouth_length_m"] > 0.6 * out["geometry"]["shell_inner_length_m"]:
        raise ConfigError("INCONSISTENT", "mouth is longer than 60 % of the vessel")
    out["stage_tilt_deg"] = dict(plant["stage_tilt_deg"]); out["stage_duration_s"] = dict(plant["stage_duration_s"]); out["policy"] = dict(plant["default_policy"])
    out["limits"] = r["limits"]["limits"]; out["alarms"] = r["limits"]["alarms"]; out["mpc"] = r["mpc"]; out["profile"] = plant["profile"]
    return out

def config_hash(cfg):
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()[:12]

def materials(): return raw()["materials"]["materials"]
def presets(): return raw()["presets"]["presets"]
