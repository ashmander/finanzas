"""Balance queries (FR-011–FR-014): summary, balance as of a date, ledger with running balance.

Balances are always derived: initial balance + Σ signed amounts (research.md R2).
"""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from finanzas.application.accounts import AccountService
from finanzas.application.transactions import TransactionService
from finanzas.domain.accounts import Account, AccountView
from finanzas.domain.errors import InvalidCursorError, InvalidDateRangeError, NotFoundError
from finanzas.domain.money import Money
from finanzas.domain.ports import Clock, UnitOfWork
from finanzas.domain.transactions import LedgerPosition, TransactionView
from finanzas.domain.users import User

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200


@dataclass(frozen=True, slots=True)
class Summary:
    accounts: list[AccountView]
    totals_by_currency: list[Money]


@dataclass(frozen=True, slots=True)
class BalanceAsOf:
    account_id: UUID
    as_of: date
    balance: Money


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    view: TransactionView
    running_balance: Money


@dataclass(frozen=True, slots=True)
class LedgerPage:
    items: list[LedgerEntry]
    next_cursor: str | None
    closing_balance: Money


class BalanceService:
    def __init__(self, *, uow: UnitOfWork, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock
        self._accounts = AccountService(uow=uow, clock=clock)
        self._transactions = TransactionService(uow=uow, clock=clock)

    def summary(self, user_id: UUID) -> Summary:
        """Active accounts with their balance; totals per currency, never mixed (FR-012)."""
        views = self._accounts.list_accounts(user_id, "active")
        totals: dict[str, Money] = {}
        for view in views:
            code = view.balance.currency.code
            totals[code] = totals[code] + view.balance if code in totals else view.balance
        return Summary(accounts=views, totals_by_currency=[totals[c] for c in sorted(totals)])

    def balance_as_of(self, user: User, account_id: UUID, as_of: date | None) -> BalanceAsOf:
        """Balance at the end of `as_of` (inclusive); default today in the user's tz (FR-014)."""
        day = as_of or self._transactions.today_for(user)
        with self._uow as uow:
            account = self._account(uow, user.id, account_id)
            movements = uow.transactions.balance_as_of(user.id, account_id, day)
        return BalanceAsOf(account_id, day, self._plus(account, movements))

    def ledger(
        self,
        user: User,
        account_id: UUID,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        cursor: str | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> LedgerPage:
        """Account history newest first with running balance (FR-013)."""
        if date_from and date_to and date_from > date_to:
            raise InvalidDateRangeError(field="from")
        before = decode_cursor(cursor) if cursor else None
        limit = max(1, min(limit, MAX_PAGE_SIZE))
        closing_day = date_to or self._transactions.today_for(user)
        with self._uow as uow:
            account = self._account(uow, user.id, account_id)
            rows = uow.transactions.ledger(
                user.id,
                account_id,
                date_from=date_from,
                date_to=date_to,
                before=before,
                limit=limit + 1,
            )
            page, has_more = rows[:limit], len(rows) > limit
            voided = uow.transactions.voided_by([t.id for t, _ in page])
            categories = {c.id: c for c in uow.categories.list_visible(user.id, None)}
            closing = uow.transactions.balance_as_of(user.id, account_id, closing_day)
        items = [
            LedgerEntry(
                view=TransactionView(
                    transaction=t,
                    category=categories.get(t.category_id) if t.category_id else None,
                    voided_by_id=voided.get(t.id),
                ),
                running_balance=self._plus(account, running),
            )
            for t, running in page
        ]
        next_cursor = encode_cursor(LedgerPosition.of(page[-1][0])) if has_more and page else None
        return LedgerPage(items, next_cursor, self._plus(account, closing))

    @staticmethod
    def _account(uow: UnitOfWork, user_id: UUID, account_id: UUID) -> Account:
        account = uow.accounts.get(user_id, account_id)
        if account is None:
            raise NotFoundError("Account not found")
        return account

    @staticmethod
    def _plus(account: Account, movements_minor: int) -> Money:
        return account.initial_balance + Money.from_minor(movements_minor, account.currency)


def encode_cursor(position: LedgerPosition) -> str:
    payload = {
        "d": position.transaction_date.isoformat(),
        "r": position.recorded_at.isoformat(),
        "i": str(position.id),
    }
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> LedgerPosition:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        payload = json.loads(raw)
        recorded_at = datetime.fromisoformat(payload["r"])
        if recorded_at.tzinfo is None:
            raise ValueError("naive timestamp")
        return LedgerPosition(
            transaction_date=date.fromisoformat(payload["d"]),
            recorded_at=recorded_at,
            id=UUID(payload["i"]),
        )
    except (binascii.Error, UnicodeDecodeError, ValueError, KeyError, TypeError):
        raise InvalidCursorError(field="cursor") from None
