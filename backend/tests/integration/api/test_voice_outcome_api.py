"""Spec 003 US2 FR-012 (research.md R7, data-model.md › voice.outcome, VoiceDraftOutcome):
the client reports whether a voice draft was confirmed or discarded and which fields it
corrected. Telemetry only: nothing is persisted and the quota does not change."""

from __future__ import annotations

import re
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import SecretStr, ValidationError

from finanzas.config import Settings
from finanzas.main import create_app
from tests.fakes import FakeEntryInterpreter, FakeSpeechToText, interpretation
from tests.helpers import API, register_and_login

NOTE_ID = re.compile(r"^[0-9a-f]{32}-[0-9a-f]{16}\.[0-9a-f]{32}$")
UNSIGNED = "a" * 32 + "-" + "b" * 16 + "." + "c" * 32


def _note(app: FastAPI, client: TestClient) -> dict[str, Any]:
    client.post(f"{API}/accounts", json={"name": "Nu", "type": "savings", "currency": "COP"})
    app.state.speech_to_text = FakeSpeechToText("pagué 50 mil con la Nu")
    app.state.entry_interpreter = FakeEntryInterpreter(
        interpretation(account_ref="a1", amount="50000")
    )
    response = client.post(
        f"{API}/voice-drafts",
        files={"audio": ("note.webm", b"\x1aE\xdf\xa3fake-audio", "audio/webm")},
        data={"duration_ms": "4000"},
    )
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def test_note_id_is_returned_even_without_tracing(app: FastAPI, client: TestClient) -> None:
    register_and_login(client)
    assert NOTE_ID.fullmatch(_note(app, client)["note_id"])


def test_confirmed_outcome_emits_a_linked_span_and_keeps_the_quota(
    app: FastAPI, client: TestClient, span_exporter: InMemorySpanExporter
) -> None:
    register_and_login(client)
    note = _note(app, client)
    used = client.get(f"{API}/voice-drafts/quota").json()["used"]

    response = client.post(
        f"{API}/voice-drafts/{note['note_id']}/outcome",
        json={"outcome": "confirmed", "corrected_fields": ["category", "amount"]},
    )
    assert response.status_code == 204
    assert client.get(f"{API}/voice-drafts/quota").json()["used"] == used

    (draft,) = [s for s in span_exporter.get_finished_spans() if s.name == "voice.draft"]
    (outcome,) = [s for s in span_exporter.get_finished_spans() if s.name == "voice.outcome"]
    attrs = dict(outcome.attributes or {})
    assert attrs["voice.note_id"] == note["note_id"].split(".")[0]  # spans: without the MAC
    assert attrs["voice.decision"] == "confirmed"
    assert attrs["corrected.count"] == 2
    assert attrs["corrected.category"] is True
    assert attrs["corrected.amount"] is True
    assert attrs["corrected.account"] is False
    assert "user.id" not in attrs  # spec 004 T074
    (link,) = outcome.links
    assert (link.context.trace_id, link.context.span_id) == (
        draft.context.trace_id,
        draft.context.span_id,
    )


def test_discarded_outcome(
    app: FastAPI, client: TestClient, span_exporter: InMemorySpanExporter
) -> None:
    register_and_login(client)
    note = _note(app, client)
    response = client.post(
        f"{API}/voice-drafts/{note['note_id']}/outcome",
        json={"outcome": "discarded", "corrected_fields": []},
    )
    assert response.status_code == 204
    (outcome,) = [s for s in span_exporter.get_finished_spans() if s.name == "voice.outcome"]
    attrs = dict(outcome.attributes or {})
    assert attrs["voice.decision"] == "discarded"
    assert attrs["corrected.count"] == 0


@pytest.mark.parametrize(
    "body",
    [
        {"outcome": "confirmed", "corrected_fields": ["balance"]},
        {"outcome": "confirmed", "corrected_fields": ["amount", "amount"]},
        {"outcome": "discarded", "corrected_fields": ["amount"]},
        {"outcome": "maybe", "corrected_fields": []},
        {"outcome": "confirmed"},
        {"outcome": "confirmed", "corrected_fields": [], "amount": "50000"},
    ],
)
def test_invalid_bodies_are_rejected(client: TestClient, body: dict[str, object]) -> None:
    register_and_login(client)
    response = client.post(f"{API}/voice-drafts/{UNSIGNED}/outcome", json=body)
    assert response.status_code == 422


@pytest.mark.parametrize(
    "note_id",
    ["xyz", "a" * 32 + "-" + "b" * 16, "A" * 32 + "-" + "b" * 16 + "." + "c" * 32],
)
def test_malformed_note_id_is_rejected(client: TestClient, note_id: str) -> None:
    register_and_login(client)
    response = client.post(
        f"{API}/voice-drafts/{note_id}/outcome",
        json={"outcome": "confirmed", "corrected_fields": []},
    )
    assert response.status_code == 422


def test_requires_session_and_csrf(client: TestClient) -> None:
    note_id = UNSIGNED
    body = {"outcome": "confirmed", "corrected_fields": []}
    assert client.post(f"{API}/voice-drafts/{note_id}/outcome", json=body).status_code == 401
    register_and_login(client)
    del client.headers["X-CSRF-Token"]
    assert client.post(f"{API}/voice-drafts/{note_id}/outcome", json=body).status_code == 403


# --- only the note's own user may report it (signed note id) ---------------------------------


def test_another_users_note_is_not_found(
    app: FastAPI, client: TestClient, span_exporter: InMemorySpanExporter
) -> None:
    register_and_login(client, email="ana@example.com")
    note = _note(app, client)
    client.cookies.clear()
    register_and_login(client, email="beto@example.com")

    response = client.post(
        f"{API}/voice-drafts/{note['note_id']}/outcome",
        json={"outcome": "discarded", "corrected_fields": []},
    )

    assert response.status_code == 404
    assert not [s for s in span_exporter.get_finished_spans() if s.name == "voice.outcome"]


def test_a_tampered_note_id_is_not_found(app: FastAPI, client: TestClient) -> None:
    register_and_login(client)
    note_id = _note(app, client)["note_id"]
    tampered = note_id[:-1] + ("0" if note_id[-1] != "0" else "1")

    response = client.post(
        f"{API}/voice-drafts/{tampered}/outcome",
        json={"outcome": "confirmed", "corrected_fields": []},
    )

    assert response.status_code == 404


@pytest.mark.parametrize("secret", [None, "", "   ", "too-short"])
def test_production_requires_a_real_note_secret(secret: str | None) -> None:
    # Since spec 004 the check lives in Settings (tests/unit/test_settings_production.py);
    # this keeps the regression of 9e21960 next to the feature it protects.
    with pytest.raises(ValidationError, match="FINANZAS_VOICE_NOTE_SECRET"):
        Settings(
            env="production",
            database_url="sqlite://",
            cookie_secure=True,
            voice_note_secret=None if secret is None else SecretStr(secret),
        )


def test_without_a_secret_development_keeps_one_key_across_restarts() -> None:
    """A reload must not invalidate the note ids of drafts still open in the browser."""
    keys = []
    for _ in range(2):
        application = create_app(Settings(env="development", database_url="sqlite://"))
        keys.append(application.state.note_id_key)
        application.state.engine.dispose()
    assert keys[0] == keys[1]


def test_forged_note_ids_count_against_the_rate_limit(client: TestClient) -> None:
    register_and_login(client)
    body = {"outcome": "confirmed", "corrected_fields": []}
    statuses = [
        client.post(f"{API}/voice-drafts/{UNSIGNED}/outcome", json=body).status_code
        for _ in range(31)
    ]
    assert statuses[:30] == [404] * 30
    assert statuses[30] == 429


def test_the_configured_secret_signs_note_ids() -> None:
    settings = Settings(env="test", database_url="sqlite://", voice_note_secret=SecretStr("s3cret"))
    application = create_app(settings)
    try:
        assert application.state.note_id_key == b"s3cret"
    finally:
        application.state.engine.dispose()
