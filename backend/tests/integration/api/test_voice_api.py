"""POST /voice-drafts and GET /voice-drafts/quota with fake providers (contracts/openapi.yaml)."""

from __future__ import annotations

import tempfile
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from finanzas.config import Settings
from finanzas.domain.errors import VoiceProviderError
from finanzas.domain.voice import InterpretedKind
from finanzas.infrastructure.ai.factory import DisabledVoice
from finanzas.infrastructure.models import Base, TransactionModel, TransferModel
from tests.fakes import FakeClock, FakeEntryInterpreter, FakeSpeechToText, interpretation
from tests.helpers import API, assert_problem, register_and_login

AUDIO = b"\x1aE\xdf\xa3fake-audio"


@pytest.fixture
def fakes(app: FastAPI) -> tuple[FakeSpeechToText, FakeEntryInterpreter]:
    stt = FakeSpeechToText("ayer pagué 50 mil en Rappi con la Nu")
    interpreter = FakeEntryInterpreter(
        interpretation(account_ref="a1", amount="50000", date="2026-12-01", description="Rappi")
    )
    app.state.speech_to_text = stt
    app.state.entry_interpreter = interpreter
    return stt, interpreter


@pytest.fixture
def ana(client: TestClient) -> TestClient:
    register_and_login(client)
    response = client.post(
        f"{API}/accounts", json={"name": "Nu", "type": "savings", "currency": "COP"}
    )
    assert response.status_code == 201
    return client


def post_note(
    client: TestClient,
    audio: bytes = AUDIO,
    mime: str = "audio/webm",
    duration_ms: str = "4000",
) -> Any:
    return client.post(
        f"{API}/voice-drafts",
        files={"audio": ("note.webm", audio, mime)},
        data={"duration_ms": duration_ms},
    )


def _count(app: FastAPI, model: type) -> int:
    with app.state.engine.connect() as conn:
        return int(conn.scalar(select(func.count()).select_from(model)) or 0)


def test_note_returns_transcript_draft_and_quota(
    app: FastAPI, ana: TestClient, fakes: tuple[FakeSpeechToText, FakeEntryInterpreter]
) -> None:
    accounts = ana.get(f"{API}/accounts").json()
    response = post_note(ana)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["transcript"] == "ayer pagué 50 mil en Rappi con la Nu"
    draft = body["draft"]
    assert draft["kind"] == "expense"
    assert draft["account_id"] == accounts[0]["id"]
    assert draft["amount"] == "50000.00"
    assert draft["currency"] == "COP"
    assert draft["transaction_date"] == "2026-12-01"
    assert draft["description"] == "Rappi"
    assert draft["missing_fields"] == []
    assert draft["notices"] == []
    assert draft["confirmable"] is True
    assert body["quota"]["used"] == 1
    assert body["quota"]["remaining"] == 19
    assert body["quota"]["limit"] == 20
    # A draft is never registered (FR-006, SC-004).
    assert _count(app, TransactionModel) == 0
    assert _count(app, TransferModel) == 0
    assert fakes[0].calls[0][0] == AUDIO


def test_transfer_note_drafts_and_confirms_through_the_transfer_endpoint(
    app: FastAPI, ana: TestClient, fakes: tuple[FakeSpeechToText, FakeEntryInterpreter]
) -> None:  # spec US2
    bancolombia = ana.post(
        f"{API}/accounts",
        json={
            "name": "Bancolombia",
            "type": "savings",
            "currency": "COP",
            "initial_balance": "500000",
        },
    ).json()
    nu = ana.get(f"{API}/accounts").json()[0]
    fakes[1].result = interpretation(
        InterpretedKind.TRANSFER, from_account_ref="a2", to_account_ref="a1", amount="200000"
    )

    draft = post_note(ana).json()["draft"]

    assert draft["kind"] == "transfer"
    assert draft["from_account_id"] == bancolombia["id"]
    assert draft["to_account_id"] == nu["id"]
    assert draft["account_id"] is None
    assert draft["amount"] == "200000.00"
    assert draft["currency"] == "COP"
    assert draft["confirmable"] is True
    assert _count(app, TransferModel) == 0

    confirmed = ana.post(
        f"{API}/transfers",
        json={
            "from_account_id": draft["from_account_id"],
            "to_account_id": draft["to_account_id"],
            "amount": draft["amount"],
            "transaction_date": draft["transaction_date"],
        },
    )
    assert confirmed.status_code == 201, confirmed.text
    balances = {a["id"]: a["balance"] for a in ana.get(f"{API}/accounts").json()}
    assert balances == {bancolombia["id"]: "300000.00", nu["id"]: "200000.00"}


def test_audio_is_never_stored(
    app: FastAPI,
    ana: TestClient,
    fakes: tuple[FakeSpeechToText, FakeEntryInterpreter],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # FR-010 (analyze E5): not in the database nor spilled to disk, success or error
    marker = b"AUDIO-MARKER-7f3a"
    audio = b"\x1aE\xdf\xa3" + marker * 1000  # ~17 KB, far below the 512 KB limit
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    assert post_note(ana, audio=audio).status_code == 200
    fakes[0].error = VoiceProviderError()
    assert post_note(ana, audio=audio).status_code == 502

    assert fakes[0].calls[0][0] == audio  # the provider got it...
    with app.state.engine.connect() as conn:  # ...but no table kept it
        for table in Base.metadata.sorted_tables:
            for row in conn.execute(select(table)):
                assert all(
                    marker not in (v if isinstance(v, bytes) else str(v).encode()) for v in row
                ), table.name
    assert list(tmp_path.iterdir()) == []


def test_quota_endpoint(ana: TestClient, fakes: object) -> None:
    assert ana.get(f"{API}/voice-drafts/quota").json()["used"] == 0
    post_note(ana)
    quota = ana.get(f"{API}/voice-drafts/quota").json()
    assert (quota["used"], quota["remaining"]) == (1, 19)
    assert quota["resets_at"].startswith("2026-12-03T05:00:00")


def test_requires_session_and_csrf(client: TestClient, fakes: object) -> None:
    assert post_note(client).status_code == 401
    assert client.get(f"{API}/voice-drafts/quota").status_code == 401

    register_and_login(client)
    client.headers.pop("X-CSRF-Token")
    response = post_note(client)
    assert response.status_code == 403


def test_too_large_audio_is_413(ana: TestClient, fakes: tuple[FakeSpeechToText, Any]) -> None:
    response = post_note(ana, audio=b"x" * (524_288 + 1))

    assert response.status_code == 413
    assert_problem(response.json(), 413)
    assert response.json()["type"] == "/problems/audio_too_large"
    assert fakes[0].calls == []


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"duration_ms": "15501"}, "audio_too_long"),
        ({"audio": b""}, "audio_empty"),
        ({"mime": "text/plain"}, "audio_unsupported"),
    ],
)
def test_invalid_audio_is_422(
    ana: TestClient, fakes: tuple[FakeSpeechToText, Any], kwargs: dict[str, Any], code: str
) -> None:
    response = post_note(ana, **kwargs)

    assert response.status_code == 422, response.text
    assert response.json()["type"] == f"/problems/{code}"
    assert fakes[0].calls == []


def test_missing_duration_is_a_validation_error(ana: TestClient, fakes: object) -> None:
    response = ana.post(f"{API}/voice-drafts", files={"audio": ("n.webm", AUDIO, "audio/webm")})

    assert response.status_code == 422


def test_unintelligible_note_is_422(ana: TestClient, fakes: tuple[FakeSpeechToText, Any]) -> None:
    fakes[0].transcript = ""

    response = post_note(ana)

    assert response.status_code == 422
    assert response.json()["type"] == "/problems/audio_unintelligible"


def test_fourth_note_in_a_minute_is_429(ana: TestClient, clock: FakeClock, fakes: object) -> None:
    for _ in range(3):
        assert post_note(ana).status_code == 200

    response = post_note(ana)
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0

    clock.advance(timedelta(minutes=1))
    assert post_note(ana).status_code == 200


def test_daily_quota_is_429_with_retry_after(
    ana: TestClient, clock: FakeClock, fakes: object
) -> None:
    for i in range(20):
        assert post_note(ana).status_code == 200, i
        clock.advance(timedelta(seconds=21))  # stay under 3 per minute

    response = post_note(ana)

    assert response.status_code == 429
    assert response.json()["type"] == "/problems/daily_quota_exceeded"
    assert int(response.headers["Retry-After"]) > 0


def test_provider_error_is_502_and_does_not_count(
    ana: TestClient, fakes: tuple[Any, FakeEntryInterpreter]
) -> None:
    fakes[1].error = VoiceProviderError()

    response = post_note(ana)

    assert response.status_code == 502
    assert response.json()["type"] == "/problems/voice_provider_error"
    assert ana.get(f"{API}/voice-drafts/quota").json()["used"] == 0


def test_disabled_provider_is_503(app: FastAPI, ana: TestClient) -> None:
    app.state.speech_to_text = DisabledVoice()
    app.state.entry_interpreter = DisabledVoice()

    response = post_note(ana)

    assert response.status_code == 503
    assert response.json()["type"] == "/problems/voice_disabled"


def test_default_test_settings_disable_voice(settings: Settings) -> None:
    assert settings.stt_provider == "disabled"
    assert settings.llm_provider == "disabled"


def test_without_accounts_is_409(client: TestClient, fakes: tuple[FakeSpeechToText, Any]) -> None:
    register_and_login(client)

    response = post_note(client)

    assert response.status_code == 409
    assert response.json()["type"] == "/problems/no_active_accounts"
    assert fakes[0].calls == []


def test_oversized_upload_is_rejected_before_parsing(
    ana: TestClient, fakes: tuple[FakeSpeechToText, Any]
) -> None:
    response = post_note(ana, audio=b"x" * (2 * 1024 * 1024))

    assert response.status_code == 413
    assert response.json()["type"] == "/problems/audio_too_large"
    assert fakes[0].calls == []


def test_with_the_provider_down_the_rest_of_the_app_keeps_working(
    ana: TestClient, fakes: tuple[Any, FakeEntryInterpreter]
) -> None:
    """spec 004 edge case: the provider's spending cap only affects voice notes."""
    fakes[1].error = VoiceProviderError()
    assert post_note(ana).status_code == 502

    account_id = ana.get(f"{API}/accounts").json()[0]["id"]
    created = ana.post(
        f"{API}/transactions",
        json={"account_id": account_id, "kind": "expense", "amount": "1000", "description": "x"},
    )
    assert created.status_code == 201
    assert ana.get(f"{API}/summary").status_code == 200
