"""Transfer use cases (FR-010): create and void, each in a single unit of work (atomic)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from finanzas.application.transactions import TransactionService
from finanzas.domain.accounts import Account
from finanzas.domain.errors import NotFoundError
from finanzas.domain.ids import new_id
from finanzas.domain.ports import Clock, UnitOfWork
from finanzas.domain.transactions import Transfer, TransferView
from finanzas.domain.users import User


class TransferService:
    def __init__(self, *, uow: UnitOfWork, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock
        self._transactions = TransactionService(uow=uow, clock=clock)

    def create(
        self,
        user: User,
        *,
        from_account_id: UUID,
        to_account_id: UUID,
        amount: str | Decimal,
        transaction_date: date | None = None,
        description: str | None = None,
    ) -> TransferView:
        with self._uow as uow:
            transfer = Transfer.create(
                id=new_id(),
                source=self._account(uow, user.id, from_account_id, "from_account_id"),
                destination=self._account(uow, user.id, to_account_id, "to_account_id"),
                amount=amount,
                transaction_date=transaction_date,
                today=self._transactions.today_for(user),
                description=description,
                recorded_at=self._clock.now(),
            )
            out_leg, in_leg = transfer.legs(out_id=new_id(), in_id=new_id())
            uow.transfers.add(transfer)
            uow.transactions.add(out_leg)
            uow.transactions.add(in_leg)
            uow.commit()  # transfer + both legs, or nothing
        return TransferView(transfer=transfer, is_voided=False)

    def get(self, user: User, transfer_id: UUID) -> TransferView:
        with self._uow as uow:
            transfer = self._transfer(uow, user.id, transfer_id)
            legs = uow.transfers.legs(user.id, transfer.id)
            voided = bool(uow.transactions.voided_by([leg.id for leg in legs]))
        return TransferView(transfer=transfer, is_voided=voided)

    def void(self, user: User, transfer_id: UUID) -> TransferView:
        """Reverse both legs atomically (research.md R4)."""
        with self._uow as uow:
            transfer = self._transfer(uow, user.id, transfer_id)
            legs = uow.transfers.legs(user.id, transfer.id)
            reversals = transfer.reverse_legs(
                legs,
                accounts={
                    account_id: self._account(uow, user.id, account_id, "account_id")
                    for account_id in (transfer.from_account_id, transfer.to_account_id)
                },
                already_voided=bool(uow.transactions.voided_by([leg.id for leg in legs])),
                new_ids=(new_id(), new_id()),
                recorded_at=self._clock.now(),
            )
            for reversal in reversals:
                uow.transactions.add(reversal)
            uow.commit()
        return TransferView(transfer=transfer, is_voided=True)

    @staticmethod
    def _account(uow: UnitOfWork, user_id: UUID, account_id: UUID, field: str) -> Account:
        account = uow.accounts.get(user_id, account_id)
        if account is None:
            raise NotFoundError("Account not found", field=field)
        return account

    @staticmethod
    def _transfer(uow: UnitOfWork, user_id: UUID, transfer_id: UUID) -> Transfer:
        transfer = uow.transfers.get(user_id, transfer_id)
        if transfer is None:
            raise NotFoundError("Transfer not found")
        return transfer
