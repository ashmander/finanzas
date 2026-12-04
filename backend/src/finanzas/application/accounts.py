"""Account use cases (FR-001–FR-004): create, get, list, update, archive, unarchive."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal
from uuid import UUID

from finanzas.domain.accounts import Account, AccountStatus, AccountType, AccountView
from finanzas.domain.errors import DuplicateAccountNameError, NotFoundError
from finanzas.domain.ids import new_id
from finanzas.domain.ports import Clock, UnitOfWork

StatusFilter = Literal["active", "archived", "all"]

_STATUSES: dict[StatusFilter, frozenset[AccountStatus]] = {
    "active": frozenset({AccountStatus.ACTIVE}),
    "archived": frozenset({AccountStatus.ARCHIVED}),
    "all": frozenset(AccountStatus),
}


class AccountService:
    def __init__(self, *, uow: UnitOfWork, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def create(
        self,
        user_id: UUID,
        *,
        name: str,
        type: str | AccountType,
        currency: str,
        initial_balance: str | Decimal | None = None,
    ) -> AccountView:
        account = Account.create(
            id=new_id(),
            user_id=user_id,
            name=name,
            type=type,
            currency=currency,
            initial_balance=initial_balance,
            created_at=self._clock.now(),
        )
        with self._uow as uow:
            self._ensure_name_available(uow, account)
            uow.accounts.add(account)
            view = self._view(uow, account)
            uow.commit()
        return view

    def get(self, user_id: UUID, account_id: UUID) -> AccountView:
        with self._uow as uow:
            return self._view(uow, self._get(uow, user_id, account_id))

    def list_accounts(self, user_id: UUID, status: StatusFilter = "active") -> list[AccountView]:
        with self._uow as uow:
            accounts = uow.accounts.list_for_user(user_id, _STATUSES[status])
            totals = uow.accounts.ledger_totals([a.id for a in accounts])
            return [AccountView.of(a, totals[a.id]) for a in accounts]

    def update(
        self,
        user_id: UUID,
        account_id: UUID,
        *,
        name: str | None = None,
        type: str | AccountType | None = None,
        currency: str | None = None,
    ) -> AccountView:
        with self._uow as uow:
            account = self._get(uow, user_id, account_id)
            if name is not None:
                account = account.renamed(name)
            if type is not None:
                account = account.retyped(type)
            if currency is not None:
                account = account.with_currency(
                    currency, has_transactions=uow.accounts.has_transactions(account.id)
                )
            self._ensure_name_available(uow, account)
            return self._save(uow, account)

    def archive(self, user_id: UUID, account_id: UUID) -> AccountView:
        with self._uow as uow:
            return self._save(uow, self._get(uow, user_id, account_id).archived())

    def unarchive(self, user_id: UUID, account_id: UUID) -> AccountView:
        with self._uow as uow:
            account = self._get(uow, user_id, account_id).unarchived()
            self._ensure_name_available(uow, account)
            return self._save(uow, account)

    # --- helpers --------------------------------------------------------------------------

    @staticmethod
    def _get(uow: UnitOfWork, user_id: UUID, account_id: UUID) -> Account:
        account = uow.accounts.get(user_id, account_id)
        if account is None:
            raise NotFoundError("Account not found")
        return account

    @staticmethod
    def _ensure_name_available(uow: UnitOfWork, account: Account) -> None:
        if not account.is_active:
            return
        other = uow.accounts.find_active_by_name(account.user_id, account.name)
        if other is not None and other.id != account.id:
            raise DuplicateAccountNameError(field="name")

    @staticmethod
    def _view(uow: UnitOfWork, account: Account) -> AccountView:
        return AccountView.of(account, uow.accounts.ledger_totals([account.id])[account.id])

    def _save(self, uow: UnitOfWork, account: Account) -> AccountView:
        uow.accounts.update(account)
        view = self._view(uow, account)
        uow.commit()
        return view
