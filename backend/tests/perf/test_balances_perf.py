"""SC-003: summary and history of an account with 5.000 transactions respond in < 1 s."""

from __future__ import annotations

import time
from datetime import date, timedelta
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import insert

from finanzas.domain.ids import new_id
from finanzas.infrastructure.models import AccountModel, TransactionModel
from tests.helpers import API, register_and_login

pytestmark = pytest.mark.perf

N = 5_000
BUDGET_SECONDS = 1.0


def seed(app: FastAPI, account_id: UUID) -> None:
    with app.state.session_factory() as db:
        account = db.get_one(AccountModel, account_id)
        recorded = app.state.clock.now()
        rows = []
        for i in range(N):
            amount = 1_000 + i
            signed = amount if i % 3 == 0 else -amount
            rows.append(
                {
                    "id": new_id(),
                    "user_id": account.user_id,
                    "account_id": account_id,
                    "kind": "income" if signed > 0 else "expense",
                    "amount_minor": amount,
                    "signed_amount_minor": signed,
                    "currency": "COP",
                    "transaction_date": date(2026, 12, 2) - timedelta(days=i % 700),
                    "recorded_at": recorded + timedelta(milliseconds=i),
                    "description": "perf",
                }
            )
        db.execute(insert(TransactionModel), rows)
        db.commit()


def timed(client: TestClient, url: str) -> float:
    start = time.perf_counter()
    response = client.get(url)
    elapsed = time.perf_counter() - start
    assert response.status_code == 200, response.text
    return elapsed


def test_summary_and_history_with_5000_transactions(app: FastAPI, client: TestClient) -> None:
    register_and_login(client)
    account = client.post(
        f"{API}/accounts", json={"name": "Banco", "type": "savings", "currency": "COP"}
    ).json()
    seed(app, UUID(account["id"]))

    assert timed(client, f"{API}/summary") < BUDGET_SECONDS
    history = f"{API}/accounts/{account['id']}/transactions"
    assert timed(client, history) < BUDGET_SECONDS
    assert timed(client, f"{history}?limit=200&from=2025-01-01&to=2025-12-31") < BUDGET_SECONDS
    last_page = client.get(f"{history}?limit=200").json()["next_cursor"]
    assert timed(client, f"{history}?limit=200&cursor={last_page}") < BUDGET_SECONDS
