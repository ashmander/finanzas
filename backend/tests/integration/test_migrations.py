"""The Alembic migrations must build the same schema as the ORM models and seed FR-009."""

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, func, select, text

from finanzas.infrastructure.models import Base, CategoryModel
from finanzas.infrastructure.seed import system_category_rows

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _alembic_config(url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False
    return config


def _check_migrations(url: str) -> None:
    config = _alembic_config(url)
    command.upgrade(config, "head")

    engine = create_engine(url)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        # Expression indexes cannot be reflected/compared on SQLite; everything else must match.
        assert diff == [], diff
        count = conn.scalar(select(func.count()).select_from(CategoryModel))
        assert count == len(system_category_rows())
    engine.dispose()

    command.downgrade(config, "base")


EXPRESSION_INDEXES = {"uq_accounts_user_active_name", "uq_categories_user_kind_name"}


@pytest.mark.filterwarnings("ignore:.*expression-based index")
def test_sqlite_migrations_match_models(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'migrations.db'}"
    _check_migrations(url)


@pytest.mark.filterwarnings("ignore:.*expression-based index")
def test_sqlite_migration_creates_expression_indexes(tmp_path: Path) -> None:
    """compare_metadata cannot see expression indexes on SQLite, so check them explicitly."""
    url = f"sqlite:///{tmp_path / 'indexes.db'}"
    command.upgrade(_alembic_config(url), "head")
    engine = create_engine(url)
    with engine.connect() as conn:
        names = set(conn.scalars(text("SELECT name FROM sqlite_master WHERE type = 'index'")).all())
    engine.dispose()
    assert names >= EXPRESSION_INDEXES


@pytest.mark.postgres
def test_postgres_migrations_match_models(postgres_url: str) -> None:
    _check_migrations(postgres_url)
