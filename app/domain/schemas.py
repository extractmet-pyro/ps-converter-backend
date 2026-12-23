"""Request schemas. Unknown fields are rejected everywhere."""
from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field
class Strict(BaseModel): model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
class SessionReq(Strict): role: Literal["viewer", "operator", "adviser", "engineer"] = "engineer"; name: str = Field("demo", max_length=40)
class MaterialIn(Strict):
    name: str = Field(max_length=80); kind: Literal["molten_matte", "flux", "coolant"]; assay_pct: dict[str, float]; moisture_pct: float = 0.0; temperature_K: Optional[float] = Field(None, ge=250, le=1650); lot: str = Field("USER", max_length=40)
class PlantIn(Strict): util: float = Field(1.0, ge=0.6, le=1.3); loss: float = Field(1.0, ge=0.4, le=3.0); hidden: bool = True; noise: bool = True; fault: Optional[Literal["analyser_drift", "analyser_failed", "pyrometer_failed"]] = None
class BatchIn(Strict):
    name: str = Field("Batch", max_length=120); mode: Literal["SIMULATION", "REPLAY", "SHADOW"] = "SIMULATION"; scenario: Optional[str] = Field(None, max_length=40); preset: Optional[str] = Field(None, max_length=20); overrides: dict[str, dict[str, float]] = {}; recipe: Optional[list[dict[str, Any]]] = None
    materials: dict[str, MaterialIn] = {}; policy: dict[str, Any] = {}; plant: Optional[PlantIn] = None; seed: int = Field(7, ge=0, le=2**31 - 1); auto: bool = True; replay_csv: Optional[str] = Field(None, max_length=5_000_000)
class EventIn(Strict):
    event_type: Literal["MATTE_CHARGE", "FLUX_CHARGE", "COOLANT_CHARGE", "START_SLAG_BLOW", "START_COPPER_BLOW", "STOP_BLOW", "INTERRUPT", "SKIM", "HOLD", "TAP", "SET_CONTROLS", "TUYERE_PUNCH", "SET_PERMISSIVE", "SET_AUTO", "SET_TUYERES"]
    mass_kg: Optional[float] = None; temperature_K: Optional[float] = None; assay_mass_fraction: Optional[dict[str, float]] = None; material: Optional[str] = Field(None, max_length=40); fraction: Optional[float] = None; flow_nm3min: Optional[float] = None; o2_fraction: Optional[float] = None; flux_kgmin: Optional[float] = None; coolant_kgmin: Optional[float] = None
    permissive: Optional[Literal["acid_plant", "hood", "interlocks"]] = None; value: Optional[bool] = None; count: Optional[int] = None; event_time: Optional[str] = Field(None, max_length=40); reason: str = Field("", max_length=200); expected_version: Optional[int] = None; idempotency_key: Optional[str] = Field(None, max_length=80)
class ActionIn(Strict): minutes: float = Field(5.0, gt=0, le=720); speed: Optional[float] = Field(None, ge=1, le=1200)
class TelemetryRow(Strict):
    time_s: float = Field(ge=0); event: Literal["", "MATTE_CHARGE", "FLUX_CHARGE", "COOLANT_CHARGE", "SLAG_BLOW", "COPPER_BLOW", "BLOW_STOP", "SKIM", "HOLD", "TAP"] = ""; mass_kg: Optional[float] = None; material: str = ""; Cu: Optional[float] = None; Fe: Optional[float] = None; S: Optional[float] = None; temperature_K: Optional[float] = None; fraction: Optional[float] = None
    blast_nm3min: Optional[float] = None; o2_fraction: Optional[float] = None; flux_kgmin: Optional[float] = None; coolant_kgmin: Optional[float] = None; so2_pct: Optional[float] = None; o2_pct: Optional[float] = None; bath_T_K: Optional[float] = None; fe_lab_pct: Optional[float] = None; sample_time_s: Optional[float] = None; quality: Literal["", "GOOD", "UNCERTAIN", "BAD", "STALE", "MISSING"] = "GOOD"
class TelemetryIn(Strict): rows: list[TelemetryRow] = Field(max_length=5000)
class MpcIn(Strict): use_hybrid: bool = True; deadline_s: Optional[float] = Field(None, ge=0.05, le=60); T_ref_C: Optional[float] = Field(None, ge=1180, le=1270)
class ReviewIn(Strict): decision: Literal["ACCEPTED", "REJECTED"]; reason: str = Field("", max_length=400)
class ScenarioIn(Strict): label: str = Field("scenario", max_length=80); batch_id: Optional[str] = Field(None, max_length=64); scenario: Optional[str] = Field(None, max_length=40); preset: Optional[str] = Field(None, max_length=20); overrides: dict[str, dict[str, float]] = {}; recipe: Optional[list[dict[str, Any]]] = None; policy: dict[str, Any] = {}; changes: dict[str, float] = {}
class CostIn(Strict): currency: str = Field(max_length=8); date: str = Field(max_length=20); rates: dict[Literal["oxygen_nm3", "flux_t", "blast_air_1000nm3", "coolant_t"], float]
class ScheduleIn(Strict): batch_id: Optional[str] = None; converters: int = Field(3, ge=1, le=4); gas_cap_nm3min: float = Field(2800, ge=200, le=20000); matte_ready_min: list[int] = Field([0, 60, 120], max_length=4)
