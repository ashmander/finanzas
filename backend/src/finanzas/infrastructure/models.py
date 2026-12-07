"""SQLAlchemy ORM models for every entity in data-model.md.

Money columns are BIGINT minor units (research.md R1). Transactions are append-only (R3);
the CHECK constraints below encode the invariants so the database rejects invalid rows even
if application code has a bug.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Dialect,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    TypeDecorator,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ACCOUNT_TYPES = ("savings", "checking", "cash", "credit_card", "digital_wallet", "other")
ACCOUNT_STATUSES = ("active", "archived")
CATEGORY_KINDS = ("income", "expense")
TRANSACTION_KINDS = ("income", "expense", "transfer_in", "transfer_out", "reversal")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class UTCDateTime(TypeDecorator[datetime]):
    """Timezone-aware UTC datetimes on every backend (SQLite has no native tz support)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime not allowed; use UTC-aware datetimes")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


# data-model.md › User.email, User.password_hash, User.timezone
class UserModel(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)  # stored normalized (lower)
    password_hash: Mapped[str] = mapped_column(String(255))
    timezone: Mapped[str] = mapped_column(String(64), default="America/Bogota")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())


# spec 004 data-model.md › DataConsent.user_id, DataConsent.policy_version,
# DataConsent.accepted_at
class DataConsentModel(Base):
    __tablename__ = "data_consents"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    policy_version: Mapped[str] = mapped_column(String(32))
    accepted_at: Mapped[datetime] = mapped_column(UTCDateTime())


# data-model.md › Session.user_id, Session.token_hash, Session.csrf_token, Session.expires_at
class SessionModel(Base):
    __tablename__ = "sessions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(128))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())


# data-model.md › Account.user_id, Account.name, Account.type, Account.currency,
# Account.initial_balance_minor, Account.status
class AccountModel(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint(_in("type", ACCOUNT_TYPES), name="type"),
        CheckConstraint(_in("status", ACCOUNT_STATUSES), name="status"),
        CheckConstraint("length(currency) = 3", name="currency"),
        CheckConstraint("length(name) BETWEEN 1 AND 60", name="name_length"),
        # FR-002: unique active name per user, case-insensitive.
        Index(
            "uq_accounts_user_active_name",
            "user_id",
            func.lower(text("name")),
            unique=True,
            sqlite_where=text("status = 'active'"),
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    type: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3))
    initial_balance_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(10), default="active")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())


# data-model.md › Category.user_id, Category.name, Category.kind
class CategoryModel(Base):
    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint(_in("kind", CATEGORY_KINDS), name="kind"),
        CheckConstraint("length(name) BETWEEN 1 AND 40", name="name_length"),
        Index(
            "uq_categories_user_kind_name",
            "user_id",
            "kind",
            func.lower(text("name")),
            unique=True,
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )  # NULL = system category
    name: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(10))


# data-model.md › Transfer.user_id, Transfer.from_account_id, Transfer.to_account_id,
# Transfer.amount_minor, Transfer.transaction_date, Transfer.description
class TransferModel(Base):
    __tablename__ = "transfers"
    __table_args__ = (
        CheckConstraint("from_account_id <> to_account_id", name="distinct_accounts"),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint(
            "description IS NULL OR length(description) <= 200", name="description_length"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    from_account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
    to_account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    transaction_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str | None] = mapped_column(String(200))
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime())


# data-model.md › Transaction.user_id, Transaction.account_id, Transaction.kind,
# Transaction.amount_minor, Transaction.signed_amount_minor, Transaction.currency,
# Transaction.transaction_date, Transaction.description, Transaction.category_id,
# Transaction.transfer_id, Transaction.reverses_id
class TransactionModel(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(_in("kind", TRANSACTION_KINDS), name="kind"),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint(
            "(kind IN ('income', 'transfer_in') AND signed_amount_minor = amount_minor)"
            " OR (kind IN ('expense', 'transfer_out') AND signed_amount_minor = -amount_minor)"
            " OR (kind = 'reversal' AND abs(signed_amount_minor) = amount_minor)",
            name="signed_amount",
        ),
        CheckConstraint(
            "category_id IS NULL OR kind IN ('income', 'expense')", name="category_kind"
        ),
        CheckConstraint(
            "(kind IN ('transfer_in', 'transfer_out')) = (transfer_id IS NOT NULL)"
            " OR kind = 'reversal'",
            name="transfer_link",
        ),
        CheckConstraint("(kind = 'reversal') = (reverses_id IS NOT NULL)", name="reversal_link"),
        CheckConstraint("length(currency) = 3", name="currency"),
        CheckConstraint(
            "description IS NULL OR length(description) <= 200", name="description_length"
        ),
        Index(
            "ix_transactions_account_ledger",
            "account_id",
            "transaction_date",
            "recorded_at",
            "id",
        ),
        Index("ix_transactions_user_date", "user_id", "transaction_date"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
    kind: Mapped[str] = mapped_column(String(12))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    signed_amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    transaction_date: Mapped[date] = mapped_column(Date)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime())
    description: Mapped[str | None] = mapped_column(String(200))
    category_id: Mapped[UUID | None] = mapped_column(ForeignKey("categories.id"))
    transfer_id: Mapped[UUID | None] = mapped_column(ForeignKey("transfers.id"))
    reverses_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("transactions.id"), unique=True
    )  # UNIQUE: a transaction can be voided only once


# data-model.md › voice_note_usage.user_id, voice_note_usage.usage_date, voice_note_usage.count
class VoiceNoteUsageModel(Base):
    __tablename__ = "voice_note_usage"
    __table_args__ = (CheckConstraint("count >= 0", name="count_non_negative"),)

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    usage_date: Mapped[date] = mapped_column(Date, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
