"""Operator commands for the data subject's rights and support (spec 004 US5, research R13).

    python -m finanzas.ops.users export --email E [--out FILE]   # copy of the user's data
    python -m finanzas.ops.users delete --email E --confirm E    # delete account and all data
    python -m finanzas.ops.users reset-password --email E        # prints a temporary password
    python -m finanzas.ops.users consent --email E               # consent for migrated users

Uses FINANZAS_DATABASE_URL (or --database-url), like the app. Run `export` and
`reset-password` locally (infra/README.md › Procedimientos del titular): their output must not
end up in Cloud Logging. Nothing personal is logged by these commands.
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from finanzas.application.data_policy import CURRENT_POLICY_VERSION
from finanzas.config import Settings
from finanzas.domain.users import normalize_email
from finanzas.infrastructure.db import create_db_engine
from finanzas.infrastructure.models import (
    AccountModel,
    CategoryModel,
    DataConsentModel,
    SessionModel,
    TransactionModel,
    TransferModel,
    UserModel,
)
from finanzas.infrastructure.security import Argon2PasswordHasher

TEMPORARY_PASSWORD_BYTES = 18  # 24 URL-safe characters


class UserNotFoundError(Exception):
    pass


def _user(db: Session, email: str) -> UserModel:
    user = db.scalars(select(UserModel).where(UserModel.email == normalize_email(email))).first()
    if user is None:
        raise UserNotFoundError
    return user


def _plain(value: object) -> object:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


def _rows(
    db: Session, model: Any, user_id: UUID, columns: Sequence[str]
) -> list[dict[str, object]]:
    rows = db.scalars(select(model).where(model.user_id == user_id).order_by(model.id)).all()
    return [{c: _plain(getattr(row, c)) for c in columns} for row in rows]


def export_user(engine: Engine, email: str) -> dict[str, object]:
    """data-model.md › Exportación de datos: only rows of that user; amounts in minor units."""
    with Session(engine) as db:
        user = _user(db, email)
        consent = db.get(DataConsentModel, user.id)
        return {
            "exported_at": datetime.now(UTC).isoformat(),
            "user": {
                "email": user.email,
                "timezone": user.timezone,
                "created_at": _plain(user.created_at),
            },
            "consent": None
            if consent is None
            else {
                "policy_version": consent.policy_version,
                "accepted_at": _plain(consent.accepted_at),
            },
            "accounts": _rows(
                db,
                AccountModel,
                user.id,
                ("id", "name", "type", "currency", "initial_balance_minor", "status", "created_at"),
            ),
            "categories": _rows(db, CategoryModel, user.id, ("id", "name", "kind")),
            "transactions": _rows(
                db,
                TransactionModel,
                user.id,
                (
                    "id",
                    "account_id",
                    "kind",
                    "amount_minor",
                    "signed_amount_minor",
                    "currency",
                    "transaction_date",
                    "recorded_at",
                    "description",
                    "category_id",
                    "transfer_id",
                    "reverses_id",
                ),
            ),
            "transfers": _rows(
                db,
                TransferModel,
                user.id,
                (
                    "id",
                    "from_account_id",
                    "to_account_id",
                    "amount_minor",
                    "transaction_date",
                    "recorded_at",
                    "description",
                ),
            ),
        }


def delete_user(engine: Engine, email: str) -> None:
    """data-model.md › Eliminación de cuenta: ON DELETE CASCADE removes everything of the user
    (sessions, consent, accounts, own categories, transactions, transfers, voice usage) in one
    transaction; other users are untouched."""
    with Session(engine) as db, db.begin():
        user = _user(db, email)
        db.execute(delete(UserModel).where(UserModel.id == user.id))


def reset_password(engine: Engine, email: str) -> str:
    """Store a random temporary password and close every open session of the user."""
    temporary = secrets.token_urlsafe(TEMPORARY_PASSWORD_BYTES)
    with Session(engine) as db, db.begin():
        user = _user(db, email)
        user.password_hash = Argon2PasswordHasher().hash(temporary)
        db.execute(delete(SessionModel).where(SessionModel.user_id == user.id))
    return temporary


def record_consent(engine: Engine, email: str) -> None:
    """Consent with the current policy for a user that did not go through registration
    (initial data load, infra/README.md › Carga inicial). Idempotent."""
    with Session(engine) as db, db.begin():
        user = _user(db, email)
        if db.get(DataConsentModel, user.id) is None:
            db.add(
                DataConsentModel(
                    user_id=user.id,
                    policy_version=CURRENT_POLICY_VERSION,
                    accepted_at=datetime.now(UTC),
                )
            )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--database-url", default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="Copy of the user's data (JSON)")
    export.add_argument("--email", required=True)
    export.add_argument("--out", type=Path, default=None, help="File; default: stdout")
    remove = commands.add_parser("delete", help="Delete the account and all its data")
    remove.add_argument("--email", required=True)
    remove.add_argument("--confirm", required=True, help="Type the email again")
    reset = commands.add_parser("reset-password", help="Print a temporary password")
    reset.add_argument("--email", required=True)
    consent = commands.add_parser("consent", help="Record consent with the current policy")
    consent.add_argument("--email", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    engine = create_db_engine(args.database_url or Settings().database_url)
    try:
        return _run(engine, args)
    except UserNotFoundError:
        print("No existe un usuario con ese email.", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


def _run(engine: Engine, args: argparse.Namespace) -> int:
    if args.command == "export":
        text = json.dumps(export_user(engine, args.email), ensure_ascii=False, indent=2)
        if args.out is None:
            print(text)
        else:
            args.out.write_text(text + "\n", encoding="utf-8")
            print(f"export: ok ({args.out})")
        return 0
    if args.command == "delete":
        if normalize_email(args.confirm) != normalize_email(args.email):
            print("--confirm no coincide con --email: no se borró nada.", file=sys.stderr)
            return 1
        delete_user(engine, args.email)
        print("delete: ok")
        return 0
    if args.command == "reset-password":
        temporary = reset_password(engine, args.email)
        print("reset-password: ok. Sesiones cerradas. Contraseña temporal (entrégala por el canal")
        print("acordado y pide cambiarla al entrar):")
        print(temporary)
        return 0
    record_consent(engine, args.email)
    print("consent: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
