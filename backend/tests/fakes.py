"""In-memory test doubles for domain ports (used by unit tests of application services)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from types import TracebackType
from uuid import UUID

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


class FakeUnitOfWork:
    def __init__(self) -> None:
        self.users = InMemoryUsers()
        self.sessions = InMemorySessions()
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
