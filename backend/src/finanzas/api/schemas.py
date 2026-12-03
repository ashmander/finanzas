"""Request/response schemas mirroring specs/001-account-transactions/contracts/openapi.yaml.

Amounts travel as decimal strings, never JSON numbers (research.md R1).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from finanzas.domain.money import Currency, Money
from finanzas.domain.users import User

CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3}$", examples=["COP"])]
DecimalString = Annotated[str, Field(pattern=r"^-?\d{1,12}(\.\d{1,4})?$", examples=["25500.00"])]
PositiveDecimalString = Annotated[
    str,
    Field(
        pattern=r"^\d{1,12}(\.\d{1,4})?$",
        description="Mayor que cero, máx. 999999999999.99; decimales ≤ exponente de la moneda.",
    ),
]


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ProblemError(ApiModel):
    field: str
    message: str


class Problem(ApiModel):
    type: str
    title: str
    status: int
    detail: str | None = None
    instance: str | None = None
    errors: list[ProblemError] | None = None


class MoneyOut(ApiModel):
    amount: DecimalString
    currency: CurrencyCode

    @classmethod
    def from_money(cls, money: Money) -> MoneyOut:
        return cls(amount=str(money), currency=money.currency.code)


class Credentials(ApiModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class Registration(Credentials):
    timezone: str | None = Field(
        default=None, max_length=64, description="Zona IANA; default America/Bogota"
    )


class UserOut(ApiModel):
    id: UUID
    email: str
    timezone: str

    @classmethod
    def from_user(cls, user: User) -> UserOut:
        return cls(id=user.id, email=user.email, timezone=user.timezone)


class SessionOut(ApiModel):
    user: UserOut
    csrf_token: str


class CurrencyOut(ApiModel):
    code: CurrencyCode
    exponent: int

    @classmethod
    def from_currency(cls, currency: Currency) -> CurrencyOut:
        return cls(code=currency.code, exponent=currency.exponent)


class HealthOut(ApiModel):
    status: str = "ok"
