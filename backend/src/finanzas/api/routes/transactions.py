from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from finanzas.api.deps import ClockDep, CurrentUserDep, UowDep
from finanzas.api.schemas import Problem, TransactionCreate, TransactionOut
from finanzas.application.transactions import TransactionService

router = APIRouter(tags=["transactions"])

_problem = {"model": Problem, "content": {"application/problem+json": {}}}


def get_transaction_service(uow: UowDep, clock: ClockDep) -> TransactionService:
    return TransactionService(uow=uow, clock=clock)


TransactionServiceDep = Annotated[TransactionService, Depends(get_transaction_service)]


@router.post(
    "/transactions",
    status_code=status.HTTP_201_CREATED,
    summary="Registrar ingreso o gasto (FR-005..007)",
    responses={401: _problem, 403: _problem, 404: _problem, 422: _problem},
)
def record_transaction(
    body: TransactionCreate, user: CurrentUserDep, transactions: TransactionServiceDep
) -> TransactionOut:
    view = transactions.record(
        user,
        account_id=body.account_id,
        kind=body.kind,
        amount=body.amount,
        transaction_date=body.transaction_date,
        description=body.description,
        category_id=body.category_id,
    )
    return TransactionOut.from_view(view)


@router.get(
    "/transactions/{transaction_id}",
    summary="Detalle de transacción",
    responses={401: _problem, 404: _problem, 422: _problem},
)
def get_transaction(
    transaction_id: UUID, user: CurrentUserDep, transactions: TransactionServiceDep
) -> TransactionOut:
    return TransactionOut.from_view(transactions.get(user.id, transaction_id))


@router.post(
    "/transactions/{transaction_id}/void",
    status_code=status.HTTP_201_CREATED,
    summary="Anular ingreso/gasto creando un reverso (FR-008)",
    responses={401: _problem, 403: _problem, 404: _problem, 409: _problem, 422: _problem},
)
def void_transaction(
    transaction_id: UUID, user: CurrentUserDep, transactions: TransactionServiceDep
) -> TransactionOut:
    return TransactionOut.from_view(transactions.void(user, transaction_id))
