"""SQLAlchemy implementations of the repository ports.

Every query that returns user data MUST be scoped by the owner's `user_id` (FR-015).
"""

from __future__ import annotations

from collections.abc import Collection, Iterator
from contextlib import contextmanager
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from finanzas.domain.accounts import Account, AccountStatus, AccountType, LedgerTotals
from finanzas.domain.errors import DuplicateAccountNameError
from finanzas.domain.money import Currency, Money
from finanzas.domain.users import Session, User
from finanzas.infrastructure.models import (
    AccountModel,
    SessionModel,
    TransactionModel,
    UserModel,
)

_ACTIVE_NAME_INDEX = "uq_accounts_user_active_name"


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


class SqlAccountRepository:
    def __init__(self, db: DbSession) -> None:
        self._db = db

    def add(self, account: Account) -> None:
        with _duplicate_name_guard(self._db):
            self._db.add(
                AccountModel(
                    id=account.id,
                    user_id=account.user_id,
                    created_at=account.created_at,
                    **_account_values(account),
                )
            )

    def update(self, account: Account) -> None:
        with _duplicate_name_guard(self._db):
            self._db.execute(
                update(AccountModel)
                .where(AccountModel.id == account.id, AccountModel.user_id == account.user_id)
                .values(**_account_values(account))
            )

    def get(self, user_id: UUID, account_id: UUID) -> Account | None:
        row = self._db.scalars(
            select(AccountModel).where(
                AccountModel.id == account_id, AccountModel.user_id == user_id
            )
        ).one_or_none()
        return _to_account(row) if row else None

    def list_for_user(self, user_id: UUID, statuses: Collection[AccountStatus]) -> list[Account]:
        rows = self._db.scalars(
            select(AccountModel)
            .where(
                AccountModel.user_id == user_id,
                AccountModel.status.in_([s.value for s in statuses]),
            )
            .order_by(AccountModel.created_at, AccountModel.id)
        )
        return [_to_account(row) for row in rows]

    def find_active_by_name(self, user_id: UUID, name: str) -> Account | None:
        # Compared in Python with casefold(): SQLite's lower() only folds ASCII ("Ñ" ≠ "ñ").
        # A user has few accounts, so loading the active ones is cheap.
        active = self.list_for_user(user_id, [AccountStatus.ACTIVE])
        return next((a for a in active if a.has_name(name)), None)

    def has_transactions(self, account_id: UUID) -> bool:
        return bool(
            self._db.scalar(select(exists().where(TransactionModel.account_id == account_id)))
        )

    def ledger_totals(self, account_ids: Collection[UUID]) -> dict[UUID, LedgerTotals]:
        totals = {account_id: LedgerTotals() for account_id in account_ids}
        if not totals:
            return totals
        rows = self._db.execute(
            select(
                TransactionModel.account_id,
                func.coalesce(func.sum(TransactionModel.signed_amount_minor), 0),
                func.count(TransactionModel.id),
            )
            .where(TransactionModel.account_id.in_(totals))
            .group_by(TransactionModel.account_id)
        )
        for account_id, signed_sum, count in rows:
            totals[account_id] = LedgerTotals(signed_sum_minor=int(signed_sum), count=int(count))
        return totals


@contextmanager
def _duplicate_name_guard(db: DbSession) -> Iterator[None]:
    """Translate the unique-active-name index violation (concurrent create) into FR-002."""
    try:
        yield
        db.flush()
    except IntegrityError as exc:
        if _ACTIVE_NAME_INDEX in str(exc.orig):
            raise DuplicateAccountNameError(field="name") from None
        raise


def _account_values(account: Account) -> dict[str, object]:
    return {
        "name": account.name,
        "type": account.type.value,
        "currency": account.currency.code,
        "initial_balance_minor": account.initial_balance.to_minor(),
        "status": account.status.value,
    }


def _to_account(row: AccountModel) -> Account:
    currency = Currency.of(row.currency)
    return Account(
        id=row.id,
        user_id=row.user_id,
        name=row.name,
        type=AccountType(row.type),
        currency=currency,
        initial_balance=Money.from_minor(row.initial_balance_minor, currency),
        status=AccountStatus(row.status),
        created_at=row.created_at,
    )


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
