"""Settings defaults and parsing (spec 004 data-model.md › Settings, › Invitación)."""

from __future__ import annotations

import pytest

from finanzas.config import Settings


def test_new_settings_defaults() -> None:
    settings = Settings()

    assert settings.invited_emails == frozenset()
    assert settings.trusted_proxy_hops == 0
    assert settings.static_dir is None
    assert settings.data_controller_name
    assert settings.data_controller_contact
    assert settings.otel_headers is None


def test_invited_emails_are_normalized_and_deduplicated() -> None:
    settings = Settings(invited_emails=[" Ana@Example.com", "ana@example.com ", "BEA@example.com"])

    assert settings.invited_emails == frozenset({"ana@example.com", "bea@example.com"})


def test_invited_emails_from_environment_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINANZAS_INVITED_EMAILS", '["Ana@Example.com", "bea@example.com"]')

    assert Settings().invited_emails == frozenset({"ana@example.com", "bea@example.com"})


def test_blank_invited_emails_are_ignored() -> None:
    assert Settings(invited_emails=["", "  "]).invited_emails == frozenset()


def test_otel_headers_are_secret() -> None:
    settings = Settings(otel_headers="api_key=abc123")

    assert settings.otel_headers is not None
    assert "abc123" not in repr(settings)
    assert settings.otel_headers.get_secret_value() == "api_key=abc123"
