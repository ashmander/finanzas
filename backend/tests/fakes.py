"""In-memory test doubles for domain ports (used by unit tests of application services)."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from types import TracebackType
from uuid import UUID

from finanzas.domain.accounts import Account, AccountStatus, LedgerTotals
from finanzas.domain.users import Session, User


class FakeClock:
    def __init__(self, now: datetime | None = None) -> None:
        self._now = now or datetime(2026, 12, 2, 15, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta

    def set(self, now: datetime) -> None:
        self._now = now


class FakeHasher:
    def hash(self, password: str) -> str:
        return f"hashed::{password}"

    def verify(self, password_hash: str, password: str) -> bool:
        return password_hash == f"hashed::{password}"


class FakeTokens:
    def __init__(self) -> None:
        self._counter = 0

    def new_token(self) -> str:
        self._counter += 1
        return f"token-{self._counter}"

    def hash_token(self, token: str) -> str:
        return f"sha::{token}"


@dataclass
class InMemoryUsers:
    items: dict[UUID, User] = field(default_factory=dict)

    def add(self, user: User) -> None:
        self.items[user.id] = user

    def get(self, user_id: UUID) -> User | None:
        return self.items.get(user_id)

    def get_by_email(self, email: str) -> User | None:
        return next((u for u in self.items.values() if u.email == email), None)


@dataclass
class InMemorySessions:
    items: dict[UUID, Session] = field(default_factory=dict)

    def add(self, session: Session) -> None:
        self.items[session.id] = session

    def get_by_token_hash(self, token_hash: str) -> Session | None:
        return next((s for s in self.items.values() if s.token_hash == token_hash), None)

    def update_expiry(self, session_id: UUID, expires_at: datetime) -> None:
        self.items[session_id] = replace(self.items[session_id], expires_at=expires_at)

    def delete(self, session_id: UUID) -> None:
        self.items.pop(session_id, None)


@dataclass
class InMemoryAccounts:
    items: dict[UUID, Account] = field(default_factory=dict)
    # Signed transaction amounts (minor units) per account, set by tests.
    ledger: dict[UUID, list[int]] = field(default_factory=dict)

    def add(self, account: Account) -> None:
        self.items[account.id] = account

    def update(self, account: Account) -> None:
        self.items[account.id] = account

    def get(self, user_id: UUID, account_id: UUID) -> Account | None:
        account = self.items.get(account_id)
        return account if account and account.user_id == user_id else None

    def list_for_user(self, user_id: UUID, statuses: Collection[AccountStatus]) -> list[Account]:
        return sorted(
            (a for a in self.items.values() if a.user_id == user_id and a.status in statuses),
            key=lambda a: (a.created_at, a.id),
        )

    def find_active_by_name(self, user_id: UUID, name: str) -> Account | None:
        return next(
            (
                a
                for a in self.items.values()
                if a.user_id == user_id and a.is_active and a.has_name(name)
            ),
            None,
        )

    def has_transactions(self, account_id: UUID) -> bool:
        return bool(self.ledger.get(account_id))

    def ledger_totals(self, account_ids: Collection[UUID]) -> dict[UUID, LedgerTotals]:
        return {
            account_id: LedgerTotals(
                signed_sum_minor=sum(self.ledger.get(account_id, [])),
                count=len(self.ledger.get(account_id, [])),
            )
            for account_id in account_ids
        }


class FakeUnitOfWork:
    def __init__(self) -> None:
        self.users = InMemoryUsers()
        self.sessions = InMemorySessions()
        self.accounts = InMemoryAccounts()
        self.commits = 0

    def __enter__(self) -> FakeUnitOfWork:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        return None
