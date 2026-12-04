from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from finanzas.domain.ids import new_id
from tests.fakes import FakeClock
from tests.helpers import API, assert_problem, register_and_login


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


def record(
    client: TestClient, account: Any, amount: str, on: str, kind: str = "expense", text: str = "x"
) -> Any:
    response = client.post(
        f"{API}/transactions",
        json={
            "account_id": account["id"],
            "kind": kind,
            "amount": amount,
            "transaction_date": on,
            "description": text,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


class TestSummary:
    def test_balances_and_totals_by_currency(self, ana: TestClient) -> None:
        bank = create_account(ana, "Bancolombia", initial="1200000")
        create_account(ana, "Efectivo")
        create_account(ana, "Cuenta USD", currency="USD", initial="100")
        old = create_account(ana, "Vieja", initial="5")
        ana.post(f"{API}/accounts/{old['id']}/archive")
        record(ana, bank, "25500", "2026-12-01")

        response = ana.get(f"{API}/summary")

        assert response.status_code == 200
        body = response.json()
        assert [(a["name"], a["balance"]) for a in body["accounts"]] == [
            ("Bancolombia", "1174500.00"),
            ("Efectivo", "0.00"),
            ("Cuenta USD", "100.00"),
        ]
        assert body["totals_by_currency"] == [
            {"amount": "1174500.00", "currency": "COP"},
            {"amount": "100.00", "currency": "USD"},
        ]

    def test_requires_authentication(self, client: TestClient) -> None:
        assert client.get(f"{API}/summary").status_code == 401


class TestBalanceAsOf:
    def test_inclusive_date_and_default_today(self, ana: TestClient) -> None:
        acc = create_account(ana, "Banco", initial="100")
        record(ana, acc, "10", "2026-11-10")
        record(ana, acc, "1", "2026-12-02")

        def at(query: str) -> Any:
            response = ana.get(f"{API}/accounts/{acc['id']}/balance{query}")
            assert response.status_code == 200, response.text
            return response.json()

        assert at("?as_of=2026-11-09")["balance"] == {"amount": "100.00", "currency": "COP"}
        assert at("?as_of=2026-11-10")["balance"]["amount"] == "90.00"
        today = at("")
        assert today["as_of"] == "2026-12-02"
        assert today["account_id"] == acc["id"]
        assert today["balance"]["amount"] == "89.00"

    def test_invalid_date_is_422(self, ana: TestClient) -> None:
        acc = create_account(ana, "Banco")
        assert ana.get(f"{API}/accounts/{acc['id']}/balance?as_of=ayer").status_code == 422


class TestLedger:
    @pytest.fixture
    def acc(self, ana: TestClient, clock: FakeClock) -> Any:
        acc = create_account(ana, "Banco", initial="1000")
        for amount, on, kind in [
            ("100", "2026-11-20", "expense"),
            ("50", "2026-10-05", "income"),  # past date recorded later
            ("30", "2026-11-20", "expense"),
            ("1", "2026-12-01", "expense"),
        ]:
            clock.advance(timedelta(seconds=1))
            record(ana, acc, amount, on, kind)
        return acc

    def url(self, acc: Any, query: str = "") -> str:
        return f"{API}/accounts/{acc['id']}/transactions{query}"

    def test_orders_by_transaction_date_with_running_balance(
        self, ana: TestClient, acc: Any
    ) -> None:
        response = ana.get(self.url(acc))
        assert response.status_code == 200
        body = response.json()
        assert [(e["amount"], e["running_balance"]) for e in body["items"]] == [
            ("1.00", "919.00"),
            ("30.00", "920.00"),
            ("100.00", "950.00"),
            ("50.00", "1050.00"),
        ]
        assert body["next_cursor"] is None
        assert body["closing_balance"] == {"amount": "919.00", "currency": "COP"}
        assert {"running_balance", "is_voided", "category"} <= set(body["items"][0])

    def test_filters_by_period(self, ana: TestClient, acc: Any) -> None:
        body = ana.get(self.url(acc, "?from=2026-11-01&to=2026-11-30")).json()
        assert [e["transaction_date"] for e in body["items"]] == ["2026-11-20", "2026-11-20"]
        assert body["closing_balance"]["amount"] == "920.00"

    def test_cursor_pagination(self, ana: TestClient, acc: Any) -> None:
        first = ana.get(self.url(acc, "?limit=2")).json()
        assert len(first["items"]) == 2
        second = ana.get(self.url(acc, f"?limit=2&cursor={first['next_cursor']}")).json()
        third_cursor = second["next_cursor"]
        assert third_cursor is None
        ids = [e["id"] for e in first["items"] + second["items"]]
        assert ids == [e["id"] for e in ana.get(self.url(acc)).json()["items"]]

    @pytest.mark.parametrize(
        "query",
        ["?limit=0", "?limit=201", "?cursor=garbage", "?from=2026-12-01&to=2026-11-01", "?to=x"],
    )
    def test_invalid_parameters_are_422(self, ana: TestClient, acc: Any, query: str) -> None:
        response = ana.get(self.url(acc, query))
        assert response.status_code == 422, response.text
        assert_problem(response.json(), 422)

    def test_limit_200_is_accepted(self, ana: TestClient, acc: Any) -> None:
        assert ana.get(self.url(acc, "?limit=200")).status_code == 200

    def test_voided_and_reversal_are_visible(self, ana: TestClient, acc: Any) -> None:
        original = ana.get(self.url(acc)).json()["items"][0]
        ana.post(f"{API}/transactions/{original['id']}/void")
        items = ana.get(self.url(acc)).json()["items"]
        reversal = next(e for e in items if e["kind"] == "reversal")
        voided = next(e for e in items if e["id"] == original["id"])
        assert voided["is_voided"] is True
        assert reversal["reverses_id"] == original["id"]
        assert items[0]["running_balance"] == "920.00"


class TestIsolation:
    def test_other_users_data_is_never_included(self, client: TestClient) -> None:
        register_and_login(client, email="ana@example.com")
        acc = create_account(client, "Banco", initial="10")
        record(client, acc, "1", "2026-12-01")
        client.cookies.clear()
        register_and_login(client, email="beto@example.com")

        assert client.get(f"{API}/accounts/{acc['id']}/transactions").status_code == 404
        assert client.get(f"{API}/accounts/{acc['id']}/balance").status_code == 404
        assert client.get(f"{API}/accounts/{new_id()}/transactions").status_code == 404
        assert client.get(f"{API}/summary").json() == {"accounts": [], "totals_by_currency": []}


def test_today_follows_user_timezone(ana: TestClient, clock: FakeClock) -> None:
    clock.set(datetime(2026, 12, 3, 3, 0, tzinfo=UTC))  # still Dec 2 in Bogotá
    acc = create_account(ana, "Banco")
    assert ana.get(f"{API}/accounts/{acc['id']}/balance").json()["as_of"] == str(date(2026, 12, 2))


def test_balances_beyond_the_input_limit_stay_readable(ana: TestClient) -> None:
    """The 999.999.999.999,99 limit applies to entered amounts, not to derived balances."""
    acc = create_account(ana, "Caja JPY", currency="JPY", initial="999999999999")
    other = create_account(ana, "Otra JPY", currency="JPY", initial="999999999999")
    record(ana, acc, "1", "2026-12-01", kind="income")

    assert ana.get(f"{API}/accounts/{acc['id']}").json()["balance"] == "1000000000000"
    summary = ana.get(f"{API}/summary")
    assert summary.status_code == 200
    assert summary.json()["totals_by_currency"] == [{"amount": "1999999999999", "currency": "JPY"}]
    ledger = ana.get(f"{API}/accounts/{acc['id']}/transactions").json()
    assert ledger["items"][0]["running_balance"] == "1000000000000"
    assert ledger["closing_balance"]["amount"] == "1000000000000"
    balance = ana.get(f"{API}/accounts/{acc['id']}/balance").json()
    assert balance["balance"]["amount"] == "1000000000000"
    assert other["balance"] == "999999999999"
