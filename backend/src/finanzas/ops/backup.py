"""Database backup and restore (constitution: backups MUST exist and be tested).

SQLite uses the online backup API (consistent copy even while the app writes, WAL included).
PostgreSQL uses `pg_dump -Fc` / `pg_restore --clean`.

Usage: python -m finanzas.ops.backup {backup|restore} FILE [--database-url URL]
The URL defaults to FINANZAS_DATABASE_URL (same settings as the app).
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from sqlalchemy.engine import make_url

from finanzas.config import Settings


def _sqlite_path(url: str) -> Path:
    database = make_url(url).database
    if not database or database == ":memory:":
        raise ValueError("In-memory SQLite databases cannot be backed up")
    return Path(database)


def _libpq_target(url: str) -> tuple[str, dict[str, str]]:
    """postgresql+psycopg://… → postgresql://… without the password, plus the env for pg tools.

    The password goes in PGPASSWORD, never in argv: a failing subprocess prints its argv
    (CalledProcessError), and that would end up in the job's logs.
    """
    parsed = make_url(url).set(drivername="postgresql")
    env = dict(os.environ)
    if parsed.password is not None:
        env["PGPASSWORD"] = str(parsed.password)
        parsed = parsed.set(password=None)
    return parsed.render_as_string(hide_password=False), env


def _require(tool: str) -> str:
    path = shutil.which(tool)
    if path is None:
        raise RuntimeError(f"{tool} not found in PATH")
    return path


def _sqlite_copy(source: Path, target: Path) -> None:
    # closing(): sqlite3's own context manager only commits, it does not close.
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)


def backup(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if url.startswith("sqlite"):
        source = _sqlite_path(url)
        if not source.exists():
            raise FileNotFoundError(source)
        destination.unlink(missing_ok=True)
        _sqlite_copy(source, destination)
        return
    target, env = _libpq_target(url)
    subprocess.run(  # noqa: S603 - fixed tool, no shell
        [_require("pg_dump"), "--format=custom", f"--file={destination}", target],
        check=True,
        env=env,
    )


def restore(url: str, source: Path) -> None:
    """Replace the database contents with the backup. Stop the app first."""
    if not source.exists():
        raise FileNotFoundError(source)
    if url.startswith("sqlite"):
        target = _sqlite_path(url)
        for suffix in ("-wal", "-shm"):
            Path(f"{target}{suffix}").unlink(missing_ok=True)
        _sqlite_copy(source, target)
        return
    dbname, env = _libpq_target(url)
    subprocess.run(  # noqa: S603 - fixed tool, no shell
        [
            _require("pg_restore"),
            "--clean",
            "--if-exists",
            "--no-owner",
            f"--dbname={dbname}",
            str(source),
        ],
        check=True,
        env=env,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("file", type=Path)
    parser.add_argument("--database-url", default=None)
    args = parser.parse_args(argv)
    url = args.database_url or Settings().database_url
    (backup if args.action == "backup" else restore)(url, args.file)
    print(f"{args.action}: ok ({args.file})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
