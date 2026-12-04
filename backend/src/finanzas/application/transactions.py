"""Income/expense use cases: record (FR-005–FR-007) and void via reversal (FR-008)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from finanzas.domain.accounts import Account
from finanzas.domain.categories import Category
from finanzas.domain.errors import NotFoundError
from finanzas.domain.ids import new_id
from finanzas.domain.ports import Clock, UnitOfWork
from finanzas.domain.transactions import Transaction, TransactionView
from finanzas.domain.users import User


class TransactionService:
    def __init__(self, *, uow: UnitOfWork, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def today_for(self, user: User) -> date:
        """Current calendar day in the user's timezone (research.md R6)."""
        return self._clock.now().astimezone(ZoneInfo(user.timezone)).date()

    def record(
        self,
        user: User,
        *,
        account_id: UUID,
        kind: str,
        amount: str | Decimal,
        transaction_date: date | None = None,
        description: str | None = None,
        category_id: UUID | None = None,
    ) -> TransactionView:
        with self._uow as uow:
            account = self._account(uow, user.id, account_id)
            category = self._category(uow, user.id, category_id)
            transaction = Transaction.record(
                id=new_id(),
                account=account,
                kind=kind,
                amount=amount,
                transaction_date=transaction_date,
                today=self.today_for(user),
                description=description,
                category=category,
                recorded_at=self._clock.now(),
            )
            uow.transactions.add(transaction)
            uow.commit()
        return TransactionView(transaction=transaction, category=category, voided_by_id=None)

    def get(self, user_id: UUID, transaction_id: UUID) -> TransactionView:
        with self._uow as uow:
            return self._view(uow, user_id, self._transaction(uow, user_id, transaction_id))

    def void(self, user: User, transaction_id: UUID) -> TransactionView:
        """Append the reversal of an income/expense; returns the reversal."""
        with self._uow as uow:
            original = self._transaction(uow, user.id, transaction_id)
            reversal = original.reverse(
                id=new_id(),
                account=self._account(uow, user.id, original.account_id),
                recorded_at=self._clock.now(),
                already_voided=bool(uow.transactions.voided_by([original.id])),
            )
            uow.transactions.add(reversal)
            uow.commit()
        return TransactionView(transaction=reversal, category=None, voided_by_id=None)

    # --- helpers --------------------------------------------------------------------------

    @staticmethod
    def _account(uow: UnitOfWork, user_id: UUID, account_id: UUID) -> Account:
        account = uow.accounts.get(user_id, account_id)
        if account is None:
            raise NotFoundError("Account not found", field="account_id")
        return account

    @staticmethod
    def _category(uow: UnitOfWork, user_id: UUID, category_id: UUID | None) -> Category | None:
        if category_id is None:
            return None
        category = uow.categories.get_visible(user_id, category_id)
        if category is None:
            raise NotFoundError("Category not found", field="category_id")
        return category

    @staticmethod
    def _transaction(uow: UnitOfWork, user_id: UUID, transaction_id: UUID) -> Transaction:
        transaction = uow.transactions.get(user_id, transaction_id)
        if transaction is None:
            raise NotFoundError("Transaction not found")
        return transaction

    @staticmethod
    def _view(uow: UnitOfWork, user_id: UUID, transaction: Transaction) -> TransactionView:
        category = (
            uow.categories.get_visible(user_id, transaction.category_id)
            if transaction.category_id
            else None
        )
        return TransactionView(
            transaction=transaction,
            category=category,
            voided_by_id=uow.transactions.voided_by([transaction.id]).get(transaction.id),
        )
