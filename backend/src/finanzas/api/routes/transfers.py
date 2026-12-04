from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from finanzas.api.deps import ClockDep, CurrentUserDep, UowDep
from finanzas.api.schemas import Problem, TransferCreate, TransferOut
from finanzas.application.transfers import TransferService

router = APIRouter(tags=["transfers"])

_problem = {"model": Problem, "content": {"application/problem+json": {}}}


def get_transfer_service(uow: UowDep, clock: ClockDep) -> TransferService:
    return TransferService(uow=uow, clock=clock)


TransferServiceDep = Annotated[TransferService, Depends(get_transfer_service)]


@router.post(
    "/transfers",
    status_code=status.HTTP_201_CREATED,
    summary="Transferir entre cuentas propias (FR-010)",
    responses={401: _problem, 403: _problem, 404: _problem, 422: _problem},
)
def create_transfer(
    body: TransferCreate, user: CurrentUserDep, transfers: TransferServiceDep
) -> TransferOut:
    view = transfers.create(
        user,
        from_account_id=body.from_account_id,
        to_account_id=body.to_account_id,
        amount=body.amount,
        transaction_date=body.transaction_date,
        description=body.description,
    )
    return TransferOut.from_view(view)


@router.post(
    "/transfers/{transfer_id}/void",
    status_code=status.HTTP_201_CREATED,
    summary="Anular transferencia (reversa ambas patas)",
    responses={401: _problem, 403: _problem, 404: _problem, 409: _problem, 422: _problem},
)
def void_transfer(
    transfer_id: UUID, user: CurrentUserDep, transfers: TransferServiceDep
) -> TransferOut:
    return TransferOut.from_view(transfers.void(user, transfer_id))
