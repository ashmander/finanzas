from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from finanzas.domain.ids import new_id
from finanzas.infrastructure.models import AccountModel, TransactionModel
from tests.helpers import API, assert_problem, register_and_login

PROBLEM_JSON = "application/problem+json"
ACCOUNT_FIELDS = {
    "id",
    "name",
    "type",
    "currency",
    "initial_balance",
    "balance",
    "status",
    "has_transactions",
    "created_at",
}


@pytest.fixture
def ana(client: TestClient) -> TestClient:
    register_and_login(client)
    return client


def create_account(client: TestClient, **overrides: Any) -> dict[str, Any]:
    body = {"name": "Bancolombia Ahorros", "type": "savings", "currency": "COP"} | overrides
    response = client.post(f"{API}/accounts", json=body)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


def add_transaction(app: FastAPI, account: dict[str, Any], signed_minor: int) -> None:
    """Insert a ledger row directly (the transactions API arrives with US2)."""
    with app.state.session_factory() as db:
        user_id = db.get_one(AccountModel, UUID(account["id"])).user_id
        db.add(
            TransactionModel(
                id=new_id(),
                user_id=user_id,
                account_id=UUID(account["id"]),
                kind="income" if signed_minor > 0 else "expense",
                amount_minor=abs(signed_minor),
                signed_amount_minor=signed_minor,
                currency=account["currency"],
                transaction_date=date(2026, 12, 1),
                recorded_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
                description="test",
            )
        )
        db.commit()


class TestCreate:
    def test_creates_account_with_initial_balance(self, ana: TestClient) -> None:
        body = create_account(ana, initial_balance="1200000")
        assert set(body) == ACCOUNT_FIELDS
        assert body["name"] == "Bancolombia Ahorros"
        assert body["type"] == "savings"
        assert body["currency"] == "COP"
        assert body["initial_balance"] == "1200000.00"
        assert body["balance"] == "1200000.00"
        assert body["status"] == "active"
        assert body["has_transactions"] is False

    def test_initial_balance_defaults_to_zero(self, ana: TestClient) -> None:
        assert create_account(ana, name="Efectivo", type="cash")["balance"] == "0.00"

    def test_negative_initial_balance(self, ana: TestClient) -> None:
        body = create_account(ana, name="Visa", type="credit_card", initial_balance="-350000.50")
        assert body["balance"] == "-350000.50"

    def test_duplicate_name_is_conflict(self, ana: TestClient) -> None:
        create_account(ana)
        response = ana.post(
            f"{API}/accounts",
            json={"name": " bancolombia ahorros ", "type": "savings", "currency": "COP"},
        )
        assert response.status_code == 409
        assert response.headers["content-type"].startswith(PROBLEM_JSON)
        body = response.json()
        assert_problem(body, 409)
        assert body["errors"][0]["field"] == "name"

    @pytest.mark.parametrize(
        ("payload", "field"),
        [
            ({"name": "", "type": "cash", "currency": "COP"}, "name"),
            ({"name": "   ", "type": "cash", "currency": "COP"}, "name"),
            ({"name": "x" * 61, "type": "cash", "currency": "COP"}, "name"),
            ({"name": "Caja", "type": "loan", "currency": "COP"}, "type"),
            ({"name": "Caja", "type": "cash", "currency": "XXX"}, "currency"),
            ({"name": "Caja", "type": "cash", "currency": "cop"}, "currency"),
            (
                {"name": "Caja", "type": "cash", "currency": "COP", "initial_balance": "1.001"},
                "initial_balance",
            ),
            (
                {"name": "Caja", "type": "cash", "currency": "COP", "initial_balance": 10},
                "initial_balance",
            ),
            (
                {"name": "Caja", "type": "cash", "currency": "COP", "initial_balance": "abc"},
                "initial_balance",
            ),
        ],
    )
    def test_validation_errors_report_field(
        self, ana: TestClient, payload: dict[str, Any], field: str
    ) -> None:
        response = ana.post(f"{API}/accounts", json=payload)
        assert response.status_code == 422, response.text
        body = response.json()
        assert_problem(body, 422)
        assert any(e["field"] == field for e in body["errors"]), body

    def test_requires_authentication(self, client: TestClient) -> None:
        response = client.post(
            f"{API}/accounts", json={"name": "Caja", "type": "cash", "currency": "COP"}
        )
        assert response.status_code == 401

    def test_requires_csrf(self, ana: TestClient) -> None:
        del ana.headers["X-CSRF-Token"]
        response = ana.post(
            f"{API}/accounts", json={"name": "Caja", "type": "cash", "currency": "COP"}
        )
        assert response.status_code == 403


class TestRead:
    def test_list_defaults_to_active(self, ana: TestClient) -> None:
        a = create_account(ana, name="A")
        b = create_account(ana, name="B")
        ana.post(f"{API}/accounts/{b['id']}/archive")

        def names(query: str = "") -> list[str]:
            response = ana.get(f"{API}/accounts{query}")
            assert response.status_code == 200
            return [acc["name"] for acc in response.json()]

        assert names() == ["A"]
        assert names("?status=active") == ["A"]
        assert names("?status=archived") == ["B"]
        assert names("?status=all") == ["A", "B"]
        assert a["id"] != b["id"]

    def test_list_invalid_status_is_422(self, ana: TestClient) -> None:
        assert ana.get(f"{API}/accounts?status=deleted").status_code == 422

    def test_get_includes_ledger_balance(self, app: FastAPI, ana: TestClient) -> None:
        account = create_account(ana, initial_balance="1200000")
        add_transaction(app, account, -2_550_000)  # 25.500,00
        response = ana.get(f"{API}/accounts/{account['id']}")
        assert response.status_code == 200
        body = response.json()
        assert body["balance"] == "1174500.00"
        assert body["has_transactions"] is True
        listed = ana.get(f"{API}/accounts").json()
        assert listed[0]["balance"] == "1174500.00"

    def test_unknown_account_is_404(self, ana: TestClient) -> None:
        response = ana.get(f"{API}/accounts/{new_id()}")
        assert response.status_code == 404
        assert_problem(response.json(), 404)

    def test_invalid_id_is_422(self, ana: TestClient) -> None:
        assert ana.get(f"{API}/accounts/not-a-uuid").status_code == 422


class TestIsolation:
    """FR-015: another user's account behaves exactly like one that does not exist."""

    def test_other_users_account_is_404_everywhere(self, client: TestClient) -> None:
        register_and_login(client, email="ana@example.com")
        account = create_account(client)
        client.cookies.clear()
        register_and_login(client, email="beto@example.com")

        account_url = f"{API}/accounts/{account['id']}"
        assert client.get(account_url).status_code == 404
        assert client.patch(account_url, json={"name": "Mía"}).status_code == 404
        assert client.post(f"{account_url}/archive").status_code == 404
        assert client.post(f"{account_url}/unarchive").status_code == 404
        assert client.get(f"{API}/accounts?status=all").json() == []


class TestUpdate:
    def test_rename_and_retype(self, ana: TestClient) -> None:
        account = create_account(ana)
        response = ana.patch(
            f"{API}/accounts/{account['id']}", json={"name": "Ahorros", "type": "checking"}
        )
        assert response.status_code == 200
        assert (response.json()["name"], response.json()["type"]) == ("Ahorros", "checking")

    def test_empty_body_is_422(self, ana: TestClient) -> None:
        account = create_account(ana)
        assert ana.patch(f"{API}/accounts/{account['id']}", json={}).status_code == 422

    def test_rename_to_existing_name_is_409(self, ana: TestClient) -> None:
        create_account(ana, name="Efectivo")
        account = create_account(ana, name="Caja")
        response = ana.patch(f"{API}/accounts/{account['id']}", json={"name": "EFECTIVO"})
        assert response.status_code == 409

    def test_change_currency_without_transactions(self, ana: TestClient) -> None:
        account = create_account(ana, initial_balance="100")
        response = ana.patch(f"{API}/accounts/{account['id']}", json={"currency": "USD"})
        assert response.status_code == 200
        assert response.json()["currency"] == "USD"
        assert response.json()["balance"] == "100.00"

    def test_change_currency_with_transactions_is_locked(
        self, app: FastAPI, ana: TestClient
    ) -> None:
        account = create_account(ana)
        add_transaction(app, account, 10_000)
        response = ana.patch(f"{API}/accounts/{account['id']}", json={"currency": "USD"})
        assert response.status_code == 422
        assert response.json()["type"].endswith("currency_locked")
        assert response.json()["errors"][0]["field"] == "currency"


class TestArchive:
    def test_archive_and_unarchive(self, ana: TestClient) -> None:
        account = create_account(ana)
        archived = ana.post(f"{API}/accounts/{account['id']}/archive")
        assert archived.status_code == 200
        assert archived.json()["status"] == "archived"
        restored = ana.post(f"{API}/accounts/{account['id']}/unarchive")
        assert restored.status_code == 200
        assert restored.json()["status"] == "active"

    def test_archived_name_can_be_reused_but_blocks_unarchive(self, ana: TestClient) -> None:
        old = create_account(ana, name="Efectivo", type="cash")
        ana.post(f"{API}/accounts/{old['id']}/archive")
        create_account(ana, name="efectivo", type="cash")
        response = ana.post(f"{API}/accounts/{old['id']}/unarchive")
        assert response.status_code == 409
        assert_problem(response.json(), 409)


def test_method_not_allowed_lists_every_method(ana: TestClient) -> None:
    response = ana.delete(f"{API}/accounts")
    assert response.status_code == 405
    assert set(response.headers["allow"].split(", ")) == {"GET", "POST"}
