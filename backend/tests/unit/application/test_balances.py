from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest

from finanzas.application.accounts import AccountService
from finanzas.application.balances import BalanceService
from finanzas.application.transactions import TransactionService
from finanzas.domain.errors import InvalidCursorError, InvalidDateRangeError, NotFoundError
from finanzas.domain.money import Money
from finanzas.domain.users import User
from tests.fakes import FakeClock, FakeUnitOfWork

NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)


def user(n: int) -> User:
    return User(
        id=UUID(f"0193a000-0000-7000-8000-00000000000{n}"),
        email=f"u{n}@example.com",
        password_hash="x",
        timezone="America/Bogota",
        created_at=NOW,
    )


ANA = user(1)
BETO = user(2)


@pytest.fixture
def uow() -> FakeUnitOfWork:
    return FakeUnitOfWork()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(NOW)


@pytest.fixture
def accounts(uow: FakeUnitOfWork, clock: FakeClock) -> AccountService:
    return AccountService(uow=uow, clock=clock)


@pytest.fixture
def txs(uow: FakeUnitOfWork, clock: FakeClock) -> TransactionService:
    return TransactionService(uow=uow, clock=clock)


@pytest.fixture
def balances(uow: FakeUnitOfWork, clock: FakeClock) -> BalanceService:
    return BalanceService(uow=uow, clock=clock)


def new_account(
    accounts: AccountService, name: str, currency: str = "COP", initial: str = "0"
) -> UUID:
    return accounts.create(
        ANA.id, name=name, type="cash", currency=currency, initial_balance=initial
    ).account.id


def spend(
    txs: TransactionService,
    clock: FakeClock,
    account_id: UUID,
    amount: str,
    on: date,
    kind: str = "expense",
) -> UUID:
    clock.advance(timedelta(seconds=1))  # distinct recorded_at
    return txs.record(
        ANA, account_id=account_id, kind=kind, amount=amount, transaction_date=on, description="x"
    ).transaction.id


class TestSummary:
    def test_active_accounts_with_totals_by_currency(
        self,
        balances: BalanceService,
        accounts: AccountService,
        txs: TransactionService,
        clock: FakeClock,
    ) -> None:
        bank = new_account(accounts, "Banco", initial="1200000")
        cash = new_account(accounts, "Efectivo", initial="50000")
        usd = new_account(accounts, "USD", currency="USD", initial="100")
        archived = new_account(accounts, "Vieja", initial="999")
        accounts.archive(ANA.id, archived)
        spend(txs, clock, bank, "25500", date(2026, 12, 1))
        accounts.create(BETO.id, name="Otra", type="cash", currency="COP", initial_balance="7")

        summary = balances.summary(ANA.id)

        assert [v.account.id for v in summary.accounts] == [bank, cash, usd]
        assert summary.totals_by_currency == [
            Money.of("1224500", "COP"),
            Money.of("100", "USD"),
        ]

    def test_empty(self, balances: BalanceService) -> None:
        summary = balances.summary(ANA.id)
        assert summary.accounts == []
        assert summary.totals_by_currency == []


class TestBalanceAsOf:
    def test_inclusive_and_defaults_to_today(
        self,
        balances: BalanceService,
        accounts: AccountService,
        txs: TransactionService,
        clock: FakeClock,
    ) -> None:
        acc = new_account(accounts, "Banco", initial="100")
        spend(txs, clock, acc, "10", date(2026, 11, 10))
        spend(txs, clock, acc, "5", date(2026, 11, 20), kind="income")
        spend(txs, clock, acc, "1", date(2026, 12, 2))

        assert balances.balance_as_of(ANA, acc, date(2026, 11, 9)).balance == Money.of("100", "COP")
        assert balances.balance_as_of(ANA, acc, date(2026, 11, 10)).balance == Money.of("90", "COP")
        assert balances.balance_as_of(ANA, acc, date(2026, 11, 30)).balance == Money.of("95", "COP")
        today = balances.balance_as_of(ANA, acc, None)
        assert today.as_of == date(2026, 12, 2)
        assert today.balance == Money.of("94", "COP")

    def test_voided_transaction_nets_out_at_its_date(
        self,
        balances: BalanceService,
        accounts: AccountService,
        txs: TransactionService,
        clock: FakeClock,
    ) -> None:
        acc = new_account(accounts, "Banco", initial="100")
        tx = spend(txs, clock, acc, "10", date(2026, 11, 10))
        txs.void(ANA, tx)
        assert balances.balance_as_of(ANA, acc, date(2026, 11, 10)).balance == Money.of(
            "100", "COP"
        )

    def test_other_users_account(self, balances: BalanceService, accounts: AccountService) -> None:
        acc = new_account(accounts, "Banco")
        with pytest.raises(NotFoundError):
            balances.balance_as_of(BETO, acc, None)


class TestLedger:
    @pytest.fixture
    def acc(self, accounts: AccountService, txs: TransactionService, clock: FakeClock) -> UUID:
        acc = new_account(accounts, "Banco", initial="1000")
        # Recorded out of date order on purpose: ordering must follow transaction_date.
        spend(txs, clock, acc, "100", date(2026, 11, 20))  # a
        spend(txs, clock, acc, "50", date(2026, 10, 5), kind="income")  # b
        spend(txs, clock, acc, "30", date(2026, 11, 20))  # c (same day, recorded after a)
        spend(txs, clock, acc, "1", date(2026, 12, 1))  # d
        return acc

    def test_orders_by_transaction_date_with_running_balance(
        self, balances: BalanceService, acc: UUID
    ) -> None:
        page = balances.ledger(ANA, acc)
        assert [(str(e.view.transaction.amount), str(e.running_balance)) for e in page.items] == [
            ("1.00", "919.00"),
            ("30.00", "920.00"),
            ("100.00", "950.00"),
            ("50.00", "1050.00"),
        ]
        assert page.next_cursor is None
        assert page.closing_balance == Money.of("919", "COP")

    def test_date_filter_and_closing_balance(self, balances: BalanceService, acc: UUID) -> None:
        page = balances.ledger(ANA, acc, date_from=date(2026, 11, 1), date_to=date(2026, 11, 30))
        assert [str(e.view.transaction.amount) for e in page.items] == ["30.00", "100.00"]
        # Running balances still account for movements before the period.
        assert [str(e.running_balance) for e in page.items] == ["920.00", "950.00"]
        assert page.closing_balance == Money.of("920", "COP")

    def test_cursor_pagination_is_stable(self, balances: BalanceService, acc: UUID) -> None:
        first = balances.ledger(ANA, acc, limit=3)
        assert len(first.items) == 3
        assert first.next_cursor is not None
        second = balances.ledger(ANA, acc, limit=3, cursor=first.next_cursor)
        assert [str(e.view.transaction.amount) for e in second.items] == ["50.00"]
        assert second.next_cursor is None
        ids = [e.view.transaction.id for e in first.items + second.items]
        assert ids == [e.view.transaction.id for e in balances.ledger(ANA, acc).items]

    def test_marks_voided_and_reversal(
        self, balances: BalanceService, txs: TransactionService, acc: UUID
    ) -> None:
        first = balances.ledger(ANA, acc).items[-1].view.transaction.id
        reversal = txs.void(ANA, first)
        items = balances.ledger(ANA, acc).items
        by_id = {e.view.transaction.id: e for e in items}
        assert by_id[first].view.is_voided
        assert by_id[first].view.voided_by_id == reversal.transaction.id
        assert by_id[reversal.transaction.id].view.transaction.reverses_id == first

    def test_invalid_cursor(self, balances: BalanceService, acc: UUID) -> None:
        with pytest.raises(InvalidCursorError):
            balances.ledger(ANA, acc, cursor="not-a-cursor")

    def test_inverted_range(self, balances: BalanceService, acc: UUID) -> None:
        with pytest.raises(InvalidDateRangeError):
            balances.ledger(ANA, acc, date_from=date(2026, 12, 1), date_to=date(2026, 11, 1))

    def test_other_users_account(self, balances: BalanceService, acc: UUID) -> None:
        with pytest.raises(NotFoundError):
            balances.ledger(BETO, acc)

    def test_archived_account_keeps_history(
        self, balances: BalanceService, accounts: AccountService, acc: UUID
    ) -> None:
        accounts.archive(ANA.id, acc)
        assert len(balances.ledger(ANA, acc).items) == 4
