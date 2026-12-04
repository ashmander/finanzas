from fastapi import APIRouter

from finanzas.api.deps import CurrentUserDep
from finanzas.api.routes.accounts import BalanceServiceDep
from finanzas.api.schemas import Problem, SummaryOut

router = APIRouter(tags=["balances"])

_problem = {"model": Problem, "content": {"application/problem+json": {}}}


@router.get(
    "/summary",
    summary="Saldos de cuentas activas y totales por moneda (FR-012)",
    responses={401: _problem},
)
def get_summary(user: CurrentUserDep, balances: BalanceServiceDep) -> SummaryOut:
    return SummaryOut.from_summary(balances.summary(user.id))
