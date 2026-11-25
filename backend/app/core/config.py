from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_SECRET = "change-me-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "CreatorPulse"
    environment: Literal["development", "test", "staging", "production"] = "development"
    log_level: str = "INFO"
    log_json: bool = True
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000"
    # Public base URL that reaches the API (used to build OAuth redirect URIs).
    public_api_url: str = "http://localhost:3000"
    frontend_url: str = "http://localhost:3000"

    database_url: str = "postgresql+psycopg://creatorpulse:creatorpulse@localhost:5432/creatorpulse"
    db_pool_size: int = 10
    db_max_overflow: int = 20

    jwt_secret_key: str = _INSECURE_SECRET
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    refresh_cookie_name: str = "cp_refresh"
    refresh_cookie_secure: bool = False

    # Comma-separated Fernet keys. The first key encrypts; all keys can decrypt (key rotation).
    token_encryption_keys: str = ""

    google_client_id: str = ""
    google_client_secret: str = ""
    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_graph_version: str = "v21.0"
    http_timeout_seconds: float = 20.0
    http_max_retries: int = 3

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    scheduler_enabled: bool = False
    sync_interval_minutes: int = 30

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    alert_from_email: str = "alerts@creatorpulse.local"
    default_views_alert_threshold: int = 100_000
    viral_velocity_multiplier: float = 3.0
    viral_min_views: int = 1_000
    engagement_drop_ratio: float = 0.4
    engagement_min_views: int = 500

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def encryption_key_list(self) -> list[str]:
        return [k.strip() for k in self.token_encryption_keys.split(",") if k.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment in ("staging", "production")

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> "Settings":
        if self.is_production:
            if self.jwt_secret_key == _INSECURE_SECRET or len(self.jwt_secret_key) < 32:
                raise ValueError("JWT_SECRET_KEY must be set to a strong value (>=32 chars) in production")
            if not self.encryption_key_list:
                raise ValueError("TOKEN_ENCRYPTION_KEYS must be set in production")
            if not self.refresh_cookie_secure:
                raise ValueError("REFRESH_COOKIE_SECURE must be true in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
