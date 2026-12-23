from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_mode: str = "demo"                                  # demo | enterprise
    database_url: str = "sqlite:///./ps_twin.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173"
    jwt_secret: str = ""                                    # required in enterprise mode; random per process in demo if empty
    jwt_ttl_min: int = 480
    demo_max_role: str = "engineer"
    oidc_issuer: str = ""; oidc_audience: str = ""; oidc_jwks_url: str = ""
    max_batches_per_session: int = 6
    max_live_batches: int = 24
    job_workers: int = 2
    rate_per_s: float = 25.0; rate_burst: int = 80
    max_upload_mb: int = 5
    checkpoint_s: float = 60.0
    stale_timeout_s: float = 300.0
    @property
    def origins(self): return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip() and o.strip() != "*"]
@lru_cache
def get_settings(): return Settings()
