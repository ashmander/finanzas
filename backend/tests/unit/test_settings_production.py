"""In production the app refuses to start with an unsafe configuration (spec 004 US3, research R9).

The error names every failing FINANZAS_* variable and never shows a value: it ends up in the
Cloud Run logs.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from finanzas.config import Settings

DB_URL = "postgresql+psycopg://finanzas:db-password-sentinel@ep-x-pooler.neon.tech/finanzas"
OPENAI_KEY = "sk-openai-key-sentinel"
NOTE_SECRET = "note-secret-sentinel-0123456789abcdef"
SENTINELS = (DB_URL, "db-password-sentinel", OPENAI_KEY, NOTE_SECRET, "ana-sentinel@example.com")


def valid_production(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "env": "production",
        "database_url": DB_URL,
        "cookie_secure": True,
        "cors_origins": ["https://finanzas-123.us-east1.run.app"],
        "voice_note_secret": NOTE_SECRET,
        "invited_emails": ["ana-sentinel@example.com"],
        "data_controller_name": "Responsable",
        "data_controller_contact": "privacidad@example.com",
        "stt_provider": "openai",
        "llm_provider": "openai",
        "openai_api_key": OPENAI_KEY,
    }
    return values | overrides


def production_error(**overrides: Any) -> str:
    with pytest.raises(ValidationError) as exc_info:
        Settings(**valid_production(**overrides))
    return str(exc_info.value)


def test_valid_production_configuration_starts() -> None:
    settings = Settings(**valid_production())

    assert settings.env == "production"


@pytest.mark.parametrize(
    ("overrides", "variable"),
    [
        ({"cookie_secure": False}, "FINANZAS_COOKIE_SECURE"),
        ({"voice_note_secret": None}, "FINANZAS_VOICE_NOTE_SECRET"),
        ({"voice_note_secret": "too-short"}, "FINANZAS_VOICE_NOTE_SECRET"),
        ({"voice_note_secret": " " * 40}, "FINANZAS_VOICE_NOTE_SECRET"),
        ({"cors_origins": []}, "FINANZAS_CORS_ORIGINS"),
        ({"cors_origins": ["http://finanzas.example.com"]}, "FINANZAS_CORS_ORIGINS"),
        ({"cors_origins": ["https://localhost:5173"]}, "FINANZAS_CORS_ORIGINS"),
        ({"cors_origins": ["https://127.0.0.1:8000"]}, "FINANZAS_CORS_ORIGINS"),
        ({"cors_origins": ["https://[::1]:8000"]}, "FINANZAS_CORS_ORIGINS"),
        ({"invited_emails": []}, "FINANZAS_INVITED_EMAILS"),
        ({"database_url": "sqlite:///./finanzas.db"}, "FINANZAS_DATABASE_URL"),
        ({"data_controller_name": "  "}, "FINANZAS_DATA_CONTROLLER_NAME"),
        ({"data_controller_contact": ""}, "FINANZAS_DATA_CONTROLLER_CONTACT"),
        ({"openai_api_key": None}, "FINANZAS_OPENAI_API_KEY"),
    ],
)
def test_each_unsafe_setting_is_named(overrides: dict[str, Any], variable: str) -> None:
    message = production_error(**overrides)

    assert variable in message


def test_development_placeholders_of_the_data_controller_are_rejected() -> None:
    values = valid_production()
    del values["data_controller_name"], values["data_controller_contact"]

    with pytest.raises(ValidationError) as exc_info:
        Settings(**values)

    message = str(exc_info.value)
    assert "FINANZAS_DATA_CONTROLLER_NAME" in message
    assert "FINANZAS_DATA_CONTROLLER_CONTACT" in message


def test_openai_key_is_not_required_when_voice_is_disabled() -> None:
    settings = Settings(
        **valid_production(stt_provider="disabled", llm_provider="disabled", openai_api_key=None)
    )

    assert settings.openai_api_key is None


def test_all_failures_are_listed_at_once() -> None:
    message = production_error(cookie_secure=False, invited_emails=[], cors_origins=[])

    for variable in ("FINANZAS_COOKIE_SECURE", "FINANZAS_INVITED_EMAILS", "FINANZAS_CORS_ORIGINS"):
        assert variable in message


@pytest.mark.parametrize(
    "overrides",
    [{"cookie_secure": False}, {"database_url": "sqlite:///./x.db"}, {"invited_emails": []}],
)
def test_no_value_leaks_into_the_error(overrides: dict[str, Any]) -> None:
    message = production_error(**overrides)

    for sentinel in SENTINELS:
        assert sentinel not in message


@pytest.mark.parametrize("env", ["development", "test"])
def test_outside_production_nothing_is_required(env: str) -> None:
    settings = Settings(
        env=env,
        database_url="sqlite://",
        cookie_secure=False,
        cors_origins=["http://localhost:5173"],
        voice_note_secret=None,
        invited_emails=[],
        stt_provider="openai",
        openai_api_key=None,
    )

    assert settings.env == env
