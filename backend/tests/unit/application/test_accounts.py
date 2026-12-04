from uuid import UUID

import pytest

from finanzas.application.accounts import AccountService, StatusFilter
from finanzas.domain.accounts import AccountStatus, AccountType
from finanzas.domain.errors import (
    CurrencyLockedError,
    DuplicateAccountNameError,
    InvalidAccountError,
    NotFoundError,
)
from finanzas.domain.money import Money
from tests.fakes import FakeClock, FakeUnitOfWork

ANA = UUID("0193a000-0000-7000-8000-000000000001")
BETO = UUID("0193a000-0000-7000-8000-000000000002")


@pytest.fixture
def uow() -> FakeUnitOfWork:
    return FakeUnitOfWork()


@pytest.fixture
def service(uow: FakeUnitOfWork) -> AccountService:
    return AccountService(uow=uow, clock=FakeClock())


class TestCreate:
    def test_creates_with_initial_balance(
        self, service: AccountService, uow: FakeUnitOfWork
    ) -> None:
        view = service.create(
            ANA,
            name="Bancolombia Ahorros",
            type="savings",
            currency="COP",
            initial_balance="1200000",
        )
        assert view.account.name == "Bancolombia Ahorros"
        assert view.account.type is AccountType.SAVINGS
        assert view.account.user_id == ANA
        assert view.balance == Money.of("1200000", "COP")
        assert not view.has_transactions
        assert uow.accounts.items[view.account.id] == view.account
        assert uow.commits == 1

    def test_initial_balance_defaults_to_zero(self, service: AccountService) -> None:
        view = service.create(ANA, name="Efectivo", type="cash", currency="COP")
        assert view.balance == Money.zero("COP")

    def test_duplicate_active_name_is_case_insensitive(self, service: AccountService) -> None:
        service.create(ANA, name="Bancolombia Ahorros", type="savings", currency="COP")
        with pytest.raises(DuplicateAccountNameError) as exc:
            service.create(ANA, name=" bancolombia AHORROS ", type="savings", currency="COP")
        assert exc.value.field == "name"

    def test_same_name_allowed_for_other_user(self, service: AccountService) -> None:
        service.create(ANA, name="Efectivo", type="cash", currency="COP")
        service.create(BETO, name="Efectivo", type="cash", currency="COP")

    def test_same_name_allowed_when_other_is_archived(self, service: AccountService) -> None:
        old = service.create(ANA, name="Efectivo", type="cash", currency="COP")
        service.archive(ANA, old.account.id)
        service.create(ANA, name="Efectivo", type="cash", currency="COP")

    def test_invalid_name_is_rejected(self, service: AccountService) -> None:
        with pytest.raises(InvalidAccountError):
            service.create(ANA, name="  ", type="cash", currency="COP")


class TestRead:
    def test_get_includes_balance_from_ledger(
        self, service: AccountService, uow: FakeUnitOfWork
    ) -> None:
        view = service.create(
            ANA, name="Efectivo", type="cash", currency="COP", initial_balance="100"
        )
        uow.accounts.ledger[view.account.id] = [-2550, 1000]  # minor units
        fetched = service.get(ANA, view.account.id)
        assert fetched.balance == Money.of("84.50", "COP")
        assert fetched.has_transactions

    def test_get_other_users_account_is_not_found(self, service: AccountService) -> None:
        view = service.create(ANA, name="Efectivo", type="cash", currency="COP")
        with pytest.raises(NotFoundError):
            service.get(BETO, view.account.id)

    def test_list_filters_by_status(self, service: AccountService) -> None:
        a = service.create(ANA, name="A", type="cash", currency="COP")
        b = service.create(ANA, name="B", type="cash", currency="USD")
        service.create(BETO, name="C", type="cash", currency="COP")
        service.archive(ANA, b.account.id)

        def names(status: StatusFilter) -> list[str]:
            return [v.account.name for v in service.list_accounts(ANA, status)]

        assert names("active") == ["A"]
        assert names("archived") == ["B"]
        assert names("all") == ["A", "B"]
        assert service.list_accounts(ANA, "active")[0].account.id == a.account.id


class TestUpdate:
    def test_rename_and_retype(self, service: AccountService) -> None:
        view = service.create(ANA, name="Efectivo", type="cash", currency="COP")
        updated = service.update(ANA, view.account.id, name="Caja", type="other")
        assert (updated.account.name, updated.account.type) == ("Caja", AccountType.OTHER)

    def test_rename_to_duplicate_is_conflict(self, service: AccountService) -> None:
        service.create(ANA, name="Efectivo", type="cash", currency="COP")
        view = service.create(ANA, name="Caja", type="cash", currency="COP")
        with pytest.raises(DuplicateAccountNameError):
            service.update(ANA, view.account.id, name="EFECTIVO")

    def test_rename_keeping_own_name_with_other_case(self, service: AccountService) -> None:
        view = service.create(ANA, name="Efectivo", type="cash", currency="COP")
        assert service.update(ANA, view.account.id, name="EFECTIVO").account.name == "EFECTIVO"

    def test_change_currency_without_transactions(self, service: AccountService) -> None:
        view = service.create(ANA, name="Efectivo", type="cash", currency="COP")
        assert service.update(ANA, view.account.id, currency="USD").balance == Money.zero("USD")

    def test_change_currency_with_transactions_is_locked(
        self, service: AccountService, uow: FakeUnitOfWork
    ) -> None:
        view = service.create(ANA, name="Efectivo", type="cash", currency="COP")
        uow.accounts.ledger[view.account.id] = [-100]
        with pytest.raises(CurrencyLockedError):
            service.update(ANA, view.account.id, currency="USD")

    def test_update_other_users_account_is_not_found(self, service: AccountService) -> None:
        view = service.create(ANA, name="Efectivo", type="cash", currency="COP")
        with pytest.raises(NotFoundError):
            service.update(BETO, view.account.id, name="Mía")


class TestArchive:
    def test_archive_and_unarchive(self, service: AccountService) -> None:
        view = service.create(ANA, name="Efectivo", type="cash", currency="COP")
        assert service.archive(ANA, view.account.id).account.status is AccountStatus.ARCHIVED
        assert service.unarchive(ANA, view.account.id).account.status is AccountStatus.ACTIVE

    def test_unarchive_with_conflicting_active_name_is_conflict(
        self, service: AccountService
    ) -> None:
        old = service.create(ANA, name="Efectivo", type="cash", currency="COP")
        service.archive(ANA, old.account.id)
        service.create(ANA, name="efectivo", type="cash", currency="COP")
        with pytest.raises(DuplicateAccountNameError):
            service.unarchive(ANA, old.account.id)

    def test_archive_other_users_account_is_not_found(self, service: AccountService) -> None:
        view = service.create(ANA, name="Efectivo", type="cash", currency="COP")
        with pytest.raises(NotFoundError):
            service.archive(BETO, view.account.id)
