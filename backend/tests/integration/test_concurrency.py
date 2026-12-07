"""Edge case: two simultaneous records on the same account both apply (spec.md › Edge Cases).

Runs against a file-based SQLite (WAL) locally and PostgreSQL when Docker is available.
"""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Barrier
from uuid import UUID

import pytest
from sqlalchemy.orm import Session, sessionmaker

from finanzas.application.accounts import AccountService
from finanzas.application.auth import AuthService
from finanzas.application.data_policy import CURRENT_POLICY_VERSION
from finanzas.application.transactions import TransactionService
from finanzas.domain.money import Money
from finanzas.domain.users import User
from finanzas.infrastructure.db import (
    SqlAlchemyUnitOfWork,
    create_db_engine,
    create_session_factory,
)
from finanzas.infrastructure.models import Base
from tests.conftest import create_schema
from tests.fakes import FakeClock, FakeHasher, FakeTokens

WORKERS = 8
PER_WORKER = 10


@pytest.fixture(params=["sqlite", pytest.param("postgres", marks=pytest.mark.postgres)])
def session_factory(
    request: pytest.FixtureRequest, tmp_path: Path
) -> Iterator[sessionmaker[Session]]:
    if request.param == "sqlite":
        url = f"sqlite:///{tmp_path / 'concurrency.db'}"
    else:
        url = str(request.getfixturevalue("postgres_url"))
    engine = create_db_engine(url)
    Base.metadata.drop_all(engine)
    create_schema(engine)
    yield create_session_factory(engine)
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_concurrent_records_keep_exact_balance(session_factory: sessionmaker[Session]) -> None:
    clock = FakeClock()
    uow = SqlAlchemyUnitOfWork(session_factory)
    try:
        user: User = AuthService(
            uow=uow,
            clock=clock,
            hasher=FakeHasher(),
            tokens=FakeTokens(),
            session_ttl=timedelta(days=14),
        ).register("ana@example.com", "correct horse battery", CURRENT_POLICY_VERSION)
        account_id: UUID = (
            AccountService(uow=uow, clock=clock)
            .create(user.id, name="Caja", type="cash", currency="COP", initial_balance="1000")
            .account.id
        )
    finally:
        uow.close()

    barrier = Barrier(WORKERS)

    def worker(_: int) -> None:
        barrier.wait()
        for _ in range(PER_WORKER):
            uow = SqlAlchemyUnitOfWork(session_factory)
            try:
                TransactionService(uow=uow, clock=clock).record(
                    user, account_id=account_id, kind="expense", amount="0.01", description="x"
                )
            finally:
                uow.close()

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(worker, range(WORKERS)))

    uow = SqlAlchemyUnitOfWork(session_factory)
    try:
        view = AccountService(uow=uow, clock=clock).get(user.id, account_id)
    finally:
        uow.close()
    assert view.balance == Money.of("1000", "COP") - Money.of("0.80", "COP")
