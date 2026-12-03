"""Ports: interfaces the application layer depends on; infrastructure implements them."""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from finanzas.domain.accounts import Account, AccountStatus, LedgerTotals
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


class UnitOfWork(Protocol):
    @property
    def users(self) -> UserRepository: ...

    @property
    def accounts(self) -> AccountRepository: ...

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
