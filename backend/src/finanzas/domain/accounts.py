"""Accounts (data-model.md › Account).

An account's balance is never stored: it is derived as initial balance + Σ signed amounts
of its transactions (FR-011, research.md R2). Accounts are never deleted, only archived.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from finanzas.domain.errors import (
    AmountOutOfRangeError,
    CurrencyLockedError,
    InvalidAccountError,
    InvalidAmountError,
)
from finanzas.domain.money import Currency, Money

NAME_MAX_LENGTH = 60


class AccountType(StrEnum):
    SAVINGS = "savings"
    CHECKING = "checking"
    CASH = "cash"
    CREDIT_CARD = "credit_card"
    DIGITAL_WALLET = "digital_wallet"
    OTHER = "other"

    @classmethod
    def parse(cls, value: str | AccountType) -> AccountType:
        try:
            return cls(value)
        except ValueError:
            raise InvalidAccountError("Unknown account type", field="type") from None


class AccountStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


def normalize_account_name(name: str) -> str:
    """Account.name: trimmed, 1–60 characters."""
    normalized = name.strip()
    if not 1 <= len(normalized) <= NAME_MAX_LENGTH:
        raise InvalidAccountError(
            f"Name must have between 1 and {NAME_MAX_LENGTH} characters", field="name"
        )
    return normalized


def name_key(name: str) -> str:
    """Comparison key for FR-002 (unique active name per user, case-insensitive)."""
    return name.strip().casefold()


@contextmanager
def _field_alias(field: str) -> Iterator[None]:
    """Report Money validation errors against the account field that holds the amount."""
    try:
        yield
    except (InvalidAmountError, AmountOutOfRangeError) as exc:
        exc.field = field
        raise


@dataclass(frozen=True, slots=True)
class Account:
    id: UUID
    user_id: UUID
    name: str
    type: AccountType
    currency: Currency
    initial_balance: Money
    status: AccountStatus
    created_at: datetime

    @classmethod
    def create(
        cls,
        *,
        id: UUID,
        user_id: UUID,
        name: str,
        type: str | AccountType,
        currency: str,
        initial_balance: str | Decimal | None,
        created_at: datetime,
    ) -> Account:
        cur = Currency.of(currency)
        with _field_alias("initial_balance"):
            balance = Money.of(initial_balance if initial_balance is not None else 0, cur)
        return cls(
            id=id,
            user_id=user_id,
            name=normalize_account_name(name),
            type=AccountType.parse(type),
            currency=cur,
            initial_balance=balance,
            status=AccountStatus.ACTIVE,
            created_at=created_at,
        )

    @property
    def is_active(self) -> bool:
        return self.status is AccountStatus.ACTIVE

    def has_name(self, name: str) -> bool:
        return name_key(self.name) == name_key(name)

    def renamed(self, name: str) -> Account:
        return replace(self, name=normalize_account_name(name))

    def retyped(self, type: str | AccountType) -> Account:
        return replace(self, type=AccountType.parse(type))

    def with_currency(self, currency: str, *, has_transactions: bool) -> Account:
        """FR-003: currency is immutable once the account has transactions."""
        new_currency = Currency.of(currency)
        if new_currency == self.currency:
            return self
        if has_transactions:
            raise CurrencyLockedError(field="currency")
        with _field_alias("initial_balance"):
            initial_balance = Money.of(self.initial_balance.amount, new_currency)
        return replace(self, currency=new_currency, initial_balance=initial_balance)

    def archived(self) -> Account:
        return replace(self, status=AccountStatus.ARCHIVED)

    def unarchived(self) -> Account:
        return replace(self, status=AccountStatus.ACTIVE)


@dataclass(frozen=True, slots=True)
class LedgerTotals:
    """Aggregate of an account's transactions, in the account's minor units."""

    signed_sum_minor: int = 0
    count: int = 0


@dataclass(frozen=True, slots=True)
class AccountView:
    """An account with its derived balance (FR-011)."""

    account: Account
    balance: Money
    has_transactions: bool

    @classmethod
    def of(cls, account: Account, totals: LedgerTotals) -> AccountView:
        movements = Money.from_minor(totals.signed_sum_minor, account.currency)
        return cls(
            account=account,
            balance=account.initial_balance + movements,
            has_transactions=totals.count > 0,
        )
