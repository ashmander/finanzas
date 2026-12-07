"""SQLAlchemy implementations of the repository ports.

Every query that returns user data MUST be scoped by the owner's `user_id` (FR-015).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import aliased

from finanzas.domain.accounts import Account, AccountStatus, AccountType, LedgerTotals
from finanzas.domain.categories import Category, CategoryKind
from finanzas.domain.errors import (
    AlreadyVoidedError,
    DomainError,
    DuplicateAccountNameError,
    DuplicateCategoryError,
)
from finanzas.domain.money import Currency, Money
from finanzas.domain.transactions import (
    LedgerPosition,
    Transaction,
    TransactionKind,
    Transfer,
)
from finanzas.domain.users import DataConsent, Session, User
from finanzas.infrastructure.models import (
    AccountModel,
    CategoryModel,
    DataConsentModel,
    SessionModel,
    TransactionModel,
    TransferModel,
    UserModel,
    VoiceNoteUsageModel,
)

_ACTIVE_NAME_INDEX = "uq_accounts_user_active_name"
_CATEGORY_NAME_INDEX = "uq_categories_user_kind_name"
_REVERSES_COLUMN = "reverses_id"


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


class SqlDataConsentRepository:
    def __init__(self, db: DbSession) -> None:
        self._db = db

    def add(self, consent: DataConsent) -> None:
        self._db.add(
            DataConsentModel(
                user_id=consent.user_id,
                policy_version=consent.policy_version,
                accepted_at=consent.accepted_at,
            )
        )
        self._db.flush()

    def get(self, user_id: UUID) -> DataConsent | None:
        row = self._db.get(DataConsentModel, user_id)
        if row is None:
            return None
        return DataConsent(
            user_id=row.user_id, policy_version=row.policy_version, accepted_at=row.accepted_at
        )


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
        with _integrity_guard(self._db, _ACTIVE_NAME_INDEX, _duplicate_account_name):
            self._db.add(
                AccountModel(
                    id=account.id,
                    user_id=account.user_id,
                    created_at=account.created_at,
                    **_account_values(account),
                )
            )

    def update(self, account: Account) -> None:
        with _integrity_guard(self._db, _ACTIVE_NAME_INDEX, _duplicate_account_name):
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


class SqlCategoryRepository:
    def __init__(self, db: DbSession) -> None:
        self._db = db

    def add(self, category: Category) -> None:
        with _integrity_guard(self._db, _CATEGORY_NAME_INDEX, _duplicate_category):
            self._db.add(
                CategoryModel(
                    id=category.id,
                    user_id=category.user_id,
                    name=category.name,
                    kind=category.kind.value,
                )
            )

    def list_visible(self, user_id: UUID, kind: CategoryKind | None) -> list[Category]:
        query = select(CategoryModel).where(
            (CategoryModel.user_id == user_id) | CategoryModel.user_id.is_(None)
        )
        if kind is not None:
            query = query.where(CategoryModel.kind == kind.value)
        categories = [_to_category(row) for row in self._db.scalars(query)]
        return sorted(categories, key=lambda c: (c.kind.value, c.name.casefold()))

    def get_visible(self, user_id: UUID, category_id: UUID) -> Category | None:
        row = self._db.get(CategoryModel, category_id)
        if row is None or row.user_id not in (None, user_id):
            return None
        return _to_category(row)

    def find_visible_by_name(self, user_id: UUID, kind: CategoryKind, name: str) -> Category | None:
        # casefold() in Python: SQLite's lower() only folds ASCII.
        return next((c for c in self.list_visible(user_id, kind) if c.has_name(name)), None)


class SqlTransactionRepository:
    """Append-only: no update or delete methods on purpose (FR-008)."""

    def __init__(self, db: DbSession) -> None:
        self._db = db

    def add(self, transaction: Transaction) -> None:
        with _integrity_guard(self._db, _REVERSES_COLUMN, AlreadyVoidedError):
            self._db.add(
                TransactionModel(
                    id=transaction.id,
                    user_id=transaction.user_id,
                    account_id=transaction.account_id,
                    kind=transaction.kind.value,
                    amount_minor=transaction.amount.to_minor(),
                    signed_amount_minor=transaction.signed_amount.to_minor(),
                    currency=transaction.currency.code,
                    transaction_date=transaction.transaction_date,
                    recorded_at=transaction.recorded_at,
                    description=transaction.description,
                    category_id=transaction.category_id,
                    transfer_id=transaction.transfer_id,
                    reverses_id=transaction.reverses_id,
                )
            )

    def get(self, user_id: UUID, transaction_id: UUID) -> Transaction | None:
        row = self._db.scalars(
            select(TransactionModel).where(
                TransactionModel.id == transaction_id, TransactionModel.user_id == user_id
            )
        ).one_or_none()
        return _to_transaction(row) if row else None

    def voided_by(self, transaction_ids: Collection[UUID]) -> dict[UUID, UUID]:
        if not transaction_ids:
            return {}
        rows = self._db.execute(
            select(TransactionModel.reverses_id, TransactionModel.id).where(
                TransactionModel.reverses_id.in_(list(transaction_ids))
            )
        )
        return {original: reversal for original, reversal in rows if original is not None}

    def balance_as_of(self, user_id: UUID, account_id: UUID, as_of: date) -> int:
        total = self._db.scalar(
            select(func.coalesce(func.sum(TransactionModel.signed_amount_minor), 0)).where(
                TransactionModel.user_id == user_id,
                TransactionModel.account_id == account_id,
                TransactionModel.transaction_date <= as_of,
            )
        )
        return int(total or 0)

    def ledger(
        self,
        user_id: UUID,
        account_id: UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        before: LedgerPosition | None,
        limit: int,
    ) -> list[tuple[Transaction, int]]:
        t = TransactionModel
        # Running sum over the whole account history (uses ix_transactions_account_ledger);
        # filters apply afterwards so balances stay right for any page or period.
        running = (
            func.sum(t.signed_amount_minor)
            .over(order_by=(t.transaction_date, t.recorded_at, t.id), rows=(None, 0))
            .label("running")
        )
        ledger = (
            select(t, running)
            .where(t.user_id == user_id, t.account_id == account_id)
            .subquery("ledger")
        )
        row = aliased(TransactionModel, ledger)
        query = select(row, ledger.c.running).order_by(
            row.transaction_date.desc(), row.recorded_at.desc(), row.id.desc()
        )
        if date_from is not None:
            query = query.where(row.transaction_date >= date_from)
        if date_to is not None:
            query = query.where(row.transaction_date <= date_to)
        if before is not None:
            # Keyset: (date, recorded_at, id) < cursor, expanded for portability.
            query = query.where(
                (row.transaction_date < before.transaction_date)
                | (
                    (row.transaction_date == before.transaction_date)
                    & (
                        (row.recorded_at < before.recorded_at)
                        | ((row.recorded_at == before.recorded_at) & (row.id < before.id))
                    )
                )
            )
        result = self._db.execute(query.limit(limit))
        return [(_to_transaction(model), int(total)) for model, total in result]


class SqlTransferRepository:
    def __init__(self, db: DbSession) -> None:
        self._db = db

    def add(self, transfer: Transfer) -> None:
        self._db.add(
            TransferModel(
                id=transfer.id,
                user_id=transfer.user_id,
                from_account_id=transfer.from_account_id,
                to_account_id=transfer.to_account_id,
                amount_minor=transfer.amount.to_minor(),
                transaction_date=transfer.transaction_date,
                description=transfer.description,
                recorded_at=transfer.recorded_at,
            )
        )
        self._db.flush()

    def get(self, user_id: UUID, transfer_id: UUID) -> Transfer | None:
        row = self._db.scalars(
            select(TransferModel).where(
                TransferModel.id == transfer_id, TransferModel.user_id == user_id
            )
        ).one_or_none()
        if row is None:
            return None
        currency = Currency.of(self._db.get_one(AccountModel, row.from_account_id).currency)
        return Transfer(
            id=row.id,
            user_id=row.user_id,
            from_account_id=row.from_account_id,
            to_account_id=row.to_account_id,
            amount=Money.from_minor(row.amount_minor, currency),
            transaction_date=row.transaction_date,
            description=row.description,
            recorded_at=row.recorded_at,
        )

    def legs(self, user_id: UUID, transfer_id: UUID) -> list[Transaction]:
        rows = self._db.scalars(
            select(TransactionModel).where(
                TransactionModel.user_id == user_id,
                TransactionModel.transfer_id == transfer_id,
                TransactionModel.kind.in_(
                    [TransactionKind.TRANSFER_OUT.value, TransactionKind.TRANSFER_IN.value]
                ),
            )
        )
        legs = [_to_transaction(row) for row in rows]
        return sorted(legs, key=lambda t: t.kind is TransactionKind.TRANSFER_IN)


@contextmanager
def _integrity_guard(
    db: DbSession, marker: str, error: Callable[[], DomainError]
) -> Iterator[None]:
    """Translate a known unique-constraint violation (concurrent request) into a domain error."""
    try:
        yield
        db.flush()
    except IntegrityError as exc:
        if marker in str(exc.orig):
            raise error() from None
        raise


def _duplicate_account_name() -> DomainError:
    return DuplicateAccountNameError(field="name")


def _duplicate_category() -> DomainError:
    return DuplicateCategoryError(field="name")


def _to_category(row: CategoryModel) -> Category:
    return Category(id=row.id, user_id=row.user_id, name=row.name, kind=CategoryKind(row.kind))


def _to_transaction(row: TransactionModel) -> Transaction:
    currency = Currency.of(row.currency)
    return Transaction(
        id=row.id,
        user_id=row.user_id,
        account_id=row.account_id,
        kind=TransactionKind(row.kind),
        amount=Money.from_minor(row.amount_minor, currency),
        signed_amount=Money.from_minor(row.signed_amount_minor, currency),
        transaction_date=row.transaction_date,
        recorded_at=row.recorded_at,
        description=row.description,
        category_id=row.category_id,
        transfer_id=row.transfer_id,
        reverses_id=row.reverses_id,
    )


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


class SqlVoiceUsageRepository:
    """Portable upsert (SQLite and PostgreSQL): UPDATE, else INSERT, retrying on a race."""

    def __init__(self, db: DbSession) -> None:
        self._db = db

    def count(self, user_id: UUID, usage_date: date) -> int:
        value = self._db.scalar(
            select(VoiceNoteUsageModel.count).where(
                VoiceNoteUsageModel.user_id == user_id,
                VoiceNoteUsageModel.usage_date == usage_date,
            )
        )
        return value or 0

    def increment(self, user_id: UUID, usage_date: date) -> None:
        if self._bump(user_id, usage_date):
            return
        try:
            with self._db.begin_nested():
                self._db.add(VoiceNoteUsageModel(user_id=user_id, usage_date=usage_date, count=1))
        except IntegrityError:  # a concurrent request inserted the row first
            self._bump(user_id, usage_date)

    def _bump(self, user_id: UUID, usage_date: date) -> bool:
        result = self._db.execute(
            update(VoiceNoteUsageModel)
            .where(
                VoiceNoteUsageModel.user_id == user_id,
                VoiceNoteUsageModel.usage_date == usage_date,
            )
            .values(count=VoiceNoteUsageModel.count + 1)
        )
        return bool(getattr(result, "rowcount", 0))
