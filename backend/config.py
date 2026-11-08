from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = f"sqlite:///{(ROOT / 'data' / 'choridngo.db').as_posix()}"
    storage_dir: Path = ROOT / "data" / "uploads"
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    cookie_secure: bool = False
    cookie_name: str = Field(default="choridngo_session", pattern=r"^[A-Za-z0-9_-]{1,80}$")
    session_days: int = Field(default=30, ge=1, le=365)
    retention_days: int = Field(default=30, ge=1, le=365)
    max_upload_mb: int = Field(default=100, ge=1, le=1000)
    max_duration_seconds: int = Field(default=1200, ge=1, le=7200)
    job_mode: Literal["local", "rq"] = "local"
    redis_url: str = "redis://localhost:6379/0"
    youtube_api_key: str = ""
    whisper_model: str = ""
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_cpu_threads: int = Field(default=4, ge=1, le=128)
    whisper_local_files_only: bool = False
    model_cache_dir: str = ""
    audio_classifier_model: str = ""
    audio_classifier_device: str = "cpu"
    audio_classifier_local_files_only: bool = False
    s3_bucket: str = ""
    s3_endpoint_url: str = ""
    s3_region: str = "us-east-1"
    rate_limit_per_minute: int = Field(default=90, ge=1, le=100000)
    upload_limit_per_hour: int = Field(default=12, ge=1, le=10000)
    sample_dir: Path = ROOT / "sample-data"
    public_api_url: str = ""
    upload_ticket_seconds: int = Field(default=600, ge=60, le=1800)
    playback_ticket_seconds: int = Field(default=3600, ge=300, le=7200)
    max_active_jobs_per_owner: int = Field(default=2, ge=1, le=20)
    max_queued_jobs: int = Field(default=50, ge=1, le=10000)
    owner_storage_mb: int = Field(default=1024, ge=100, le=100000)
    min_storage_free_mb: int = Field(default=512, ge=0, le=100000)

    @field_validator("database_url", mode="before")
    @classmethod
    def postgres_driver(cls, value):
        if str(value).startswith(("postgres://", "postgresql://")):
            return "postgresql+psycopg://" + str(value).split("://", 1)[1]
        return value

    @field_validator("public_api_url")
    @classmethod
    def api_origin(cls, value):
        value=value.rstrip("/")
        if value:
            parsed=urlparse(value)
            if parsed.scheme not in {"http","https"} or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
                raise ValueError("PUBLIC_API_URL must be an exact HTTP(S) origin.")
        return value

    @model_validator(mode="after")
    def host_only_cookie(self):
        # Host-prefix cookies cannot be planted by a sibling subdomain.
        if self.cookie_secure and not self.cookie_name.startswith("__Host-"):
            self.cookie_name = "__Host-" + self.cookie_name
        if len(self.cookie_name) > 80:
            raise ValueError("Session cookie names must be at most 80 characters including the host prefix.")
        if self.cookie_name.startswith("__Host-") and not self.cookie_secure:
            raise ValueError("Host-prefix session cookies require COOKIE_SECURE=true.")
        return self

    @field_validator("storage_dir", "sample_dir", mode="after")
    @classmethod
    def absolute_path(cls, value: Path) -> Path:
        return value.resolve()

    @field_validator("allowed_origins")
    @classmethod
    def exact_origins(cls, value: str) -> str:
        origins = [part.strip().rstrip("/") for part in value.split(",") if part.strip()]
        if not origins:
            raise ValueError("At least one exact frontend origin is required.")
        for origin in origins:
            parsed = urlparse(origin)
            if "*" in origin or any(ord(character) < 33 or ord(character) == 127 for character in origin) or parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
                raise ValueError("ALLOWED_ORIGINS must contain exact HTTP(S) origins without paths or wildcards.")
            try:
                parsed.port
            except ValueError:
                raise ValueError("Invalid port in ALLOWED_ORIGINS.") from None
        return ",".join(origins)

    @property
    def origins(self) -> list[str]:
        return [value.strip().rstrip("/") for value in self.allowed_origins.split(",") if value.strip()]

    def ensure_directories(self) -> None:
        if self.app_env == "production" and (not self.cookie_secure or self.job_mode != "rq"):
            raise RuntimeError("Production requires COOKIE_SECURE=true and JOB_MODE=rq.")
        if self.app_env == "production" and any(not origin.startswith("https://") for origin in self.origins):
            raise RuntimeError("Production ALLOWED_ORIGINS must use HTTPS.")
        if self.app_env == "production" and not self.database_url.startswith("postgresql+psycopg://"):
            raise RuntimeError("Production requires PostgreSQL.")
        if self.app_env == "production" and self.public_api_url and not self.public_api_url.startswith("https://"):
            raise RuntimeError("Production PUBLIC_API_URL must use HTTPS.")
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        if self.database_url.startswith("sqlite:///"):
            Path(self.database_url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
