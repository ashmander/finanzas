"""SQLAlchemy implementations of the repository ports.

Every query that returns user data MUST be scoped by the owner's `user_id` (FR-015).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session as DbSession

from finanzas.domain.users import Session, User
from finanzas.infrastructure.models import SessionModel, UserModel


class SqlUserRepository:
    def __init__(self, db: DbSession) -> None:
        self._db = db

    def add(self, user: User) -> None:
        self._db.add(
            UserModel(
                id=user.id,
                email=user.email,
                password_hash=user.password_hash,
                timezone=user.timezone,
                created_at=user.created_at,
            )
        )
        self._db.flush()

    def get(self, user_id: UUID) -> User | None:
        row = self._db.get(UserModel, user_id)
        return _to_user(row) if row else None

    def get_by_email(self, email: str) -> User | None:
        row = self._db.scalars(select(UserModel).where(UserModel.email == email)).one_or_none()
        return _to_user(row) if row else None


class SqlSessionRepository:
    def __init__(self, db: DbSession) -> None:
        self._db = db

    def add(self, session: Session) -> None:
        self._db.add(
            SessionModel(
                id=session.id,
                user_id=session.user_id,
                token_hash=session.token_hash,
                csrf_token=session.csrf_token,
                expires_at=session.expires_at,
                created_at=session.created_at,
            )
        )
        self._db.flush()

    def get_by_token_hash(self, token_hash: str) -> Session | None:
        row = self._db.scalars(
            select(SessionModel).where(SessionModel.token_hash == token_hash)
        ).one_or_none()
        return _to_session(row) if row else None

    def update_expiry(self, session_id: UUID, expires_at: datetime) -> None:
        self._db.execute(
            update(SessionModel).where(SessionModel.id == session_id).values(expires_at=expires_at)
        )

    def delete(self, session_id: UUID) -> None:
        self._db.execute(delete(SessionModel).where(SessionModel.id == session_id))


def _to_user(row: UserModel) -> User:
    return User(
        id=row.id,
        email=row.email,
        password_hash=row.password_hash,
        timezone=row.timezone,
        created_at=row.created_at,
    )


def _to_session(row: SessionModel) -> Session:
    return Session(
        id=row.id,
        user_id=row.user_id,
        token_hash=row.token_hash,
        csrf_token=row.csrf_token,
        expires_at=row.expires_at,
        created_at=row.created_at,
    )
