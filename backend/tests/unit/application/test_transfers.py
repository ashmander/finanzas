from datetime import UTC, date, datetime
from uuid import UUID

import pytest

from finanzas.application.accounts import AccountService
from finanzas.application.balances import BalanceService
from finanzas.application.transactions import TransactionService
from finanzas.application.transfers import TransferService
from finanzas.domain.errors import (
    AccountArchivedError,
    AlreadyVoidedError,
    CurrencyMismatchError,
    FutureDateError,
    InvalidAmountError,
    InvalidTransactionError,
    NotFoundError,
    NotVoidableError,
    SameAccountTransferError,
)
from finanzas.domain.money import Money
from finanzas.domain.transactions import TransactionKind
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
def transfers(uow: FakeUnitOfWork, clock: FakeClock) -> TransferService:
    return TransferService(uow=uow, clock=clock)


def account(
    accounts: AccountService,
    name: str,
    currency: str = "COP",
    initial: str = "0",
    owner: User = ANA,
) -> UUID:
    return accounts.create(
        owner.id, name=name, type="cash", currency=currency, initial_balance=initial
    ).account.id


@pytest.fixture
def bank(accounts: AccountService) -> UUID:
    return account(accounts, "Banco", initial="1000000")


@pytest.fixture
def cash(accounts: AccountService) -> UUID:
    return account(accounts, "Efectivo")


def balance(accounts: AccountService, account_id: UUID) -> Money:
    return accounts.get(ANA.id, account_id).balance


class TestCreate:
    def test_moves_money_atomically_with_two_legs(
        self,
        transfers: TransferService,
        accounts: AccountService,
        uow: FakeUnitOfWork,
        bank: UUID,
        cash: UUID,
    ) -> None:
        view = transfers.create(
            ANA, from_account_id=bank, to_account_id=cash, amount="200000", description="Retiro"
        )
        transfer = view.transfer
        assert (transfer.from_account_id, transfer.to_account_id) == (bank, cash)
        assert transfer.amount == Money.of("200000", "COP")
        assert transfer.transaction_date == date(2026, 12, 2)
        assert not view.is_voided
        assert balance(accounts, bank) == Money.of("800000", "COP")
        assert balance(accounts, cash) == Money.of("200000", "COP")
        legs = sorted(
            (t for t in uow.transactions.items.values() if t.transfer_id == transfer.id),
            key=lambda t: t.kind,
        )
        assert [(t.kind, str(t.signed_amount)) for t in legs] == [
            (TransactionKind.TRANSFER_IN, "200000.00"),
            (TransactionKind.TRANSFER_OUT, "-200000.00"),
        ]
        assert all(t.description == "Retiro" and t.category_id is None for t in legs)
        assert uow.commits == 3  # two accounts + one transfer

    def test_same_account_is_rejected(self, transfers: TransferService, bank: UUID) -> None:
        with pytest.raises(SameAccountTransferError) as exc:
            transfers.create(ANA, from_account_id=bank, to_account_id=bank, amount="1")
        assert exc.value.field == "to_account_id"

    def test_different_currencies_are_rejected(
        self, transfers: TransferService, accounts: AccountService, bank: UUID
    ) -> None:
        usd = account(accounts, "USD", currency="USD")
        with pytest.raises(CurrencyMismatchError) as exc:
            transfers.create(ANA, from_account_id=bank, to_account_id=usd, amount="1")
        assert exc.value.field == "to_account_id"

    @pytest.mark.parametrize("archived", ["from", "to"])
    def test_archived_accounts_are_rejected(
        self,
        transfers: TransferService,
        accounts: AccountService,
        bank: UUID,
        cash: UUID,
        archived: str,
    ) -> None:
        accounts.archive(ANA.id, bank if archived == "from" else cash)
        with pytest.raises(AccountArchivedError) as exc:
            transfers.create(ANA, from_account_id=bank, to_account_id=cash, amount="1")
        assert exc.value.field == f"{archived}_account_id"

    @pytest.mark.parametrize("amount", ["0", "-1", "1.001"])
    def test_invalid_amounts(
        self, transfers: TransferService, bank: UUID, cash: UUID, amount: str
    ) -> None:
        with pytest.raises(InvalidAmountError):
            transfers.create(ANA, from_account_id=bank, to_account_id=cash, amount=amount)

    def test_future_date(self, transfers: TransferService, bank: UUID, cash: UUID) -> None:
        with pytest.raises(FutureDateError):
            transfers.create(
                ANA,
                from_account_id=bank,
                to_account_id=cash,
                amount="1",
                transaction_date=date(2026, 12, 3),
            )

    def test_description_too_long(self, transfers: TransferService, bank: UUID, cash: UUID) -> None:
        with pytest.raises(InvalidTransactionError):
            transfers.create(
                ANA, from_account_id=bank, to_account_id=cash, amount="1", description="x" * 201
            )

    def test_other_users_accounts_are_not_found(
        self, transfers: TransferService, accounts: AccountService, bank: UUID
    ) -> None:
        theirs = account(accounts, "Ajena", owner=BETO)
        with pytest.raises(NotFoundError) as exc:
            transfers.create(ANA, from_account_id=bank, to_account_id=theirs, amount="1")
        assert exc.value.field == "to_account_id"
        with pytest.raises(NotFoundError):
            transfers.create(BETO, from_account_id=bank, to_account_id=theirs, amount="1")

    def test_excluded_from_income_and_expense_totals(
        self,
        transfers: TransferService,
        uow: FakeUnitOfWork,
        clock: FakeClock,
        bank: UUID,
        cash: UUID,
    ) -> None:
        transfers.create(ANA, from_account_id=bank, to_account_id=cash, amount="5")
        summary = BalanceService(uow=uow, clock=clock).summary(ANA.id)
        assert summary.totals_by_currency == [Money.of("1000000", "COP")]


class TestVoid:
    def test_reverses_both_legs(
        self,
        transfers: TransferService,
        accounts: AccountService,
        uow: FakeUnitOfWork,
        bank: UUID,
        cash: UUID,
    ) -> None:
        created = transfers.create(ANA, from_account_id=bank, to_account_id=cash, amount="200000")
        voided = transfers.void(ANA, created.transfer.id)
        assert voided.is_voided
        assert balance(accounts, bank) == Money.of("1000000", "COP")
        assert balance(accounts, cash) == Money.of("0", "COP")
        reversals = [
            t
            for t in uow.transactions.items.values()
            if t.kind is TransactionKind.REVERSAL and t.transfer_id == created.transfer.id
        ]
        assert len(reversals) == 2

    def test_double_void_is_rejected(
        self, transfers: TransferService, bank: UUID, cash: UUID
    ) -> None:
        created = transfers.create(ANA, from_account_id=bank, to_account_id=cash, amount="1")
        transfers.void(ANA, created.transfer.id)
        with pytest.raises(AlreadyVoidedError):
            transfers.void(ANA, created.transfer.id)

    def test_leg_cannot_be_voided_alone(
        self,
        transfers: TransferService,
        uow: FakeUnitOfWork,
        clock: FakeClock,
        bank: UUID,
        cash: UUID,
    ) -> None:
        created = transfers.create(ANA, from_account_id=bank, to_account_id=cash, amount="1")
        leg = next(t for t in uow.transactions.items.values() if t.transfer_id)
        with pytest.raises(NotVoidableError):
            TransactionService(uow=uow, clock=clock).void(ANA, leg.id)
        assert not transfers.get(ANA, created.transfer.id).is_voided

    def test_archived_account_blocks_void(
        self, transfers: TransferService, accounts: AccountService, bank: UUID, cash: UUID
    ) -> None:
        created = transfers.create(ANA, from_account_id=bank, to_account_id=cash, amount="1")
        accounts.archive(ANA.id, cash)
        with pytest.raises(AccountArchivedError):
            transfers.void(ANA, created.transfer.id)

    def test_other_users_transfer_is_not_found(
        self, transfers: TransferService, bank: UUID, cash: UUID
    ) -> None:
        created = transfers.create(ANA, from_account_id=bank, to_account_id=cash, amount="1")
        with pytest.raises(NotFoundError):
            transfers.void(BETO, created.transfer.id)
