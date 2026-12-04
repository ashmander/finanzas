"""Settings loaded from environment variables (prefix FINANZAS_) or backend/.env."""

from datetime import timedelta
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FINANZAS_", env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./finanzas.db"
    cors_origins: list[str] = ["http://localhost:5173"]
    session_ttl_days: int = 14
    cookie_secure: bool = False
    login_max_attempts: int = 5
    login_window_seconds: int = 60
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @property
    def session_ttl(self) -> timedelta:
        return timedelta(days=self.session_ttl_days)


@lru_cache
def get_settings() -> Settings:
    return Settings()
