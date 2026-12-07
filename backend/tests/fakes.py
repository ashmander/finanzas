"""In-memory test doubles for domain ports (used by unit tests of application services)."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from types import TracebackType
from uuid import UUID

from finanzas.domain.accounts import Account, AccountStatus, LedgerTotals
from finanzas.domain.categories import Category, CategoryKind
from finanzas.domain.errors import AlreadyVoidedError
from finanzas.domain.transactions import LedgerPosition, Transaction, TransactionKind, Transfer
from finanzas.domain.users import DataConsent, Session, User
from finanzas.domain.voice import Interpretation, InterpretationContext, InterpretedKind
from finanzas.infrastructure.seed import system_category_rows


class FakeClock:
    def __init__(self, now: datetime | None = None) -> None:
        self._now = now or datetime(2026, 12, 2, 15, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta

    def set(self, now: datetime) -> None:
        self._now = now


class FakeHasher:
    def hash(self, password: str) -> str:
        return f"hashed::{password}"

    def verify(self, password_hash: str, password: str) -> bool:
        return password_hash == f"hashed::{password}"


class FakeTokens:
    def __init__(self) -> None:
        self._counter = 0

    def new_token(self) -> str:
        self._counter += 1
        return f"token-{self._counter}"

    def hash_token(self, token: str) -> str:
        return f"sha::{token}"


@dataclass
class InMemoryUsers:
    items: dict[UUID, User] = field(default_factory=dict)

    def add(self, user: User) -> None:
        self.items[user.id] = user

    def get(self, user_id: UUID) -> User | None:
        return self.items.get(user_id)

    def get_by_email(self, email: str) -> User | None:
        return next((u for u in self.items.values() if u.email == email), None)


@dataclass
class InMemoryConsents:
    items: dict[UUID, DataConsent] = field(default_factory=dict)

    def add(self, consent: DataConsent) -> None:
        self.items[consent.user_id] = consent

    def get(self, user_id: UUID) -> DataConsent | None:
        return self.items.get(user_id)


@dataclass
class InMemorySessions:
    items: dict[UUID, Session] = field(default_factory=dict)

    def add(self, session: Session) -> None:
        self.items[session.id] = session

    def get_by_token_hash(self, token_hash: str) -> Session | None:
        return next((s for s in self.items.values() if s.token_hash == token_hash), None)

    def update_expiry(self, session_id: UUID, expires_at: datetime) -> None:
        self.items[session_id] = replace(self.items[session_id], expires_at=expires_at)

    def delete(self, session_id: UUID) -> None:
        self.items.pop(session_id, None)


@dataclass
class InMemoryAccounts:
    items: dict[UUID, Account] = field(default_factory=dict)
    # Signed transaction amounts (minor units) per account, set by tests.
    ledger: dict[UUID, list[int]] = field(default_factory=dict)

    def add(self, account: Account) -> None:
        self.items[account.id] = account

    def update(self, account: Account) -> None:
        self.items[account.id] = account

    def get(self, user_id: UUID, account_id: UUID) -> Account | None:
        account = self.items.get(account_id)
        return account if account and account.user_id == user_id else None

    def list_for_user(self, user_id: UUID, statuses: Collection[AccountStatus]) -> list[Account]:
        return sorted(
            (a for a in self.items.values() if a.user_id == user_id and a.status in statuses),
            key=lambda a: (a.created_at, a.id),
        )

    def find_active_by_name(self, user_id: UUID, name: str) -> Account | None:
        return next(
            (
                a
                for a in self.items.values()
                if a.user_id == user_id and a.is_active and a.has_name(name)
            ),
            None,
        )

    # Recorded transactions also count towards balances (wired by FakeUnitOfWork).
    transactions: InMemoryTransactions | None = None

    def _amounts(self, account_id: UUID) -> list[int]:
        recorded = (
            [
                t.signed_amount.to_minor()
                for t in self.transactions.items.values()
                if t.account_id == account_id
            ]
            if self.transactions
            else []
        )
        return self.ledger.get(account_id, []) + recorded

    def has_transactions(self, account_id: UUID) -> bool:
        return bool(self._amounts(account_id))

    def ledger_totals(self, account_ids: Collection[UUID]) -> dict[UUID, LedgerTotals]:
        return {
            account_id: LedgerTotals(
                signed_sum_minor=sum(self._amounts(account_id)),
                count=len(self._amounts(account_id)),
            )
            for account_id in account_ids
        }


def _system_categories() -> dict[UUID, Category]:
    rows = system_category_rows()
    return {
        UUID(str(r["id"])): Category(
            id=UUID(str(r["id"])),
            user_id=None,
            name=str(r["name"]),
            kind=CategoryKind(str(r["kind"])),
        )
        for r in rows
    }


@dataclass
class InMemoryCategories:
    items: dict[UUID, Category] = field(default_factory=_system_categories)

    def add(self, category: Category) -> None:
        self.items[category.id] = category

    def _visible(self, user_id: UUID) -> list[Category]:
        return [c for c in self.items.values() if c.user_id in (None, user_id)]

    def list_visible(self, user_id: UUID, kind: CategoryKind | None) -> list[Category]:
        return sorted(
            (c for c in self._visible(user_id) if kind is None or c.kind is kind),
            key=lambda c: (c.kind.value, c.name.casefold()),
        )

    def get_visible(self, user_id: UUID, category_id: UUID) -> Category | None:
        category = self.items.get(category_id)
        return category if category and category.user_id in (None, user_id) else None

    def find_visible_by_name(self, user_id: UUID, kind: CategoryKind, name: str) -> Category | None:
        return next(
            (c for c in self._visible(user_id) if c.kind is kind and c.has_name(name)), None
        )


@dataclass
class InMemoryTransactions:
    items: dict[UUID, Transaction] = field(default_factory=dict)

    def add(self, transaction: Transaction) -> None:
        if transaction.reverses_id and transaction.reverses_id in self.voided_by(
            [transaction.reverses_id]
        ):
            raise AlreadyVoidedError
        self.items[transaction.id] = transaction

    def get(self, user_id: UUID, transaction_id: UUID) -> Transaction | None:
        tx = self.items.get(transaction_id)
        return tx if tx and tx.user_id == user_id else None

    def voided_by(self, transaction_ids: Collection[UUID]) -> dict[UUID, UUID]:
        wanted = set(transaction_ids)
        return {
            t.reverses_id: t.id
            for t in self.items.values()
            if t.reverses_id is not None and t.reverses_id in wanted
        }

    def _account(self, user_id: UUID, account_id: UUID) -> list[Transaction]:
        return sorted(
            (t for t in self.items.values() if t.user_id == user_id and t.account_id == account_id),
            key=lambda t: (t.transaction_date, t.recorded_at, t.id),
        )

    def balance_as_of(self, user_id: UUID, account_id: UUID, as_of: date) -> int:
        return sum(
            t.signed_amount.to_minor()
            for t in self._account(user_id, account_id)
            if t.transaction_date <= as_of
        )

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
        running = 0
        rows: list[tuple[Transaction, int]] = []
        for t in self._account(user_id, account_id):
            running += t.signed_amount.to_minor()
            rows.append((t, running))
        rows.reverse()
        return [
            (t, r)
            for t, r in rows
            if (date_from is None or t.transaction_date >= date_from)
            and (date_to is None or t.transaction_date <= date_to)
            and (before is None or _position_key(LedgerPosition.of(t)) < _position_key(before))
        ][:limit]


@dataclass
class InMemoryTransfers:
    transactions: InMemoryTransactions
    items: dict[UUID, Transfer] = field(default_factory=dict)

    def add(self, transfer: Transfer) -> None:
        self.items[transfer.id] = transfer

    def get(self, user_id: UUID, transfer_id: UUID) -> Transfer | None:
        transfer = self.items.get(transfer_id)
        return transfer if transfer and transfer.user_id == user_id else None

    def legs(self, user_id: UUID, transfer_id: UUID) -> list[Transaction]:
        return sorted(
            (
                t
                for t in self.transactions.items.values()
                if t.user_id == user_id
                and t.transfer_id == transfer_id
                and t.kind is not TransactionKind.REVERSAL
            ),
            key=lambda t: t.kind is TransactionKind.TRANSFER_IN,
        )


def _position_key(position: LedgerPosition) -> tuple[date, datetime, UUID]:
    return (position.transaction_date, position.recorded_at, position.id)


class FakeSpeechToText:
    """Returns a programmed transcript (or raises); records every call."""

    def __init__(self, transcript: str = "", *, error: Exception | None = None) -> None:
        self.transcript = transcript
        self.error = error
        self.calls: list[tuple[bytes, str, tuple[str, ...]]] = []

    def transcribe(self, audio: bytes, mime_type: str, hints: Sequence[str]) -> str:
        self.calls.append((audio, mime_type, tuple(hints)))
        if self.error is not None:
            raise self.error
        return self.transcript


def interpretation(
    kind: InterpretedKind = InterpretedKind.EXPENSE, **fields: str | None
) -> Interpretation:
    values: dict[str, str | None] = dict.fromkeys(
        (
            "account_ref",
            "from_account_ref",
            "to_account_ref",
            "category_ref",
            "amount",
            "date",
            "description",
        )
    )
    values.update(fields)
    return Interpretation(kind=kind, **values)


class FakeEntryInterpreter:
    """Returns a programmed Interpretation (or raises); records transcript and context."""

    def __init__(
        self, result: Interpretation | None = None, *, error: Exception | None = None
    ) -> None:
        self.result = result or interpretation(InterpretedKind.UNSUPPORTED)
        self.error = error
        self.calls: list[tuple[str, InterpretationContext]] = []

    def interpret(self, transcript: str, context: InterpretationContext) -> Interpretation:
        self.calls.append((transcript, context))
        if self.error is not None:
            raise self.error
        return self.result


@dataclass
class InMemoryVoiceUsage:
    counts: dict[tuple[UUID, date], int] = field(default_factory=dict)

    def count(self, user_id: UUID, usage_date: date) -> int:
        return self.counts.get((user_id, usage_date), 0)

    def increment(self, user_id: UUID, usage_date: date) -> None:
        key = (user_id, usage_date)
        self.counts[key] = self.counts.get(key, 0) + 1


class FakeUnitOfWork:
    def __init__(self) -> None:
        self.users = InMemoryUsers()
        self.sessions = InMemorySessions()
        self.categories = InMemoryCategories()
        self.transactions = InMemoryTransactions()
        self.accounts = InMemoryAccounts(transactions=self.transactions)
        self.transfers = InMemoryTransfers(transactions=self.transactions)
        self.voice_usage = InMemoryVoiceUsage()
        self.consents = InMemoryConsents()
        self.commits = 0

    def __enter__(self) -> FakeUnitOfWork:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        return None
