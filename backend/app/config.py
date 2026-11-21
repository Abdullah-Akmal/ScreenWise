from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://screenwise:screenwise@localhost:5432/screenwise"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = "dev-only-secret-change-me-in-production-0000"
    jwt_expire_hours: int = 72
    cookie_secure: bool = False

    frontend_url: str = "http://localhost:3000"
    api_url: str = "http://localhost:8000"
    environment: str = "development"
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.1

    # Storage: "s3" (MinIO / R2) or "local" (a folder, used by tests)
    storage_backend: str = "s3"
    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = "screenwise"
    s3_secret_key: str = "screenwise-secret"
    s3_bucket: str = "cvs"
    s3_region: str = "auto"
    local_storage_dir: str = ".storage"

    # AI: "auto" picks gemini when a key is set, else the heuristic fake
    llm_provider: str = "auto"
    gemini_api_key: str = ""
    llm_extract_model: str = "gemini-3.5-flash-lite"
    llm_eval_model: str = "gemini-3.8-flash"
    embed_model: str = "gemini-embedding-001"
    embed_dim: int = 768
    embed_similarity_threshold: float = 0.80

    # Email: "smtp" or "memory" (tests)
    email_backend: str = "smtp"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_tls: bool = False
    email_from: str = "ScreenWise <no-reply@screenwise.local>"

    # Calendar: "auto" picks google when OAuth credentials are set, else fake
    calendar_provider: str = "auto"
    google_client_id: str = ""
    google_client_secret: str = ""

    celery_eager: bool = False
    rate_limit_enabled: bool = True

    max_upload_files: int = 500
    max_file_mb: int = 10
    booking_link_ttl_hours: int = 168
    slot_days_ahead: int = 10
    slot_step_min: int = 30
    slot_min_notice_hours: int = 2

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        if self.environment == "production":
            if len(self.jwt_secret) < 32 or self.jwt_secret.startswith("dev-only"):
                raise ValueError("JWT_SECRET must be a long random value in production")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
            if not self.sentry_dsn:
                raise ValueError("SENTRY_DSN must be configured in production")
        return self

    @property
    def use_gemini(self) -> bool:
        if self.llm_provider == "gemini":
            return True
        return self.llm_provider == "auto" and bool(self.gemini_api_key)

    @property
    def use_google_calendar(self) -> bool:
        if self.calendar_provider == "google":
            return True
        return (
            self.calendar_provider == "auto"
            and bool(self.google_client_id)
            and bool(self.google_client_secret)
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
