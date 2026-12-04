"""Daily voice-note quota storage (data-model.md › voice_note_usage)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from sqlalchemy import Engine, create_engine, insert
from sqlalchemy.exc import IntegrityError

from finanzas.infrastructure.db import (
    SqlAlchemyUnitOfWork,
    create_db_engine,
    create_session_factory,
)
from finanzas.infrastructure.models import Base, UserModel, VoiceNoteUsageModel

ANA = UUID("0193a000-0000-7000-8000-000000000001")
BETO = UUID("0193a000-0000-7000-8000-000000000002")
DAY = date(2026, 12, 2)


def _seed_users(engine: Engine) -> None:
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        for user_id, email in ((ANA, "ana@example.com"), (BETO, "beto@example.com")):
            conn.execute(
                insert(UserModel).values(
                    id=user_id,
                    email=email,
                    password_hash="x",
                    timezone="America/Bogota",
                    created_at=datetime(2026, 12, 1, tzinfo=UTC),
                )
            )


@pytest.fixture(params=["sqlite", pytest.param("postgres", marks=pytest.mark.postgres)])
def engine(request: pytest.FixtureRequest) -> Iterator[Engine]:
    if request.param == "sqlite":
        eng = create_db_engine("sqlite://")
    else:
        url: str = request.getfixturevalue("postgres_url")
        eng = create_engine(url)
        Base.metadata.drop_all(eng)
    _seed_users(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


def _uow(engine: Engine) -> SqlAlchemyUnitOfWork:
    return SqlAlchemyUnitOfWork(create_session_factory(engine))


def test_count_is_zero_without_a_row(engine: Engine) -> None:
    uow = _uow(engine)
    with uow:
        assert uow.voice_usage.count(ANA, DAY) == 0
    uow.close()


def test_increment_upserts_per_user_and_day(engine: Engine) -> None:
    uow = _uow(engine)
    with uow:
        uow.voice_usage.increment(ANA, DAY)
        uow.voice_usage.increment(ANA, DAY)
        uow.voice_usage.increment(ANA, date(2026, 12, 3))
        uow.voice_usage.increment(BETO, DAY)
        uow.commit()
    uow.close()

    uow = _uow(engine)
    with uow:
        assert uow.voice_usage.count(ANA, DAY) == 2
        assert uow.voice_usage.count(ANA, date(2026, 12, 3)) == 1
        assert uow.voice_usage.count(BETO, DAY) == 1
    uow.close()


def test_negative_count_is_rejected_by_the_database(engine: Engine) -> None:
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(insert(VoiceNoteUsageModel).values(user_id=ANA, usage_date=DAY, count=-1))
