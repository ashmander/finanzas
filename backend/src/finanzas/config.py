"""Settings loaded from environment variables (prefix FINANZAS_) or backend/.env."""

from datetime import timedelta
from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

AiProvider = Literal["openai", "disabled"]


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

    # Registro por voz (feature 002, research.md R2–R8)
    stt_provider: AiProvider = "disabled"
    llm_provider: AiProvider = "disabled"
    openai_api_key: SecretStr | None = None
    stt_model: str = "gpt-transcribe"
    llm_model: str = "gpt-5.4-mini"
    llm_base_url: str | None = None
    voice_max_seconds: int = 15
    voice_max_bytes: int = 524_288
    voice_per_minute: int = 3
    voice_per_day: int = 20
    ai_timeout_seconds: float = 10.0
    otel_endpoint: str | None = None
    # Signs the note id the browser gets (only its user may report its outcome). Required in
    # production (>= 32 characters); elsewhere a fixed development key is used if missing.
    voice_note_secret: SecretStr | None = None

    @property
    def session_ttl(self) -> timedelta:
        return timedelta(days=self.session_ttl_days)

    @property
    def voice_max_duration_ms(self) -> int:
        """Client-declared duration limit, with 0.5 s of slack for recorder timing."""
        return self.voice_max_seconds * 1000 + 500


@lru_cache
def get_settings() -> Settings:
    return Settings()
