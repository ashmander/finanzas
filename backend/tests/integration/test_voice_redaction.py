"""FR-011 / FR-013 / SC-005: a voice note leaves no transcript, amount, description or account
name in logs or trace spans; spans only carry whitelisted attributes (research.md R8)."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from finanzas.config import Settings
from finanzas.domain.errors import VoiceProviderError
from finanzas.domain.voice import Interpretation, InterpretedKind
from finanzas.infrastructure import tracing
from tests.fakes import FakeEntryInterpreter, FakeSpeechToText
from tests.helpers import API, register_and_login

ACCOUNT_NAME = "CuentaSecretaZeta"
TRANSCRIPT = "TranscripcionSecreta pagué 7777777 en DescripcionSecreta"
AMOUNT = "7777777"
DESCRIPTION = "DescripcionSecreta"
SECRETS = [ACCOUNT_NAME, "TranscripcionSecreta", AMOUNT, DESCRIPTION]


@pytest.fixture
def settings() -> Settings:
    return Settings(
        env="test",
        database_url="sqlite://",
        cors_origins=["http://localhost:5173"],
        cookie_secure=False,
        log_level="DEBUG",
    )


@pytest.fixture
def spans() -> Iterator[InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracing.use_provider(provider)
    yield exporter
    tracing.use_provider(None)


def _post_note(client: TestClient) -> int:
    response = client.post(
        f"{API}/voice-drafts",
        files={"audio": ("note.webm", b"\x1aE\xdf\xa3fake-audio", "audio/webm")},
        data={"duration_ms": "4000"},
    )
    return response.status_code


def test_voice_note_leaks_nothing_to_logs_or_spans(
    app: FastAPI,
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
    spans: InMemorySpanExporter,
) -> None:
    caplog.set_level(logging.DEBUG)
    register_and_login(client)
    created = client.post(
        f"{API}/accounts", json={"name": ACCOUNT_NAME, "type": "savings", "currency": "COP"}
    )
    assert created.status_code == 201

    app.state.speech_to_text = FakeSpeechToText(TRANSCRIPT)
    app.state.entry_interpreter = FakeEntryInterpreter(
        Interpretation(
            kind=InterpretedKind.EXPENSE,
            account_ref="a1",
            from_account_ref=None,
            to_account_ref=None,
            category_ref=None,
            amount=AMOUNT,
            date=None,
            description=DESCRIPTION,
        )
    )
    assert _post_note(client) == 200

    # Failure path: the provider error must not leak either.
    app.state.entry_interpreter = FakeEntryInterpreter(error=VoiceProviderError())
    assert _post_note(client) == 502

    logged = "\n".join(r.getMessage() for r in caplog.records)
    for secret in SECRETS:
        assert secret not in logged, secret

    finished = spans.get_finished_spans()
    assert {s.name for s in finished} >= {"voice.draft"}
    for span in finished:
        attrs = dict(span.attributes or {})
        assert set(attrs) <= tracing.ALLOWED_ATTRIBUTES, (span.name, attrs)
        rendered = repr(attrs) + span.name
        for secret in SECRETS:
            assert secret not in rendered, (span.name, secret)
    outcomes = {dict(s.attributes or {}).get("voice.result") for s in finished}
    assert {"draft", "error"} <= outcomes


CHROME_UA = (
    "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Mobile Safari/537.36"
)


def test_voice_draft_span_describes_detection_and_interpretation_without_content(
    app: FastAPI, client: TestClient, spans: InMemorySpanExporter
) -> None:  # spec 003 US2, data-model.md › voice.draft
    register_and_login(client)
    for name in (ACCOUNT_NAME, "Otra"):
        response = client.post(
            f"{API}/accounts", json={"name": name, "type": "savings", "currency": "COP"}
        )
        assert response.status_code == 201
    app.state.speech_to_text = FakeSpeechToText(TRANSCRIPT)
    app.state.entry_interpreter = FakeEntryInterpreter(
        Interpretation(
            kind=InterpretedKind.EXPENSE,
            account_ref="a1",
            from_account_ref=None,
            to_account_ref=None,
            category_ref=None,
            amount=AMOUNT,
            date=None,
            description=None,
        )
    )
    response = client.post(
        f"{API}/voice-drafts",
        files={"audio": ("note.webm", b"\x1aE\xdf\xa3fake-audio", "audio/webm;codecs=opus")},
        data={"duration_ms": "4000"},
        headers={"User-Agent": CHROME_UA},
    )
    assert response.status_code == 200
    note_id = response.json()["note_id"].split(".")[0]  # the browser also gets a MAC

    (draft,) = [s for s in spans.get_finished_spans() if s.name == "voice.draft"]
    attrs = dict(draft.attributes or {})
    assert note_id == f"{draft.context.trace_id:032x}-{draft.context.span_id:016x}"
    assert attrs["voice.note_id"] == note_id
    assert attrs["client.browser"] == "chrome"
    assert attrs["client.mobile"] is True
    assert attrs["audio.mime"] == "audio/webm"
    assert attrs["audio.duration_bucket"] == "3-6s"
    assert attrs["context.accounts"] == 2
    categories = attrs["context.categories"]
    assert isinstance(categories, int)
    assert categories >= 1
    assert attrs["transcript.words"] == len(TRANSCRIPT.split())
    assert attrs["draft.kind"] == "expense"
    assert set(attrs["draft.null_fields"]) == {"description", "category"}  # type: ignore[arg-type]
    assert attrs["draft.account_resolved"] is True
    assert attrs["draft.category_resolved"] is False
    assert attrs["voice.result"] == "draft"
    assert CHROME_UA not in repr(attrs)


def test_silence_is_reported_as_silence(
    app: FastAPI, client: TestClient, spans: InMemorySpanExporter
) -> None:
    register_and_login(client)
    client.post(f"{API}/accounts", json={"name": "Nu", "type": "savings", "currency": "COP"})
    app.state.speech_to_text = FakeSpeechToText("   ")
    assert _post_note(client) == 422
    (draft,) = [s for s in spans.get_finished_spans() if s.name == "voice.draft"]
    assert dict(draft.attributes or {})["voice.result"] == "silence"
