"""Shared fixtures.

Integration tests run against in-memory SQLite by default. Tests that request
`postgres_url` (or are marked `postgres`) use a PostgreSQL container via Testcontainers and
are skipped locally when Docker is not available; CI always runs them.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, insert

from finanzas.config import Settings
from finanzas.infrastructure.models import Base, CategoryModel
from finanzas.infrastructure.seed import system_category_rows
from finanzas.main import create_app
from tests.fakes import FakeClock


def create_schema(engine: Engine) -> None:
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(insert(CategoryModel), system_category_rows())


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def settings() -> Settings:
    return Settings(
        env="test",
        database_url="sqlite://",
        cors_origins=["http://localhost:5173"],
        cookie_secure=False,
        log_level="WARNING",
    )


@pytest.fixture
def app(settings: Settings, clock: FakeClock) -> Iterator[FastAPI]:
    application = create_app(settings, clock=clock)
    create_schema(application.state.engine)
    yield application
    application.state.engine.dispose()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def _docker_available() -> bool:
    try:
        import docker  # type: ignore[import-untyped]

        client = docker.from_env()
        try:
            client.ping()
        finally:
            client.close()
    except Exception:
        return False
    return True


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    if not _docker_available():
        pytest.skip("Docker not available: PostgreSQL tests run in CI")
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer("postgres:17-alpine", driver="psycopg") as pg:
        yield pg.get_connection_url()
