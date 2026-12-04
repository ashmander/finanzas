"""Ports: interfaces the application layer depends on; infrastructure implements them."""

from __future__ import annotations

from collections.abc import Collection
from datetime import date, datetime
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from finanzas.domain.accounts import Account, AccountStatus, LedgerTotals
from finanzas.domain.categories import Category, CategoryKind
from finanzas.domain.transactions import LedgerPosition, Transaction, Transfer
from finanzas.domain.users import Session, User


class Clock(Protocol):
    def now(self) -> datetime:
        """Current time, timezone-aware in UTC."""
        ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool: ...


class TokenService(Protocol):
    def new_token(self) -> str: ...

    def hash_token(self, token: str) -> str: ...


class UserRepository(Protocol):
    def add(self, user: User) -> None: ...

    def get(self, user_id: UUID) -> User | None: ...

    def get_by_email(self, email: str) -> User | None: ...


class SessionRepository(Protocol):
    def add(self, session: Session) -> None: ...

    def get_by_token_hash(self, token_hash: str) -> Session | None: ...

    def update_expiry(self, session_id: UUID, expires_at: datetime) -> None: ...

    def delete(self, session_id: UUID) -> None: ...


class AccountRepository(Protocol):
    """Every lookup is scoped by owner: another user's account is simply not found (FR-015)."""

    def add(self, account: Account) -> None:
        """Raises DuplicateAccountNameError if the DB rejects a concurrent duplicate."""
        ...

    def update(self, account: Account) -> None: ...

    def get(self, user_id: UUID, account_id: UUID) -> Account | None: ...

    def list_for_user(self, user_id: UUID, statuses: Collection[AccountStatus]) -> list[Account]:
        """Accounts ordered by creation."""
        ...

    def find_active_by_name(self, user_id: UUID, name: str) -> Account | None:
        """Active account whose name matches case-insensitively (FR-002)."""
        ...

    def has_transactions(self, account_id: UUID) -> bool: ...

    def ledger_totals(self, account_ids: Collection[UUID]) -> dict[UUID, LedgerTotals]:
        """Σ signed amounts and count of transactions per account (missing → zero)."""
        ...


class CategoryRepository(Protocol):
    """Visible categories are the system ones plus the user's own (FR-009, FR-015)."""

    def add(self, category: Category) -> None:
        """Raises DuplicateCategoryError if the DB rejects a concurrent duplicate."""
        ...

    def list_visible(self, user_id: UUID, kind: CategoryKind | None) -> list[Category]: ...

    def get_visible(self, user_id: UUID, category_id: UUID) -> Category | None: ...

    def find_visible_by_name(
        self, user_id: UUID, kind: CategoryKind, name: str
    ) -> Category | None: ...


class TransactionRepository(Protocol):
    """Append-only (FR-008): there is deliberately no update or delete."""

    def add(self, transaction: Transaction) -> None:
        """Raises AlreadyVoidedError if another reversal of the same original exists."""
        ...

    def get(self, user_id: UUID, transaction_id: UUID) -> Transaction | None: ...

    def voided_by(self, transaction_ids: Collection[UUID]) -> dict[UUID, UUID]:
        """Map original id → id of the reversal that voided it, for the given ids."""
        ...

    def balance_as_of(self, user_id: UUID, account_id: UUID, as_of: date) -> int:
        """Σ signed amounts (minor units) of the account with transaction_date ≤ as_of."""
        ...

    def ledger(
        self,
        user_id: UUID,
        account_id: UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        before: LedgerPosition | None,
        limit: int,
    ) -> list[tuple[Transaction, int]]:
        """Newest first, with the running Σ signed amounts (minor units) after each one.

        The running sum covers the whole account history, so it is right even when the page
        is filtered by date or starts after a cursor (`before`, exclusive).
        """
        ...


class TransferRepository(Protocol):
    def add(self, transfer: Transfer) -> None: ...

    def get(self, user_id: UUID, transfer_id: UUID) -> Transfer | None: ...

    def legs(self, user_id: UUID, transfer_id: UUID) -> list[Transaction]:
        """The transfer_out and transfer_in legs (not their reversals), out first."""
        ...


class UnitOfWork(Protocol):
    @property
    def users(self) -> UserRepository: ...

    @property
    def accounts(self) -> AccountRepository: ...

    @property
    def categories(self) -> CategoryRepository: ...

    @property
    def transactions(self) -> TransactionRepository: ...

    @property
    def transfers(self) -> TransferRepository: ...

    @property
    def sessions(self) -> SessionRepository: ...

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...
