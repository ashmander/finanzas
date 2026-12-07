"""Spec 003 SC-004 / FR-009: with tracing of every operation, no personal or financial datum
reaches the logs or any span (attribute, name, status or event, SQL statements included).

Every API operation runs with recognisable sentinel values, on success and failure paths.
"""

from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from finanzas.config import Settings
from finanzas.domain.voice import InterpretedKind
from finanzas.infrastructure import tracing
from finanzas.infrastructure.repositories import SqlUserRepository
from tests.fakes import FakeEntryInterpreter, FakeSpeechToText, interpretation
from tests.helpers import API, registration_body

EMAIL = "centinela@example.com"
PASSWORD = "CentinelaPassphrase42"
ACCOUNT = "CENTINELA-CTA"
OTHER_ACCOUNT = "CENTINELA-OTRA"
CATEGORY = "CENTINELA-CAT"
DESCRIPTION = "CENTINELA-DESC"
AMOUNT = "987654.32"
INITIAL = "5550001"
TRANSCRIPT = f"CENTINELA-VOZ pagué {AMOUNT} en {DESCRIPTION} con {ACCOUNT}"
SENTINELS = [
    EMAIL,
    PASSWORD,
    ACCOUNT,
    OTHER_ACCOUNT,
    CATEGORY,
    DESCRIPTION,
    AMOUNT,
    "987654",
    INITIAL,
    "CENTINELA-VOZ",
]


@pytest.fixture
def settings() -> Settings:
    return Settings(
        env="test",
        database_url="sqlite://",
        cors_origins=["http://localhost:5173"],
        cookie_secure=False,
        log_level="DEBUG",
    )


def run_every_operation(app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    client.post(f"{API}/auth/register", json=registration_body(EMAIL, PASSWORD))
    client.post(f"{API}/auth/register", json=registration_body(EMAIL, PASSWORD))  # 409
    # spec 004: outdated policy version (409), public policy, and invitation-only rejection.
    client.post(
        f"{API}/auth/register",
        json=registration_body(EMAIL, PASSWORD) | {"accepted_policy_version": "0-old"},
    )
    client.get(f"{API}/legal/data-policy")
    closed = app.state.settings
    app.state.settings = closed.model_copy(update={"invited_emails": frozenset({"x@example.com"})})
    client.post(f"{API}/auth/register", json=registration_body(EMAIL, PASSWORD))  # 403
    app.state.settings = closed
    client.post(f"{API}/auth/login", json={"email": EMAIL, "password": "wrong-password-1"})
    login = client.post(f"{API}/auth/login", json={"email": EMAIL, "password": PASSWORD})
    client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
    client.get(f"{API}/me")

    def account(name: str, initial: str) -> str:
        response = client.post(
            f"{API}/accounts",
            json={"name": name, "type": "cash", "currency": "COP", "initial_balance": initial},
        )
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    bank = account(ACCOUNT, INITIAL)
    other = account(OTHER_ACCOUNT, "0")
    client.post(f"{API}/accounts", json={"name": ACCOUNT, "type": "cash", "currency": "COP"})
    client.patch(f"{API}/accounts/{other}", json={"name": f"{OTHER_ACCOUNT}-2"})
    client.patch(f"{API}/accounts/{other}", json={"name": OTHER_ACCOUNT})
    client.get(f"{API}/accounts?status=all")
    client.post(f"{API}/categories", json={"name": CATEGORY, "kind": "expense"})
    client.post(f"{API}/categories", json={"name": CATEGORY, "kind": "expense"})  # 409
    client.get(f"{API}/categories")

    tx = client.post(
        f"{API}/transactions",
        json={"account_id": bank, "kind": "expense", "amount": AMOUNT, "description": DESCRIPTION},
    ).json()
    client.post(
        f"{API}/transactions",
        json={"account_id": bank, "kind": "expense", "amount": f"{AMOUNT}1", "description": "x"},
    )  # 422
    client.get(f"{API}/transactions/{tx['id']}")
    client.post(f"{API}/transactions/{tx['id']}/void")
    transfer = client.post(
        f"{API}/transfers",
        json={
            "from_account_id": bank,
            "to_account_id": other,
            "amount": AMOUNT,
            "description": DESCRIPTION,
        },
    ).json()
    client.post(f"{API}/transfers/{transfer['id']}/void")
    client.post(f"{API}/accounts/{other}/archive")
    client.post(
        f"{API}/transfers",
        json={"from_account_id": bank, "to_account_id": other, "amount": AMOUNT},
    )  # 422 account_archived
    client.post(f"{API}/accounts/{other}/unarchive")
    client.get(f"{API}/summary")
    client.get(f"{API}/accounts/{bank}/transactions")
    client.get(f"{API}/accounts/{bank}/balance")

    app.state.speech_to_text = FakeSpeechToText(TRANSCRIPT)
    app.state.entry_interpreter = FakeEntryInterpreter(
        interpretation(
            InterpretedKind.EXPENSE, account_ref="a1", amount=AMOUNT, description=DESCRIPTION
        )
    )
    client.post(
        f"{API}/voice-drafts",
        files={"audio": ("note.webm", b"\x1aE\xdf\xa3fake-audio", "audio/webm")},
        data={"duration_ms": "4000"},
    )
    client.get(f"{API}/voice-drafts/quota")
    client.post(f"{API}/auth/logout")

    # Unexpected database error whose parameters would carry the e-mail.
    monkeypatch.setattr(SqlUserRepository, "get_by_email", lambda _self, _email: None)
    assert (
        client.post(f"{API}/auth/register", json=registration_body(EMAIL, PASSWORD)).status_code
        == 500
    )


def test_no_operation_leaks_sentinels_to_logs_or_spans(
    app: FastAPI,
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
    span_exporter: InMemorySpanExporter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.DEBUG)
    run_every_operation(app, client, monkeypatch)

    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert '"request"' in logged
    assert "unhandled_exception" in logged
    assert [s for s in SENTINELS if s in logged] == []

    finished = span_exporter.get_finished_spans()
    assert any((s.attributes or {}).get("db.statement") for s in finished)
    for span in finished:
        attributes = dict(span.attributes or {})
        assert set(attributes) <= tracing.ALLOWED_ATTRIBUTES, (span.name, attributes)
        rendered = repr((span.name, attributes, span.status, span.events, span.links))
        assert [s for s in SENTINELS if s in rendered] == [], span.name
