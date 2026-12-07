"""Operator commands for the data subject's rights and support (spec 004 US5, research R13).

data-model.md › Exportación de datos, › Eliminación de cuenta. Runs on SQLite and, with
Docker, on PostgreSQL (the production engine).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select

from finanzas.application.data_policy import CURRENT_POLICY_VERSION
from finanzas.config import Settings
from finanzas.infrastructure.models import (
    Base,
    DataConsentModel,
    SessionModel,
    TransactionModel,
    UserModel,
)
from finanzas.main import create_app
from finanzas.ops.users import main
from tests.conftest import create_schema
from tests.helpers import API, DEFAULT_PASSWORD, login, register

ANA = "ana@example.com"
BEA = "bea@example.com"


@pytest.fixture(params=["sqlite", pytest.param("postgres", marks=pytest.mark.postgres)])
def database_url(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[str]:
    if request.param == "sqlite":
        yield f"sqlite:///{tmp_path / 'ops.db'}"
        return
    url: str = request.getfixturevalue("postgres_url")
    engine = create_engine(url)
    Base.metadata.drop_all(engine)
    engine.dispose()
    yield url


def _seed_user(client: TestClient, email: str) -> dict[str, str]:
    register(client, email=email)
    client.headers["X-CSRF-Token"] = login(client, email=email)

    def account(name: str, initial: str) -> str:
        response = client.post(
            f"{API}/accounts",
            json={"name": name, "type": "savings", "currency": "COP", "initial_balance": initial},
        )
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    bank, cash = account("Banco", "100000"), account("Efectivo", "0")
    category = client.post(f"{API}/categories", json={"name": "Mascotas", "kind": "expense"})
    assert category.status_code == 201, category.text
    expense = client.post(
        f"{API}/transactions",
        json={
            "account_id": bank,
            "kind": "expense",
            "amount": "2500.50",
            "description": "Comida",
            "category_id": category.json()["id"],
        },
    )
    assert expense.status_code == 201, expense.text
    voided = client.post(
        f"{API}/transactions",
        json={"account_id": bank, "kind": "expense", "amount": "10", "description": "Error"},
    ).json()
    assert client.post(f"{API}/transactions/{voided['id']}/void").status_code == 201
    transfer = client.post(
        f"{API}/transfers", json={"from_account_id": bank, "to_account_id": cash, "amount": "300"}
    )
    assert transfer.status_code == 201, transfer.text
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    return {"bank": bank, "cash": cash}


@pytest.fixture
def seeded(database_url: str, settings: Settings) -> Iterator[tuple[str, TestClient]]:
    app = create_app(settings.model_copy(update={"database_url": database_url}))
    create_schema(app.state.engine)
    with TestClient(app) as client:
        _seed_user(client, ANA)
        _seed_user(client, BEA)
        yield database_url, client
    app.state.engine.dispose()


def run(url: str, *args: str) -> int:
    return main(["--database-url", url, *args])


def _balances(client: TestClient, email: str) -> dict[str, str]:
    client.headers["X-CSRF-Token"] = login(client, email=email)
    summary = client.get(f"{API}/accounts").json()
    client.post(f"{API}/auth/logout")
    client.cookies.clear()
    return {a["name"]: a["balance"] for a in summary}


def _count(url: str, model: Any, **where: Any) -> int:
    engine = create_engine(url)
    with engine.connect() as conn:
        query = select(func.count()).select_from(model)
        for column, value in where.items():
            query = query.where(getattr(model, column) == value)
        total = int(conn.execute(query).scalar_one())
    engine.dispose()
    return total


def _user_id(url: str, email: str) -> Any:
    engine = create_engine(url)
    with engine.connect() as conn:
        user_id = conn.execute(select(UserModel.id).where(UserModel.email == email)).scalar_one()
    engine.dispose()
    return user_id


class TestExport:
    def test_exports_only_that_users_data(
        self, seeded: tuple[str, TestClient], tmp_path: Path
    ) -> None:
        url, _ = seeded
        out = tmp_path / "ana.json"

        assert run(url, "export", "--email", ANA, "--out", str(out)) == 0

        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["user"]["email"] == ANA
        assert data["consent"]["policy_version"] == CURRENT_POLICY_VERSION
        assert {a["name"] for a in data["accounts"]} == {"Banco", "Efectivo"}
        assert {c["name"] for c in data["categories"]} == {"Mascotas"}  # no system categories
        assert len(data["transfers"]) == 1
        expense = next(t for t in data["transactions"] if t["description"] == "Comida")
        assert expense["amount_minor"] == 250050
        assert expense["currency"] == "COP"
        assert isinstance(expense["amount_minor"], int)  # never float (constitution I)
        assert any(t["reverses_id"] for t in data["transactions"])  # the voided expense
        assert BEA not in out.read_text(encoding="utf-8")

    def test_unknown_email_fails(self, seeded: tuple[str, TestClient], tmp_path: Path) -> None:
        url, _ = seeded

        assert (
            run(url, "export", "--email", "nobody@example.com", "--out", str(tmp_path / "x")) == 1
        )
        assert not (tmp_path / "x").exists()


class TestDelete:
    def test_requires_typing_the_email_again(self, seeded: tuple[str, TestClient]) -> None:
        url, _ = seeded

        assert run(url, "delete", "--email", ANA, "--confirm", BEA) == 1
        assert _count(url, UserModel, email=ANA) == 1

    def test_deletes_everything_of_that_user_only(self, seeded: tuple[str, TestClient]) -> None:
        url, client = seeded
        bea_before = _balances(client, BEA)
        ana_id = _user_id(url, ANA)

        assert run(url, "delete", "--email", ANA, "--confirm", ANA) == 0

        assert _count(url, UserModel, email=ANA) == 0
        assert _count(url, TransactionModel, user_id=ana_id) == 0
        assert _count(url, SessionModel, user_id=ana_id) == 0
        assert _count(url, DataConsentModel, user_id=ana_id) == 0
        assert _balances(client, BEA) == bea_before


class TestResetPassword:
    def test_prints_a_temporary_password_once_and_closes_sessions(
        self,
        seeded: tuple[str, TestClient],
        capsys: pytest.CaptureFixture[str],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        url, client = seeded
        login(client, email=ANA)  # an open session (cookie kept in the client) must be closed
        caplog.set_level(logging.DEBUG)

        assert run(url, "reset-password", "--email", ANA) == 0

        printed = capsys.readouterr().out
        temporary = printed.strip().splitlines()[-1]
        assert len(temporary) >= 16
        assert printed.count(temporary) == 1
        assert temporary not in caplog.text
        assert client.get(f"{API}/me").status_code == 401
        client.cookies.clear()
        assert (
            client.post(
                f"{API}/auth/login", json={"email": ANA, "password": DEFAULT_PASSWORD}
            ).status_code
            == 401
        )
        assert (
            client.post(f"{API}/auth/login", json={"email": ANA, "password": temporary}).status_code
            == 200
        )


class TestConsent:
    def test_records_the_current_version_for_a_migrated_user(
        self, seeded: tuple[str, TestClient]
    ) -> None:
        url, _ = seeded
        ana_id = _user_id(url, ANA)
        engine = create_engine(url)
        with engine.begin() as conn:
            conn.execute(
                DataConsentModel.__table__.delete().where(DataConsentModel.user_id == ana_id)
            )
        engine.dispose()

        assert run(url, "consent", "--email", ANA) == 0
        assert run(url, "consent", "--email", ANA) == 0  # idempotent

        assert _count(url, DataConsentModel, user_id=ana_id) == 1
