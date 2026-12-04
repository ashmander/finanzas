"""Transactions (data-model.md › Transaction). Append-only: never updated nor deleted (FR-008).

A mistake is corrected by voiding: a `reversal` with the opposite signed amount and the same
transaction date is appended and linked to the original, which is then derived as voided.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from finanzas.domain.accounts import Account
from finanzas.domain.categories import Category
from finanzas.domain.errors import (
    AccountArchivedError,
    AlreadyVoidedError,
    CategoryKindMismatchError,
    CurrencyMismatchError,
    FutureDateError,
    InvalidAmountError,
    InvalidTransactionError,
    NotVoidableError,
    SameAccountTransferError,
)
from finanzas.domain.money import Currency, Money

DESCRIPTION_MAX_LENGTH = 200


class TransactionKind(StrEnum):
    INCOME = "income"
    EXPENSE = "expense"
    TRANSFER_IN = "transfer_in"
    TRANSFER_OUT = "transfer_out"
    REVERSAL = "reversal"


_RECORDABLE = (TransactionKind.INCOME, TransactionKind.EXPENSE)
_CREDITS = (TransactionKind.INCOME, TransactionKind.TRANSFER_IN)


def _ensure_active(account: Account, field: str = "account_id") -> None:
    if not account.is_active:
        raise AccountArchivedError(field=field)


def _normalize_description(description: str | None) -> str | None:
    if description is None:
        return None
    normalized = description.strip()
    if len(normalized) > DESCRIPTION_MAX_LENGTH:
        raise InvalidTransactionError(
            f"Description must have at most {DESCRIPTION_MAX_LENGTH} characters",
            field="description",
        )
    return normalized or None


def positive_amount(amount: str | Decimal, account: Account) -> Money:
    """Amount > 0 with no more decimals than the account currency allows (FR-006)."""
    money = Money.of(amount, account.currency)
    if not money.is_positive():
        raise InvalidAmountError("Amount must be greater than zero", field="amount")
    return money


def ensure_not_future(transaction_date: date, today: date) -> None:
    """FR-007; `today` is the current date in the user's timezone."""
    if transaction_date > today:
        raise FutureDateError(field="transaction_date")


@dataclass(frozen=True, slots=True)
class Transaction:
    id: UUID
    user_id: UUID
    account_id: UUID
    kind: TransactionKind
    amount: Money  # magnitude, > 0
    signed_amount: Money  # effect on the account balance
    transaction_date: date
    recorded_at: datetime
    description: str | None
    category_id: UUID | None
    transfer_id: UUID | None
    reverses_id: UUID | None

    @property
    def currency(self) -> Currency:
        return self.amount.currency

    @classmethod
    def record(
        cls,
        *,
        id: UUID,
        account: Account,
        kind: str,
        amount: str | Decimal,
        transaction_date: date | None,
        today: date,
        description: str | None,
        category: Category | None,
        recorded_at: datetime,
    ) -> Transaction:
        """A new income or expense (FR-005)."""
        if kind not in _RECORDABLE:
            raise InvalidTransactionError("Kind must be income or expense", field="kind")
        tx_kind = TransactionKind(kind)
        _ensure_active(account)
        money = positive_amount(amount, account)
        tx_date = transaction_date or today
        ensure_not_future(tx_date, today)
        text = _normalize_description(description)
        if category is None and text is None:
            raise InvalidTransactionError(
                "Description is required when there is no category", field="description"
            )
        if category is not None and category.kind.value != tx_kind.value:
            raise CategoryKindMismatchError(field="category_id")
        return cls(
            id=id,
            user_id=account.user_id,
            account_id=account.id,
            kind=tx_kind,
            amount=money,
            signed_amount=money if tx_kind in _CREDITS else -money,
            transaction_date=tx_date,
            recorded_at=recorded_at,
            description=text,
            category_id=category.id if category else None,
            transfer_id=None,
            reverses_id=None,
        )

    def reverse(
        self, *, id: UUID, account: Account, recorded_at: datetime, already_voided: bool
    ) -> Transaction:
        """Void this income/expense by creating its reversal (FR-008)."""
        if self.kind is TransactionKind.REVERSAL:
            raise NotVoidableError("A reversal cannot be voided")
        if self.transfer_id is not None:
            raise NotVoidableError("Void the whole transfer instead of one of its legs")
        if already_voided:
            raise AlreadyVoidedError
        _ensure_active(account)
        return self._reversal(id=id, recorded_at=recorded_at)

    def _reversal(self, *, id: UUID, recorded_at: datetime) -> Transaction:
        """Opposite entry on the same account and date; keeps the transfer link if any."""
        return Transaction(
            id=id,
            user_id=self.user_id,
            account_id=self.account_id,
            kind=TransactionKind.REVERSAL,
            amount=self.amount,
            signed_amount=-self.signed_amount,
            transaction_date=self.transaction_date,
            recorded_at=recorded_at,
            description=self.description,
            category_id=None,
            transfer_id=self.transfer_id,
            reverses_id=self.id,
        )


@dataclass(frozen=True, slots=True)
class Transfer:
    """Money moved between two own accounts of the same currency (FR-010).

    Persisted with two legs (`transfer_out` on the source, `transfer_in` on the destination)
    written in the same database transaction (research.md R4). Not an income nor an expense.
    """

    id: UUID
    user_id: UUID
    from_account_id: UUID
    to_account_id: UUID
    amount: Money
    transaction_date: date
    description: str | None
    recorded_at: datetime

    @classmethod
    def create(
        cls,
        *,
        id: UUID,
        source: Account,
        destination: Account,
        amount: str | Decimal,
        transaction_date: date | None,
        today: date,
        description: str | None,
        recorded_at: datetime,
    ) -> Transfer:
        if source.id == destination.id:
            raise SameAccountTransferError(field="to_account_id")
        _ensure_active(source, "from_account_id")
        _ensure_active(destination, "to_account_id")
        if source.currency != destination.currency:
            raise CurrencyMismatchError(
                "Transfers between different currencies are not supported",
                field="to_account_id",
            )
        money = positive_amount(amount, source)
        tx_date = transaction_date or today
        ensure_not_future(tx_date, today)
        return cls(
            id=id,
            user_id=source.user_id,
            from_account_id=source.id,
            to_account_id=destination.id,
            amount=money,
            transaction_date=tx_date,
            description=_normalize_description(description),
            recorded_at=recorded_at,
        )

    def legs(self, *, out_id: UUID, in_id: UUID) -> tuple[Transaction, Transaction]:
        """The `transfer_out` and `transfer_in` transactions of this transfer."""

        def leg(id: UUID, account_id: UUID, kind: TransactionKind, signed: Money) -> Transaction:
            return Transaction(
                id=id,
                user_id=self.user_id,
                account_id=account_id,
                kind=kind,
                amount=self.amount,
                signed_amount=signed,
                transaction_date=self.transaction_date,
                recorded_at=self.recorded_at,
                description=self.description,
                category_id=None,
                transfer_id=self.id,
                reverses_id=None,
            )

        return (
            leg(out_id, self.from_account_id, TransactionKind.TRANSFER_OUT, -self.amount),
            leg(in_id, self.to_account_id, TransactionKind.TRANSFER_IN, self.amount),
        )

    def reverse_legs(
        self,
        legs: list[Transaction],
        *,
        accounts: dict[UUID, Account],
        already_voided: bool,
        new_ids: tuple[UUID, UUID],
        recorded_at: datetime,
    ) -> list[Transaction]:
        """Void the whole transfer: one reversal per leg, written atomically."""
        if already_voided:
            raise AlreadyVoidedError
        _ensure_active(accounts[self.from_account_id], "from_account_id")
        _ensure_active(accounts[self.to_account_id], "to_account_id")
        return [
            leg._reversal(id=new_id, recorded_at=recorded_at)
            for leg, new_id in zip(legs, new_ids, strict=True)
        ]


@dataclass(frozen=True, slots=True)
class TransferView:
    transfer: Transfer
    is_voided: bool


@dataclass(frozen=True, slots=True)
class TransactionView:
    """A transaction with its category and derived void status (`is_voided`)."""

    transaction: Transaction
    category: Category | None
    voided_by_id: UUID | None

    @property
    def is_voided(self) -> bool:
        return self.voided_by_id is not None


@dataclass(frozen=True, slots=True)
class LedgerPosition:
    """Position of a transaction in an account's ledger order (keyset pagination key).

    Ledger order is (transaction_date, recorded_at, id): by transaction date, not by
    recording date (US3-AS3); ties broken deterministically.
    """

    transaction_date: date
    recorded_at: datetime
    id: UUID

    @classmethod
    def of(cls, transaction: Transaction) -> LedgerPosition:
        return cls(transaction.transaction_date, transaction.recorded_at, transaction.id)
