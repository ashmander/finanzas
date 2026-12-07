"""Engine, session factory and SQLAlchemy Unit of Work."""

from __future__ import annotations

from types import TracebackType
from typing import Any, Self

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from finanzas.infrastructure.repositories import (
    SqlAccountRepository,
    SqlCategoryRepository,
    SqlDataConsentRepository,
    SqlSessionRepository,
    SqlTransactionRepository,
    SqlTransferRepository,
    SqlUserRepository,
    SqlVoiceUsageRepository,
)


def create_db_engine(url: str) -> Engine:
    # hide_parameters: SQL errors must not carry emails, hashes or amounts into the logs
    # (constitution V); tracebacks keep the statement but not its values.
    if url.startswith("sqlite"):
        in_memory = url in {"sqlite://", "sqlite:///:memory:"}
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False},
            # One shared connection keeps an in-memory DB alive across threads (tests).
            poolclass=StaticPool if in_memory else None,
            hide_parameters=True,
        )
        event.listen(engine, "connect", _sqlite_pragmas)
        return engine
    # Serverless Postgres (Neon) closes idle connections after ~5 min: ping before use and
    # recycle before that (spec 004 research R5).
    return create_engine(url, pool_pre_ping=True, pool_recycle=300, hide_parameters=True)


def _sqlite_pragmas(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


class SqlAlchemyUnitOfWork:
    """One database session per unit of work (one per HTTP request).

    Re-entrant: `with uow:` may be used by several use cases within the same request.
    Uncommitted changes are rolled back on exit.
    """

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session = session_factory()
        self.users = SqlUserRepository(self._session)
        self.sessions = SqlSessionRepository(self._session)
        self.accounts = SqlAccountRepository(self._session)
        self.categories = SqlCategoryRepository(self._session)
        self.transactions = SqlTransactionRepository(self._session)
        self.transfers = SqlTransferRepository(self._session)
        self.voice_usage = SqlVoiceUsageRepository(self._session)
        self.consents = SqlDataConsentRepository(self._session)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._session.rollback()

    def commit(self) -> None:
        self._session.commit()

    def rollback(self) -> None:
        self._session.rollback()

    def close(self) -> None:
        self._session.close()
