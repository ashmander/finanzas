from fastapi import APIRouter

from finanzas.api.deps import CurrentUserDep
from finanzas.api.schemas import CurrencyOut
from finanzas.domain.money import Currency

router = APIRouter(tags=["platform"])


@router.get("/currencies", summary="Monedas soportadas")
def list_currencies(_user: CurrentUserDep) -> list[CurrencyOut]:
    return [CurrencyOut.from_currency(c) for c in Currency.supported()]
