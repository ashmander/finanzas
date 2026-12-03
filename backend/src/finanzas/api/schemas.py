"""Request/response schemas mirroring specs/001-account-transactions/contracts/openapi.yaml.

Amounts travel as decimal strings, never JSON numbers (research.md R1).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from finanzas.domain.accounts import AccountType, AccountView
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


# --- Accounts (US1) ------------------------------------------------------------------------

AccountName = Annotated[str, Field(min_length=1, max_length=60)]


class AccountOut(ApiModel):
    id: UUID
    name: str
    type: AccountType
    currency: CurrencyCode
    initial_balance: DecimalString
    balance: DecimalString
    status: Literal["active", "archived"]
    has_transactions: bool
    created_at: datetime

    @classmethod
    def from_view(cls, view: AccountView) -> AccountOut:
        account = view.account
        return cls(
            id=account.id,
            name=account.name,
            type=account.type,
            currency=account.currency.code,
            initial_balance=str(account.initial_balance),
            balance=str(view.balance),
            status=account.status.value,
            has_transactions=view.has_transactions,
            created_at=account.created_at,
        )


class AccountCreate(ApiModel):
    name: AccountName
    type: AccountType
    currency: CurrencyCode
    initial_balance: DecimalString = "0"


class AccountUpdate(ApiModel):
    """Partial update: at least one field; explicit nulls are not allowed."""

    name: AccountName | None = None
    type: AccountType | None = None
    currency: CurrencyCode | None = None

    model_config = ConfigDict(json_schema_extra={"minProperties": 1})

    @model_validator(mode="before")
    @classmethod
    def _non_empty_without_nulls(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if not data:
                raise ValueError("At least one field is required")
            if any(value is None for value in data.values()):
                raise ValueError("Fields cannot be null")
        return data
