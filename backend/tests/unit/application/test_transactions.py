from datetime import UTC, date, datetime
from uuid import UUID

import pytest

from finanzas.application.accounts import AccountService
from finanzas.application.categories import CategoryService
from finanzas.application.transactions import TransactionService
from finanzas.domain.errors import (
    AccountArchivedError,
    AlreadyVoidedError,
    FutureDateError,
    InvalidAmountError,
    NotFoundError,
    NotVoidableError,
)
from finanzas.domain.money import Money
from finanzas.domain.transactions import Transaction, TransactionKind
from finanzas.domain.users import User
from finanzas.infrastructure.seed import system_category_id
from tests.fakes import FakeClock, FakeUnitOfWork

# 2026-12-03 03:00 UTC is still 2026-12-02 in Bogotá, but already 2026-12-03 in Tokyo.
NOW = datetime(2026, 12, 3, 3, 0, tzinfo=UTC)
FOOD = system_category_id("Alimentación", "expense")
SALARY = system_category_id("Salario", "income")


def user(email: str, timezone: str = "America/Bogota", n: int = 1) -> User:
    return User(
        id=UUID(f"0193a000-0000-7000-8000-00000000000{n}"),
        email=email,
        password_hash="x",
        timezone=timezone,
        created_at=NOW,
    )


ANA = user("ana@example.com")
BETO = user("beto@example.com", n=2)


@pytest.fixture
def uow() -> FakeUnitOfWork:
    return FakeUnitOfWork()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(NOW)


@pytest.fixture
def service(uow: FakeUnitOfWork, clock: FakeClock) -> TransactionService:
    return TransactionService(uow=uow, clock=clock)


@pytest.fixture
def accounts(uow: FakeUnitOfWork, clock: FakeClock) -> AccountService:
    return AccountService(uow=uow, clock=clock)


@pytest.fixture
def account_id(accounts: AccountService) -> UUID:
    view = accounts.create(
        ANA.id, name="Efectivo", type="cash", currency="COP", initial_balance="100000"
    )
    return view.account.id


class TestRecord:
    def test_expense_and_income_update_balance(
        self, service: TransactionService, accounts: AccountService, account_id: UUID
    ) -> None:
        expense = service.record(
            ANA, account_id=account_id, kind="expense", amount="30000", category_id=FOOD
        )
        service.record(
            ANA, account_id=account_id, kind="income", amount="10000", category_id=SALARY
        )
        assert expense.transaction.signed_amount == Money.of("-30000", "COP")
        assert expense.category is not None
        assert expense.category.name == "Alimentación"
        assert not expense.is_voided
        assert accounts.get(ANA.id, account_id).balance == Money.of("80000", "COP")

    def test_date_defaults_to_today_in_user_timezone(
        self, service: TransactionService, account_id: UUID
    ) -> None:
        view = service.record(
            ANA, account_id=account_id, kind="expense", amount="1", description="x"
        )
        assert view.transaction.transaction_date == date(2026, 12, 2)

    def test_future_date_uses_user_timezone(
        self, service: TransactionService, accounts: AccountService, account_id: UUID
    ) -> None:
        with pytest.raises(FutureDateError):
            service.record(
                ANA,
                account_id=account_id,
                kind="expense",
                amount="1",
                description="x",
                transaction_date=date(2026, 12, 3),
            )
        tokyo = user("ken@example.com", "Asia/Tokyo", n=3)
        tokyo_account = accounts.create(tokyo.id, name="Caja", type="cash", currency="JPY")
        view = service.record(
            tokyo,
            account_id=tokyo_account.account.id,
            kind="expense",
            amount="500",
            description="x",
            transaction_date=date(2026, 12, 3),
        )
        assert view.transaction.transaction_date == date(2026, 12, 3)

    def test_respects_account_currency_decimals(
        self, service: TransactionService, account_id: UUID
    ) -> None:
        with pytest.raises(InvalidAmountError):
            service.record(
                ANA, account_id=account_id, kind="expense", amount="10.001", description="x"
            )

    def test_archived_account_is_rejected(
        self, service: TransactionService, accounts: AccountService, account_id: UUID
    ) -> None:
        accounts.archive(ANA.id, account_id)
        with pytest.raises(AccountArchivedError):
            service.record(ANA, account_id=account_id, kind="expense", amount="1", description="x")

    def test_other_users_account_is_not_found(
        self, service: TransactionService, account_id: UUID
    ) -> None:
        with pytest.raises(NotFoundError) as exc:
            service.record(BETO, account_id=account_id, kind="expense", amount="1", description="x")
        assert exc.value.field == "account_id"

    def test_other_users_category_is_not_found(
        self, service: TransactionService, uow: FakeUnitOfWork, account_id: UUID
    ) -> None:
        beto_category = CategoryService(uow=uow).create(BETO.id, name="Mascotas", kind="expense")
        with pytest.raises(NotFoundError) as exc:
            service.record(
                ANA,
                account_id=account_id,
                kind="expense",
                amount="1",
                category_id=beto_category.id,
            )
        assert exc.value.field == "category_id"


class TestVoid:
    def test_void_creates_reversal_and_restores_balance(
        self,
        service: TransactionService,
        accounts: AccountService,
        account_id: UUID,
        clock: FakeClock,
    ) -> None:
        original = service.record(
            ANA, account_id=account_id, kind="expense", amount="25500", category_id=FOOD
        )
        reversal = service.void(ANA, original.transaction.id)
        assert reversal.transaction.kind is TransactionKind.REVERSAL
        assert reversal.transaction.reverses_id == original.transaction.id
        assert accounts.get(ANA.id, account_id).balance == Money.of("100000", "COP")
        voided = service.get(ANA.id, original.transaction.id)
        assert voided.is_voided
        assert voided.voided_by_id == reversal.transaction.id

    def test_double_void_is_rejected(self, service: TransactionService, account_id: UUID) -> None:
        original = service.record(
            ANA, account_id=account_id, kind="expense", amount="1", description="x"
        )
        service.void(ANA, original.transaction.id)
        with pytest.raises(AlreadyVoidedError):
            service.void(ANA, original.transaction.id)

    def test_reversal_cannot_be_voided(self, service: TransactionService, account_id: UUID) -> None:
        original = service.record(
            ANA, account_id=account_id, kind="expense", amount="1", description="x"
        )
        reversal = service.void(ANA, original.transaction.id)
        with pytest.raises(NotVoidableError):
            service.void(ANA, reversal.transaction.id)

    def test_transfer_leg_cannot_be_voided(
        self, service: TransactionService, uow: FakeUnitOfWork, account_id: UUID
    ) -> None:
        leg = Transaction(
            id=UUID("0193a000-0000-7000-8000-0000000000e1"),
            user_id=ANA.id,
            account_id=account_id,
            kind=TransactionKind.TRANSFER_OUT,
            amount=Money.of("100", "COP"),
            signed_amount=Money.of("-100", "COP"),
            transaction_date=date(2026, 12, 1),
            recorded_at=NOW,
            description=None,
            category_id=None,
            transfer_id=UUID("0193a000-0000-7000-8000-0000000000d1"),
            reverses_id=None,
        )
        uow.transactions.add(leg)
        with pytest.raises(NotVoidableError):
            service.void(ANA, leg.id)

    def test_other_users_transaction_is_not_found(
        self, service: TransactionService, account_id: UUID
    ) -> None:
        original = service.record(
            ANA, account_id=account_id, kind="expense", amount="1", description="x"
        )
        with pytest.raises(NotFoundError):
            service.void(BETO, original.transaction.id)
        with pytest.raises(NotFoundError):
            service.get(BETO.id, original.transaction.id)
