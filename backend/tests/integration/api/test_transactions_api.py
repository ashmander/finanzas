from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from finanzas.domain.ids import new_id
from finanzas.infrastructure.seed import system_category_id
from tests.fakes import FakeClock
from tests.helpers import API, assert_problem, register_and_login

FOOD = str(system_category_id("Alimentación", "expense"))
SALARY = str(system_category_id("Salario", "income"))
TX_FIELDS = {
    "id",
    "account_id",
    "kind",
    "amount",
    "signed_amount",
    "currency",
    "transaction_date",
    "recorded_at",
    "description",
    "category",
    "transfer_id",
    "reverses_id",
    "voided_by_id",
    "is_voided",
}


@pytest.fixture
def ana(client: TestClient) -> TestClient:
    register_and_login(client)
    return client


@pytest.fixture
def account(ana: TestClient) -> dict[str, Any]:
    response = ana.post(
        f"{API}/accounts",
        json={
            "name": "Bancolombia Ahorros",
            "type": "savings",
            "currency": "COP",
            "initial_balance": "1200000",
        },
    )
    assert response.status_code == 201
    data: dict[str, Any] = response.json()
    return data


def record(client: TestClient, account: dict[str, Any], **overrides: Any) -> Any:
    body = {
        "account_id": account["id"],
        "kind": "expense",
        "amount": "25500",
        "description": "Mercado",
        "category_id": FOOD,
    } | overrides
    # None means "omit the field" (the contract does not allow null descriptions).
    return client.post(f"{API}/transactions", json={k: v for k, v in body.items() if v is not None})


def balance(client: TestClient, account: dict[str, Any]) -> str:
    return str(client.get(f"{API}/accounts/{account['id']}").json()["balance"])


class TestRecord:
    def test_expense_updates_balance(self, ana: TestClient, account: dict[str, Any]) -> None:
        response = record(ana, account)
        assert response.status_code == 201, response.text
        body = response.json()
        assert set(body) == TX_FIELDS
        assert body["kind"] == "expense"
        assert body["amount"] == "25500.00"
        assert body["signed_amount"] == "-25500.00"
        assert body["currency"] == "COP"
        assert body["transaction_date"] == "2026-12-02"  # FakeClock today in America/Bogota
        assert body["category"] == {
            "id": FOOD,
            "name": "Alimentación",
            "kind": "expense",
            "is_system": True,
        }
        assert body["is_voided"] is False
        assert body["voided_by_id"] is None
        assert balance(ana, account) == "1174500.00"

    def test_income_without_description(self, ana: TestClient, account: dict[str, Any]) -> None:
        response = record(
            ana, account, kind="income", amount="3000000", category_id=SALARY, description=None
        )
        assert response.status_code == 201, response.text
        assert response.json()["description"] is None
        assert balance(ana, account) == "4200000.00"

    @pytest.mark.parametrize(
        ("overrides", "field"),
        [
            ({"amount": "0"}, "amount"),
            ({"amount": "-10"}, "amount"),
            ({"amount": ""}, "amount"),
            ({"amount": "10.001"}, "amount"),
            ({"amount": 10}, "amount"),
            ({"amount": "1000000000000"}, "amount"),
            ({"transaction_date": "2026-12-03"}, "transaction_date"),
            ({"description": None, "category_id": None}, "description"),
            ({"description": "x" * 201}, "description"),
            ({"kind": "income"}, "category_id"),  # Alimentación is an expense category
            ({"kind": "reversal"}, "kind"),
        ],
    )
    def test_validation_errors_report_field(
        self, ana: TestClient, account: dict[str, Any], overrides: dict[str, Any], field: str
    ) -> None:
        response = record(ana, account, **overrides)
        assert response.status_code == 422, response.text
        assert_problem(response.json(), 422)
        assert any(e["field"] == field for e in response.json()["errors"]), response.json()
        assert balance(ana, account) == "1200000.00"

    def test_past_date_is_accepted(self, ana: TestClient, account: dict[str, Any]) -> None:
        response = record(ana, account, transaction_date="2026-11-15")
        assert response.status_code == 201
        assert response.json()["transaction_date"] == "2026-11-15"

    def test_future_date_follows_user_timezone(
        self, ana: TestClient, account: dict[str, Any], clock: FakeClock
    ) -> None:
        clock.set(datetime(2026, 12, 3, 4, 59, tzinfo=UTC))  # 23:59 on Dec 2 in Bogotá
        assert record(ana, account, transaction_date="2026-12-03").status_code == 422
        clock.set(datetime(2026, 12, 3, 5, 0, tzinfo=UTC))  # midnight Dec 3 in Bogotá
        assert record(ana, account, transaction_date="2026-12-03").status_code == 201

    def test_archived_account_is_rejected(self, ana: TestClient, account: dict[str, Any]) -> None:
        ana.post(f"{API}/accounts/{account['id']}/archive")
        response = record(ana, account)
        assert response.status_code == 422
        assert response.json()["type"].endswith("account_archived")

    def test_unknown_account_is_404(self, ana: TestClient, account: dict[str, Any]) -> None:
        response = record(ana, {"id": str(new_id())})
        assert response.status_code == 404

    def test_requires_csrf(self, ana: TestClient, account: dict[str, Any]) -> None:
        del ana.headers["X-CSRF-Token"]
        assert record(ana, account).status_code == 403

    def test_account_currency_becomes_locked(
        self, ana: TestClient, account: dict[str, Any]
    ) -> None:
        record(ana, account)
        response = ana.patch(f"{API}/accounts/{account['id']}", json={"currency": "USD"})
        assert response.status_code == 422


class TestGetAndVoid:
    def test_void_creates_reversal_and_restores_balance(
        self, ana: TestClient, account: dict[str, Any]
    ) -> None:
        original = record(ana, account).json()
        response = ana.post(f"{API}/transactions/{original['id']}/void")
        assert response.status_code == 201, response.text
        reversal = response.json()
        assert reversal["kind"] == "reversal"
        assert reversal["reverses_id"] == original["id"]
        assert reversal["signed_amount"] == "25500.00"
        assert reversal["transaction_date"] == original["transaction_date"]
        assert balance(ana, account) == "1200000.00"

        fetched = ana.get(f"{API}/transactions/{original['id']}").json()
        assert fetched["is_voided"] is True
        assert fetched["voided_by_id"] == reversal["id"]

    def test_double_void_is_conflict(self, ana: TestClient, account: dict[str, Any]) -> None:
        original = record(ana, account).json()
        ana.post(f"{API}/transactions/{original['id']}/void")
        response = ana.post(f"{API}/transactions/{original['id']}/void")
        assert response.status_code == 409
        assert_problem(response.json(), 409)
        assert balance(ana, account) == "1200000.00"

    def test_reversal_cannot_be_voided(self, ana: TestClient, account: dict[str, Any]) -> None:
        original = record(ana, account).json()
        reversal = ana.post(f"{API}/transactions/{original['id']}/void").json()
        assert ana.post(f"{API}/transactions/{reversal['id']}/void").status_code == 422

    def test_unknown_transaction_is_404(self, ana: TestClient) -> None:
        assert ana.get(f"{API}/transactions/{new_id()}").status_code == 404
        assert ana.post(f"{API}/transactions/{new_id()}/void").status_code == 404


class TestCategories:
    def test_lists_system_categories_by_kind(self, ana: TestClient) -> None:
        response = ana.get(f"{API}/categories?kind=income")
        assert response.status_code == 200
        assert [(c["name"], c["is_system"]) for c in response.json()] == [
            ("Otros", True),
            ("Salario", True),
        ]
        assert len(ana.get(f"{API}/categories").json()) == 9

    def test_create_own_category_and_use_it(self, ana: TestClient, account: dict[str, Any]) -> None:
        response = ana.post(f"{API}/categories", json={"name": "Mascotas", "kind": "expense"})
        assert response.status_code == 201
        category = response.json()
        assert category["is_system"] is False
        assert record(ana, account, category_id=category["id"]).status_code == 201

    def test_duplicate_is_conflict(self, ana: TestClient) -> None:
        response = ana.post(f"{API}/categories", json={"name": "alimentación", "kind": "expense"})
        assert response.status_code == 409

    def test_invalid_kind_is_422(self, ana: TestClient) -> None:
        assert ana.get(f"{API}/categories?kind=transfer").status_code == 422
        response = ana.post(f"{API}/categories", json={"name": "X", "kind": "transfer"})
        assert response.status_code == 422


class TestIsolation:
    """FR-015: another user's resources behave like ones that do not exist."""

    def test_other_users_resources_are_404(self, client: TestClient) -> None:
        register_and_login(client, email="ana@example.com")
        account = client.post(
            f"{API}/accounts", json={"name": "Caja", "type": "cash", "currency": "COP"}
        ).json()
        tx = record(client, account).json()
        own_category = client.post(
            f"{API}/categories", json={"name": "Mascotas", "kind": "expense"}
        ).json()

        client.cookies.clear()
        register_and_login(client, email="beto@example.com")
        assert client.get(f"{API}/transactions/{tx['id']}").status_code == 404
        assert client.post(f"{API}/transactions/{tx['id']}/void").status_code == 404
        assert record(client, account).status_code == 404
        beto_account = client.post(
            f"{API}/accounts", json={"name": "Caja", "type": "cash", "currency": "COP"}
        ).json()
        assert record(client, beto_account, category_id=own_category["id"]).status_code == 404
        names = {c["name"] for c in client.get(f"{API}/categories").json()}
        assert "Mascotas" not in names
