"""Settings loaded from environment variables (prefix FINANZAS_) or backend/.env."""

from collections.abc import Iterable
from datetime import timedelta
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from finanzas.domain.users import normalize_email

AiProvider = Literal["openai", "disabled"]

# Development placeholders; production refuses them (spec 004 FR-017, research R9).
_DEV_CONTROLLER_NAME = "Responsable (desarrollo)"
_DEV_CONTROLLER_CONTACT = "contacto@example.invalid"


class Settings(BaseSettings):
    # hide_input_in_errors: a ValidationError would otherwise print the whole input in plain
    # text (database URL, API keys) into the startup logs (spec 004 research R9).
    model_config = SettingsConfigDict(
        env_prefix="FINANZAS_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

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

    # Production deployment (feature 004, data-model.md › Settings).
    # Emails allowed to register; empty outside production means open registration.
    invited_emails: frozenset[str] = frozenset()
    # How many X-Forwarded-For entries, counted from the right, our own proxies append
    # (0 = use the socket peer; Cloud Run without a load balancer = 1). research.md › R10.
    trusted_proxy_hops: int = 0
    # Compiled SPA served by the API (production image); None = do not serve it.
    static_dir: str | None = None
    # Data controller shown in the data policy (Ley 1581); real values only in production.
    data_controller_name: str = _DEV_CONTROLLER_NAME
    data_controller_contact: str = _DEV_CONTROLLER_CONTACT
    # OTLP exporter headers, e.g. Arize AX ("arize-space-id=...,arize-api-key=...").
    otel_headers: SecretStr | None = None

    @field_validator("invited_emails", mode="before")
    @classmethod
    def _normalize_invited_emails(cls, value: object) -> object:
        """data-model.md › Invitación: normalized like User.email, blanks dropped."""
        if isinstance(value, str) or not isinstance(value, Iterable):
            return value
        return frozenset(normalize_email(str(e)) for e in value if str(e).strip())

    @model_validator(mode="after")
    def _production_must_be_safe(self) -> "Settings":
        """Refuse to start in production with an unsafe configuration (spec 004 FR-011).

        Lists every failing variable by name, never its value (FR-012).
        """
        if self.env != "production":
            return self
        failing = _unsafe_production_settings(self)
        if failing:
            raise ValueError(
                "Unsafe production configuration, check: " + ", ".join(sorted(failing))
            )
        return self

    @property
    def session_ttl(self) -> timedelta:
        return timedelta(days=self.session_ttl_days)

    @property
    def voice_max_duration_ms(self) -> int:
        """Client-declared duration limit, with 0.5 s of slack for recorder timing."""
        return self.voice_max_seconds * 1000 + 500


MIN_SECRET_LENGTH = 32
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0"})  # noqa: S104 - a list, not a bind


def _unsafe_production_settings(settings: Settings) -> set[str]:
    """Names (FINANZAS_*) of the settings that are missing or unsafe in production (R9)."""
    failing: set[str] = set()
    if not settings.cookie_secure:
        failing.add("FINANZAS_COOKIE_SECURE")
    note_secret = (
        settings.voice_note_secret.get_secret_value().strip() if settings.voice_note_secret else ""
    )
    if len(note_secret) < MIN_SECRET_LENGTH:
        failing.add("FINANZAS_VOICE_NOTE_SECRET")
    if not settings.cors_origins or not all(_is_public_https(o) for o in settings.cors_origins):
        failing.add("FINANZAS_CORS_ORIGINS")
    if not settings.invited_emails:
        failing.add("FINANZAS_INVITED_EMAILS")
    if settings.database_url.startswith("sqlite"):
        failing.add("FINANZAS_DATABASE_URL")
    if settings.data_controller_name.strip() in {"", _DEV_CONTROLLER_NAME}:
        failing.add("FINANZAS_DATA_CONTROLLER_NAME")
    if settings.data_controller_contact.strip() in {"", _DEV_CONTROLLER_CONTACT}:
        failing.add("FINANZAS_DATA_CONTROLLER_CONTACT")
    uses_openai = "openai" in {settings.stt_provider, settings.llm_provider}
    if uses_openai and not (
        settings.openai_api_key and settings.openai_api_key.get_secret_value().strip()
    ):
        failing.add("FINANZAS_OPENAI_API_KEY")
    return failing


def _secret_text(secret: SecretStr | None) -> str:
    return secret.get_secret_value().strip() if secret else ""


def _is_public_https(origin: str) -> bool:
    parts = urlsplit(origin)
    return parts.scheme == "https" and (parts.hostname or "") not in _LOCAL_HOSTS | {""}


@lru_cache
def get_settings() -> Settings:
    return Settings()
