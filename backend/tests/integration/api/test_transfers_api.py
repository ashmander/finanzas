from typing import Any

import pytest
from fastapi.testclient import TestClient

from finanzas.domain.ids import new_id
from finanzas.domain.transactions import Transaction
from finanzas.infrastructure.repositories import SqlTransactionRepository
from tests.helpers import API, assert_problem, register_and_login

TRANSFER_FIELDS = {
    "id",
    "from_account_id",
    "to_account_id",
    "amount",
    "currency",
    "transaction_date",
    "description",
    "is_voided",
}


@pytest.fixture
def ana(client: TestClient) -> TestClient:
    register_and_login(client)
    return client


def create_account(client: TestClient, name: str, currency: str = "COP", initial: str = "0") -> Any:
    response = client.post(
        f"{API}/accounts",
        json={"name": name, "type": "cash", "currency": currency, "initial_balance": initial},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def bank(ana: TestClient) -> Any:
    return create_account(ana, "Bancolombia", initial="1000000")


@pytest.fixture
def cash(ana: TestClient) -> Any:
    return create_account(ana, "Efectivo")


def transfer(client: TestClient, source: Any, target: Any, **overrides: Any) -> Any:
    body = {"from_account_id": source["id"], "to_account_id": target["id"], "amount": "200000"}
    return client.post(f"{API}/transfers", json=body | overrides)


def balance(client: TestClient, account: Any) -> str:
    return str(client.get(f"{API}/accounts/{account['id']}").json()["balance"])


class TestCreate:
    def test_moves_money_and_appears_in_both_histories(
        self, ana: TestClient, bank: Any, cash: Any
    ) -> None:
        totals_before = ana.get(f"{API}/summary").json()["totals_by_currency"]
        response = transfer(ana, bank, cash, description="Retiro cajero")
        assert response.status_code == 201, response.text
        body = response.json()
        assert set(body) == TRANSFER_FIELDS
        assert body["amount"] == "200000.00"
        assert body["currency"] == "COP"
        assert body["transaction_date"] == "2026-12-02"
        assert body["is_voided"] is False

        assert balance(ana, bank) == "800000.00"
        assert balance(ana, cash) == "200000.00"
        assert ana.get(f"{API}/summary").json()["totals_by_currency"] == totals_before

        out_leg = ana.get(f"{API}/accounts/{bank['id']}/transactions").json()["items"][0]
        in_leg = ana.get(f"{API}/accounts/{cash['id']}/transactions").json()["items"][0]
        assert (out_leg["kind"], out_leg["signed_amount"]) == ("transfer_out", "-200000.00")
        assert (in_leg["kind"], in_leg["signed_amount"]) == ("transfer_in", "200000.00")
        assert out_leg["transfer_id"] == in_leg["transfer_id"] == body["id"]
        assert out_leg["description"] == "Retiro cajero"

    def test_same_account_is_422(self, ana: TestClient, bank: Any) -> None:
        response = transfer(ana, bank, bank)
        assert response.status_code == 422
        assert response.json()["type"].endswith("same_account_transfer")

    def test_different_currencies_is_422(self, ana: TestClient, bank: Any) -> None:
        usd = create_account(ana, "Cuenta USD", currency="USD", initial="100")
        response = transfer(ana, bank, usd)
        assert response.status_code == 422
        assert_problem(response.json(), 422)
        assert response.json()["errors"][0]["field"] == "to_account_id"
        assert balance(ana, bank) == "1000000.00"

    @pytest.mark.parametrize(
        ("overrides", "field"),
        [
            ({"amount": "0"}, "amount"),
            ({"amount": "-1"}, "amount"),
            ({"amount": "1.001"}, "amount"),
            ({"transaction_date": "2026-12-03"}, "transaction_date"),
            ({"description": "x" * 201}, "description"),
        ],
    )
    def test_validation(
        self, ana: TestClient, bank: Any, cash: Any, overrides: dict[str, str], field: str
    ) -> None:
        response = transfer(ana, bank, cash, **overrides)
        assert response.status_code == 422, response.text
        assert any(e["field"] == field for e in response.json()["errors"])

    def test_archived_destination_is_422(self, ana: TestClient, bank: Any, cash: Any) -> None:
        ana.post(f"{API}/accounts/{cash['id']}/archive")
        assert transfer(ana, bank, cash).status_code == 422

    def test_failure_on_second_leg_persists_nothing(
        self, ana: TestClient, bank: Any, cash: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        original_add = SqlTransactionRepository.add
        calls = {"n": 0}

        def failing_add(self: SqlTransactionRepository, transaction: Transaction) -> None:
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("simulated crash on second leg")
            original_add(self, transaction)

        monkeypatch.setattr(SqlTransactionRepository, "add", failing_add)
        assert transfer(ana, bank, cash).status_code == 500
        monkeypatch.undo()

        assert balance(ana, bank) == "1000000.00"
        assert balance(ana, cash) == "0.00"
        assert ana.get(f"{API}/accounts/{bank['id']}/transactions").json()["items"] == []

    def test_requires_csrf(self, ana: TestClient, bank: Any, cash: Any) -> None:
        del ana.headers["X-CSRF-Token"]
        assert transfer(ana, bank, cash).status_code == 403


class TestVoid:
    def test_reverses_both_legs(self, ana: TestClient, bank: Any, cash: Any) -> None:
        created = transfer(ana, bank, cash).json()
        response = ana.post(f"{API}/transfers/{created['id']}/void")
        assert response.status_code == 201, response.text
        assert response.json()["is_voided"] is True
        assert balance(ana, bank) == "1000000.00"
        assert balance(ana, cash) == "0.00"
        items = ana.get(f"{API}/accounts/{cash['id']}/transactions").json()["items"]
        assert [e["kind"] for e in items] == ["reversal", "transfer_in"]
        assert items[1]["is_voided"] is True

    def test_double_void_is_409(self, ana: TestClient, bank: Any, cash: Any) -> None:
        created = transfer(ana, bank, cash).json()
        ana.post(f"{API}/transfers/{created['id']}/void")
        response = ana.post(f"{API}/transfers/{created['id']}/void")
        assert response.status_code == 409
        assert balance(ana, bank) == "1000000.00"

    def test_leg_void_via_transactions_is_422(self, ana: TestClient, bank: Any, cash: Any) -> None:
        transfer(ana, bank, cash)
        leg = ana.get(f"{API}/accounts/{bank['id']}/transactions").json()["items"][0]
        response = ana.post(f"{API}/transactions/{leg['id']}/void")
        assert response.status_code == 422
        assert response.json()["type"].endswith("not_voidable")

    def test_unknown_transfer_is_404(self, ana: TestClient) -> None:
        assert ana.post(f"{API}/transfers/{new_id()}/void").status_code == 404


class TestIsolation:
    def test_other_users_accounts_and_transfers_are_404(self, client: TestClient) -> None:
        register_and_login(client, email="ana@example.com")
        bank = create_account(client, "Banco", initial="100")
        cash = create_account(client, "Efectivo")
        created = transfer(client, bank, cash, amount="10").json()
        client.cookies.clear()
        register_and_login(client, email="beto@example.com")
        mine = create_account(client, "Mía")

        assert transfer(client, bank, mine, amount="1").status_code == 404
        assert transfer(client, mine, cash, amount="1").status_code == 404
        assert client.post(f"{API}/transfers/{created['id']}/void").status_code == 404
