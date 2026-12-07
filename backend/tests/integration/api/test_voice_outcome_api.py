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

from tests.fakes import FakeEntryInterpreter, FakeSpeechToText, interpretation
from tests.helpers import API, register_and_login

NOTE_ID = re.compile(r"^[0-9a-f]{32}-[0-9a-f]{16}$")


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
    assert attrs["voice.note_id"] == note["note_id"]
    assert attrs["voice.decision"] == "confirmed"
    assert attrs["corrected.count"] == 2
    assert attrs["corrected.category"] is True
    assert attrs["corrected.amount"] is True
    assert attrs["corrected.account"] is False
    assert attrs["user.id"]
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
    note_id = "a" * 32 + "-" + "b" * 16
    response = client.post(f"{API}/voice-drafts/{note_id}/outcome", json=body)
    assert response.status_code == 422


@pytest.mark.parametrize("note_id", ["xyz", "A" * 32 + "-" + "b" * 16, "0" * 32 + "-" + "0" * 16])
def test_malformed_note_id_is_rejected(client: TestClient, note_id: str) -> None:
    register_and_login(client)
    response = client.post(
        f"{API}/voice-drafts/{note_id}/outcome",
        json={"outcome": "confirmed", "corrected_fields": []},
    )
    assert response.status_code == 422


def test_requires_session_and_csrf(client: TestClient) -> None:
    note_id = "a" * 32 + "-" + "b" * 16
    body = {"outcome": "confirmed", "corrected_fields": []}
    assert client.post(f"{API}/voice-drafts/{note_id}/outcome", json=body).status_code == 401
    register_and_login(client)
    del client.headers["X-CSRF-Token"]
    assert client.post(f"{API}/voice-drafts/{note_id}/outcome", json=body).status_code == 403
