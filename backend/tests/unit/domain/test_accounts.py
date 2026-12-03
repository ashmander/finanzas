from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import pytest

from finanzas.domain.accounts import Account, AccountStatus, AccountType, normalize_account_name
from finanzas.domain.errors import (
    CurrencyLockedError,
    InvalidAccountError,
    InvalidAmountError,
    UnsupportedCurrencyError,
)
from finanzas.domain.money import Currency, Money

NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
USER_ID = UUID("0193a000-0000-7000-8000-000000000001")
ACCOUNT_ID = UUID("0193a000-0000-7000-8000-0000000000a1")


def make(
    name: str = "Efectivo",
    type_: str = "cash",
    currency: str = "COP",
    initial_balance: str | None = None,
) -> Account:
    return Account.create(
        id=ACCOUNT_ID,
        user_id=USER_ID,
        name=name,
        type=type_,
        currency=currency,
        initial_balance=initial_balance,
        created_at=NOW,
    )


class TestName:
    def test_trims_whitespace(self) -> None:
        assert normalize_account_name("  Bancolombia Ahorros  ") == "Bancolombia Ahorros"

    @pytest.mark.parametrize("name", ["", "   ", "x" * 61])
    def test_rejects_empty_or_too_long(self, name: str) -> None:
        with pytest.raises(InvalidAccountError) as exc:
            normalize_account_name(name)
        assert exc.value.field == "name"

    def test_accepts_60_chars(self) -> None:
        assert normalize_account_name("x" * 60) == "x" * 60

    def test_same_name_is_case_insensitive(self) -> None:
        account = make(name="Bancolombia Ahorros")
        assert account.has_name("bancolombia ahorros")
        assert account.has_name("  BANCOLOMBIA AHORROS ")
        assert not account.has_name("Bancolombia")

    def test_same_name_handles_non_ascii(self) -> None:
        assert make(name="Billetera Ñequi").has_name("billetera ñequi")


class TestCreate:
    def test_creates_active_account(self) -> None:
        account = make(name=" Efectivo ", initial_balance="50000")
        assert account.name == "Efectivo"
        assert account.type is AccountType.CASH
        assert account.currency == Currency.of("COP")
        assert account.initial_balance == Money.of("50000.00", "COP")
        assert account.status is AccountStatus.ACTIVE
        assert account.is_active

    def test_initial_balance_defaults_to_zero(self) -> None:
        assert make().initial_balance == Money.zero("COP")

    def test_initial_balance_may_be_negative(self) -> None:
        account = make(type_="credit_card", initial_balance="-150000.50")
        assert account.initial_balance.amount == Decimal("-150000.50")

    @pytest.mark.parametrize("type_", ["", "loan", "SAVINGS"])
    def test_rejects_unknown_type(self, type_: str) -> None:
        with pytest.raises(InvalidAccountError) as exc:
            make(type_=type_)
        assert exc.value.field == "type"

    def test_rejects_unsupported_currency(self) -> None:
        with pytest.raises(UnsupportedCurrencyError):
            make(currency="XXX")

    def test_rejects_excess_decimals(self) -> None:
        with pytest.raises(InvalidAmountError):
            make(initial_balance="10.001")

    def test_rejects_decimals_for_zero_exponent_currency(self) -> None:
        with pytest.raises(InvalidAmountError):
            make(currency="JPY", initial_balance="10.5")


class TestTransitions:
    def test_archive_and_unarchive(self) -> None:
        account = make()
        archived = account.archived()
        assert archived.status is AccountStatus.ARCHIVED
        assert not archived.is_active
        assert archived.unarchived().status is AccountStatus.ACTIVE
        assert account.is_active  # immutable

    def test_archive_is_idempotent(self) -> None:
        archived = make().archived()
        assert archived.archived() == archived
        assert make().unarchived() == make()


class TestEdit:
    def test_rename_and_retype(self) -> None:
        account = make().renamed("  Caja menor ").retyped("other")
        assert account.name == "Caja menor"
        assert account.type is AccountType.OTHER

    def test_rename_validates(self) -> None:
        with pytest.raises(InvalidAccountError):
            make().renamed(" ")

    def test_change_currency_without_transactions(self) -> None:
        account = make(initial_balance="100.50").with_currency("USD", has_transactions=False)
        assert account.currency == Currency.of("USD")
        assert account.initial_balance == Money.of("100.50", "USD")

    def test_change_currency_with_transactions_is_locked(self) -> None:
        with pytest.raises(CurrencyLockedError) as exc:
            make().with_currency("USD", has_transactions=True)
        assert exc.value.field == "currency"

    def test_same_currency_is_not_a_change(self) -> None:
        account = make()
        assert account.with_currency("COP", has_transactions=True) == account

    def test_change_currency_rejects_incompatible_initial_balance(self) -> None:
        with pytest.raises(InvalidAmountError):
            make(initial_balance="10.50").with_currency("JPY", has_transactions=False)
