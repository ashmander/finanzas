from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from finanzas.api.deps import ClockDep, CurrentUserDep, UowDep
from finanzas.api.schemas import (
    AccountCreate,
    AccountOut,
    AccountUpdate,
    BalanceOut,
    LedgerPageOut,
    Problem,
)
from finanzas.application.accounts import AccountService
from finanzas.application.balances import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, BalanceService

router = APIRouter(tags=["accounts"])

_problem = {"model": Problem, "content": {"application/problem+json": {}}}


def get_account_service(uow: UowDep, clock: ClockDep) -> AccountService:
    return AccountService(uow=uow, clock=clock)


AccountServiceDep = Annotated[AccountService, Depends(get_account_service)]


def get_balance_service(uow: UowDep, clock: ClockDep) -> BalanceService:
    return BalanceService(uow=uow, clock=clock)


BalanceServiceDep = Annotated[BalanceService, Depends(get_balance_service)]


@router.get("/accounts", summary="Listar cuentas", responses={401: _problem, 422: _problem})
def list_accounts(
    user: CurrentUserDep,
    accounts: AccountServiceDep,
    status: Literal["active", "archived", "all"] = Query("active"),
) -> list[AccountOut]:
    return [AccountOut.from_view(v) for v in accounts.list_accounts(user.id, status)]


@router.post(
    "/accounts",
    status_code=status.HTTP_201_CREATED,
    summary="Crear cuenta (FR-001)",
    responses={401: _problem, 403: _problem, 409: _problem, 422: _problem},
)
def create_account(
    body: AccountCreate, user: CurrentUserDep, accounts: AccountServiceDep
) -> AccountOut:
    view = accounts.create(
        user.id,
        name=body.name,
        type=body.type,
        currency=body.currency,
        initial_balance=body.initial_balance,
    )
    return AccountOut.from_view(view)


@router.get(
    "/accounts/{account_id}",
    summary="Detalle de cuenta con saldo actual",
    responses={401: _problem, 404: _problem, 422: _problem},
)
def get_account(account_id: UUID, user: CurrentUserDep, accounts: AccountServiceDep) -> AccountOut:
    return AccountOut.from_view(accounts.get(user.id, account_id))


@router.patch(
    "/accounts/{account_id}",
    summary="Editar cuenta (FR-003)",
    responses={401: _problem, 403: _problem, 404: _problem, 409: _problem, 422: _problem},
)
def update_account(
    account_id: UUID, body: AccountUpdate, user: CurrentUserDep, accounts: AccountServiceDep
) -> AccountOut:
    view = accounts.update(
        user.id, account_id, name=body.name, type=body.type, currency=body.currency
    )
    return AccountOut.from_view(view)


@router.post(
    "/accounts/{account_id}/archive",
    summary="Archivar cuenta (FR-004)",
    responses={401: _problem, 403: _problem, 404: _problem, 422: _problem},
)
def archive_account(
    account_id: UUID, user: CurrentUserDep, accounts: AccountServiceDep
) -> AccountOut:
    return AccountOut.from_view(accounts.archive(user.id, account_id))


@router.post(
    "/accounts/{account_id}/unarchive",
    summary="Reactivar cuenta (FR-004)",
    responses={401: _problem, 403: _problem, 404: _problem, 409: _problem, 422: _problem},
)
def unarchive_account(
    account_id: UUID, user: CurrentUserDep, accounts: AccountServiceDep
) -> AccountOut:
    return AccountOut.from_view(accounts.unarchive(user.id, account_id))


@router.get(
    "/accounts/{account_id}/balance",
    summary="Saldo a una fecha (FR-014)",
    responses={401: _problem, 404: _problem, 422: _problem},
)
def get_balance(
    account_id: UUID,
    user: CurrentUserDep,
    balances: BalanceServiceDep,
    as_of: Annotated[date | None, Query(description="Inclusivo. Default = hoy.")] = None,
) -> BalanceOut:
    return BalanceOut.from_balance(balances.balance_as_of(user, account_id, as_of))


@router.get(
    "/accounts/{account_id}/transactions",
    summary="Historial de la cuenta con saldo corrido (FR-013)",
    responses={401: _problem, 404: _problem, 422: _problem},
)
def get_ledger(
    account_id: UUID,
    user: CurrentUserDep,
    balances: BalanceServiceDep,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> LedgerPageOut:
    page = balances.ledger(
        user, account_id, date_from=date_from, date_to=date_to, cursor=cursor, limit=limit
    )
    return LedgerPageOut.from_page(page)
