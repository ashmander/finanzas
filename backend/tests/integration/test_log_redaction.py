"""Constitution V: logs never contain emails, passwords, amounts or descriptions.

Runs complete flows (including failures and an unexpected database error, whose traceback
would normally carry the SQL parameters) and scans every captured log line.
"""

from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from finanzas.config import Settings
from finanzas.infrastructure.repositories import SqlUserRepository
from tests.helpers import API, registration_body

EMAIL = "secret-person@example.com"
PASSWORD = "UltraSecretPassphrase42"
SECRETS = [
    EMAIL,
    PASSWORD,
    "7654321",  # initial balance
    "1234567",  # expense amount
    "4444444",  # transfer amount
    "9876543",  # rejected amount (validation error)
    "SecretDescriptionText",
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


@pytest.fixture
def logs(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    caplog.set_level(logging.DEBUG)
    return caplog


def run_flows(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert (
        client.post(f"{API}/auth/register", json=registration_body(EMAIL, PASSWORD)).status_code
        == 201
    )
    assert (
        client.post(
            f"{API}/auth/login", json={"email": EMAIL, "password": "wrong-password-123"}
        ).status_code
        == 401
    )
    login = client.post(f"{API}/auth/login", json={"email": EMAIL, "password": PASSWORD})
    client.headers["X-CSRF-Token"] = login.json()["csrf_token"]

    def account(name: str, initial: str) -> str:
        response = client.post(
            f"{API}/accounts",
            json={"name": name, "type": "cash", "currency": "COP", "initial_balance": initial},
        )
        assert response.status_code == 201
        return str(response.json()["id"])

    bank = account("Banco", "7654321")
    cash = account("Efectivo", "0")
    tx = client.post(
        f"{API}/transactions",
        json={
            "account_id": bank,
            "kind": "expense",
            "amount": "1234567",
            "description": "SecretDescriptionText",
        },
    ).json()
    assert (
        client.post(
            f"{API}/transactions",
            json={
                "account_id": bank,
                "kind": "expense",
                "amount": "9876543.001",
                "description": "x",
            },
        ).status_code
        == 422
    )
    client.post(f"{API}/transactions/{tx['id']}/void")
    transfer = client.post(
        f"{API}/transfers",
        json={"from_account_id": bank, "to_account_id": cash, "amount": "4444444"},
    ).json()
    client.post(f"{API}/transfers/{transfer['id']}/void")
    client.get(f"{API}/summary")
    client.get(f"{API}/accounts/{bank}/transactions")
    client.get(f"{API}/accounts/{bank}/balance")

    # Unexpected DB error: bypass the duplicate check so the UNIQUE(email) constraint fails.
    monkeypatch.setattr(SqlUserRepository, "get_by_email", lambda _self, _email: None)
    response = client.post(f"{API}/auth/register", json=registration_body(EMAIL, PASSWORD))
    assert response.status_code == 500
    assert EMAIL not in response.text


def test_logs_never_contain_personal_or_financial_data(
    app: FastAPI,
    client: TestClient,
    logs: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_flows(client, monkeypatch)

    # structlog renders each event (traceback included) as one JSON message.
    text = "\n".join(record.getMessage() for record in logs.records)
    assert '"request"' in text  # the request log lines were captured
    assert "unhandled_exception" in text  # and so was the unexpected error
    leaked = [secret for secret in SECRETS if secret in text]
    assert leaked == []
