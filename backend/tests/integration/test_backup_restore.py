"""Backups exist and restoring them works (constitution › Operación)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select, text

from finanzas.infrastructure.models import AccountModel, Base, TransactionModel
from finanzas.ops.backup import backup, restore
from tests.conftest import create_schema

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "backup.sh"


def seed(url: str) -> None:
    engine = create_engine(url)
    Base.metadata.drop_all(engine)
    create_schema(engine)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, email, password_hash, timezone, created_at) VALUES "
                "('0193a000000070008000000000000001', 'ana@example.com', 'h', "
                "'America/Bogota', '2026-12-01 00:00:00+00:00')"
            )
        )
    engine.dispose()


def count_users(url: str) -> int:
    engine = create_engine(url)
    with engine.connect() as conn:
        total = conn.scalar(text("SELECT count(*) FROM users"))
    engine.dispose()
    return int(total or 0)


def wipe_users(url: str) -> None:
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM sessions"))
        conn.execute(text("DELETE FROM users"))
    engine.dispose()


def test_sqlite_backup_and_restore_through_script(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'app.db'}"
    seed(url)
    dump = tmp_path / "backups" / "app-backup.db"
    env = {**os.environ, "FINANZAS_DATABASE_URL": url}

    subprocess.run([str(SCRIPT), "backup", str(dump)], check=True, env=env)  # noqa: S603
    assert dump.exists()
    wipe_users(url)
    assert count_users(url) == 0

    subprocess.run([str(SCRIPT), "restore", str(dump)], check=True, env=env)  # noqa: S603
    assert count_users(url) == 1


def test_restored_sqlite_keeps_ledger_and_balances(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'app.db'}"
    seed(url)
    dump = tmp_path / "copy.db"
    backup(url, dump)
    engine = create_engine(f"sqlite:///{dump}")
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(AccountModel)) == 0
        assert conn.scalar(select(func.count()).select_from(TransactionModel)) == 0
        assert conn.scalar(text("SELECT count(*) FROM categories WHERE user_id IS NULL")) == 9
    engine.dispose()
    restore(url, dump)
    assert count_users(url) == 1


def test_rejects_in_memory_and_missing_files(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="In-memory"):
        backup("sqlite://", tmp_path / "x.db")
    with pytest.raises(FileNotFoundError):
        restore(f"sqlite:///{tmp_path / 'app.db'}", tmp_path / "missing.db")


@pytest.mark.postgres
def test_postgres_backup_and_restore(postgres_url: str, tmp_path: Path) -> None:
    if not (shutil.which("pg_dump") and shutil.which("pg_restore")):
        pytest.skip("pg_dump/pg_restore not installed")
    seed(postgres_url)
    dump = tmp_path / "pg.dump"
    backup(postgres_url, dump)
    wipe_users(postgres_url)
    restore(postgres_url, dump)
    assert count_users(postgres_url) == 1
