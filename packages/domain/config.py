from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "Stocky"
    log_level: str = "INFO"

    database_url: str = "sqlite:///./stocky_dev.db"
    redis_url: str = "redis://localhost:6379/0"
    job_backend: Literal["local", "celery"] = "local"

    jwt_secret: str = "dev-only-insecure-secret-change-in-production-32chars"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 720
    refresh_token_expire_days: int = 14
    refresh_cookie_name: str = "stocky_refresh_token"
    enable_demo_auth: bool = True
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3010,http://127.0.0.1:3010"

    artifact_dir: str = "./artifacts"
    mlflow_tracking_uri: str = "./mlruns"

    llm_provider: Literal["none", "ollama", "openai"] = "none"
    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = ""
    llm_model: str = "qwen2.5:7b-instruct"

    odoo_url: str = ""
    odoo_db: str = ""
    odoo_username: str = ""
    odoo_api_key: str = ""

    @model_validator(mode="after")
    def require_production_secret(self) -> "Settings":
        if self.app_env == "production" and (
            len(self.jwt_secret) < 32
            or self.jwt_secret == "dev-only-insecure-secret-change-in-production-32chars"
        ):
            raise ValueError("Production JWT secret must be explicitly set to at least 32 characters.")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_demo_auth_allowed(self) -> bool:
        return self.app_env != "production" and self.enable_demo_auth

    @property
    def artifact_path(self) -> Path:
        p = Path(self.artifact_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
