from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_source_path = Path(__file__).resolve()
_repository_root = _source_path.parents[2]
PROJECT_ROOT = (
    _repository_root if (_repository_root / "backend").is_dir() else _source_path.parents[1]
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")
    app_env: str = "development"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    frontend_origin: str = "http://localhost:3000"
    mongodb_uri: str = "mongodb://127.0.0.1:27017"
    mongodb_database: str = "phishguard_ai"
    dev_auth_enabled: bool = False
    session_secret: str = Field(default="", min_length=32)
    session_ttl_hours: int = 12
    google_client_id: str = ""
    google_client_secret: str = ""
    admin_email: str = "hareesh.kummitha@gmail.com"
    admin_initial_password: str = Field(default="", repr=False)
    google_redirect_uri: str = "http://localhost:8000/api/v1/auth/google/callback"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    data_dir: Path = Path("./data")
    max_upload_mb: int = 50
    max_archive_unpacked_mb: int = 500
    url_model_path: Path = Path("./artifacts/url")
    screenshot_model_path: Path = Path("./artifacts/screenshot")
    hybrid_url_weight: float = 0.45
    hybrid_screenshot_weight: float = 0.55
    phishing_threshold: float = 0.70
    suspicious_threshold: float = 0.40

    @field_validator("data_dir", "url_model_path", "screenshot_model_path")
    @classmethod
    def resolve_local_paths(cls, value: Path) -> Path:
        return value if value.is_absolute() else (PROJECT_ROOT / value).resolve()

    @model_validator(mode="after")
    def validate_runtime(self):
        if self.app_env == "production" and self.dev_auth_enabled:
            raise ValueError("Development mock authentication cannot run in production")
        if not 0 <= self.hybrid_url_weight <= 1 or not 0 <= self.hybrid_screenshot_weight <= 1:
            raise ValueError("Hybrid weights must be between zero and one")
        if abs(self.hybrid_url_weight + self.hybrid_screenshot_weight - 1) > 1e-6:
            raise ValueError("Hybrid weights must sum to one")
        if not 0 <= self.suspicious_threshold < self.phishing_threshold <= 1:
            raise ValueError("Invalid risk thresholds")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
