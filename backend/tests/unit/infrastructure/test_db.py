"""Engine options for the serverless Postgres in production (spec 004 research R5)."""

from finanzas.infrastructure.db import create_db_engine


def test_postgres_engine_pings_and_recycles_connections() -> None:
    # No connection is opened: create_engine is lazy.
    engine = create_db_engine("postgresql+psycopg://u:p@localhost:5432/finanzas")

    assert engine.pool._pre_ping is True
    assert engine.pool._recycle == 300
    engine.dispose()


def test_sqlite_engine_keeps_default_recycle() -> None:
    engine = create_db_engine("sqlite://")

    assert engine.pool._recycle == -1
    engine.dispose()
