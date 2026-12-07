"""Request/response schemas mirroring specs/001-account-transactions/contracts/openapi.yaml.

Amounts travel as decimal strings, never JSON numbers (research.md R1).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from finanzas.application.balances import BalanceAsOf, LedgerEntry, LedgerPage, Summary
from finanzas.application.data_policy import DataPolicy
from finanzas.domain.accounts import AccountType, AccountView
from finanzas.domain.categories import Category, CategoryKind
from finanzas.domain.money import Currency, Money
from finanzas.domain.transactions import TransactionKind, TransactionView, TransferView
from finanzas.domain.users import User
from finanzas.domain.voice import (
    DESCRIPTION_MAX_LENGTH,
    VoiceDraft,
    VoiceDraftKind,
    VoiceMissingField,
    VoiceNotice,
)

CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3}$", examples=["COP"])]
DecimalString = Annotated[str, Field(pattern=r"^-?\d{1,12}(\.\d{1,4})?$", examples=["25500.00"])]
# Derived values (balances, totals) are exact sums and may exceed the input limit.
BalanceString = Annotated[str, Field(pattern=r"^-?\d{1,18}(\.\d{1,4})?$", examples=["1174500.00"])]
PositiveDecimalString = Annotated[
    str,
    Field(
        pattern=r"^\d{1,12}(\.\d{1,4})?$",
        description="Mayor que cero, máx. 999999999999.99; decimales ≤ exponente de la moneda.",
    ),
]


# data-model.md › 5. note_id: `{trace_id}-{span_id}` in lowercase hex.
NOTE_ID_PATTERN = r"^[0-9a-f]{32}-[0-9a-f]{16}\.[0-9a-f]{32}$"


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
    reference: str | None = None


class MoneyOut(ApiModel):
    amount: BalanceString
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
    # spec 004 data-model.md › DataConsent.policy_version
    accepted_policy_version: str = Field(
        min_length=1,
        max_length=32,
        description="Versión de la política de datos que la persona leyó y autorizó",
    )


class DataPolicyControllerOut(ApiModel):
    name: str
    contact: str


class DataPolicyProcessorOut(ApiModel):
    name: str
    purpose: str
    country: str


class DataPolicySectionOut(ApiModel):
    id: str
    title: str
    paragraphs: list[str]


class DataPolicyOut(ApiModel):
    """spec 004 data-model.md › DataPolicy.version, DataPolicy.effective_date,
    DataPolicy.controller, DataPolicy.processors, DataPolicy.sections."""

    version: str
    effective_date: date
    controller: DataPolicyControllerOut
    processors: list[DataPolicyProcessorOut]
    sections: list[DataPolicySectionOut]

    @classmethod
    def from_policy(cls, policy: DataPolicy) -> DataPolicyOut:
        return cls(
            version=policy.version,
            effective_date=policy.effective_date,
            controller=DataPolicyControllerOut(
                name=policy.controller.name, contact=policy.controller.contact
            ),
            processors=[
                DataPolicyProcessorOut(name=p.name, purpose=p.purpose, country=p.country)
                for p in policy.processors
            ],
            sections=[
                DataPolicySectionOut(id=s.id, title=s.title, paragraphs=list(s.paragraphs))
                for s in policy.sections
            ],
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
    balance: BalanceString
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


# --- Categories and transactions (US2) -----------------------------------------------------


class CategoryOut(ApiModel):
    id: UUID
    name: str
    kind: CategoryKind
    is_system: bool

    @classmethod
    def from_category(cls, category: Category) -> CategoryOut:
        return cls(
            id=category.id, name=category.name, kind=category.kind, is_system=category.is_system
        )


class CategoryCreate(ApiModel):
    name: Annotated[str, Field(min_length=1, max_length=40)]
    kind: CategoryKind


class TransactionCreate(ApiModel):
    account_id: UUID
    kind: Literal["income", "expense"]
    amount: PositiveDecimalString
    transaction_date: date | None = Field(
        default=None, description="Default = hoy (tz del usuario)"
    )
    description: Annotated[str, Field(max_length=200)] | None = None
    category_id: UUID | None = None

    @model_validator(mode="before")
    @classmethod
    def _no_null_date_or_description(cls, data: Any) -> Any:
        # Omit them instead: the contract only allows null for category_id.
        if isinstance(data, dict):
            for field in ("transaction_date", "description"):
                if field in data and data[field] is None:
                    raise ValueError(f"{field} cannot be null")
        return data


class TransactionOut(ApiModel):
    id: UUID
    account_id: UUID
    kind: TransactionKind
    amount: DecimalString
    signed_amount: DecimalString
    currency: CurrencyCode
    transaction_date: date
    recorded_at: datetime
    description: str | None
    category: CategoryOut | None
    transfer_id: UUID | None
    reverses_id: UUID | None
    voided_by_id: UUID | None
    is_voided: bool

    @classmethod
    def from_view(cls, view: TransactionView) -> TransactionOut:
        tx = view.transaction
        return cls(
            id=tx.id,
            account_id=tx.account_id,
            kind=tx.kind,
            amount=str(tx.amount),
            signed_amount=str(tx.signed_amount),
            currency=tx.currency.code,
            transaction_date=tx.transaction_date,
            recorded_at=tx.recorded_at,
            description=tx.description,
            category=CategoryOut.from_category(view.category) if view.category else None,
            transfer_id=tx.transfer_id,
            reverses_id=tx.reverses_id,
            voided_by_id=view.voided_by_id,
            is_voided=view.is_voided,
        )


# --- Balances and history (US3) ------------------------------------------------------------


class SummaryOut(ApiModel):
    accounts: list[AccountOut]
    totals_by_currency: list[MoneyOut]

    @classmethod
    def from_summary(cls, summary: Summary) -> SummaryOut:
        return cls(
            accounts=[AccountOut.from_view(v) for v in summary.accounts],
            totals_by_currency=[MoneyOut.from_money(m) for m in summary.totals_by_currency],
        )


class BalanceOut(ApiModel):
    account_id: UUID
    as_of: date
    balance: MoneyOut

    @classmethod
    def from_balance(cls, balance: BalanceAsOf) -> BalanceOut:
        return cls(
            account_id=balance.account_id,
            as_of=balance.as_of,
            balance=MoneyOut.from_money(balance.balance),
        )


class LedgerEntryOut(TransactionOut):
    running_balance: BalanceString

    @classmethod
    def from_entry(cls, entry: LedgerEntry) -> LedgerEntryOut:
        return cls(
            **TransactionOut.from_view(entry.view).model_dump(),
            running_balance=str(entry.running_balance),
        )


class LedgerPageOut(ApiModel):
    items: list[LedgerEntryOut]
    next_cursor: str | None
    closing_balance: MoneyOut = Field(
        description="Saldo al final del período filtrado (`to` o hoy)"
    )

    @classmethod
    def from_page(cls, page: LedgerPage) -> LedgerPageOut:
        return cls(
            items=[LedgerEntryOut.from_entry(e) for e in page.items],
            next_cursor=page.next_cursor,
            closing_balance=MoneyOut.from_money(page.closing_balance),
        )


# --- Transfers (US4) -----------------------------------------------------------------------


class TransferCreate(ApiModel):
    from_account_id: UUID
    to_account_id: UUID
    amount: PositiveDecimalString
    transaction_date: date | None = None
    description: Annotated[str, Field(max_length=200)] | None = None

    @model_validator(mode="before")
    @classmethod
    def _no_nulls(cls, data: Any) -> Any:
        # The contract allows omitting these fields, not sending null.
        if isinstance(data, dict):
            for field in ("transaction_date", "description"):
                if field in data and data[field] is None:
                    raise ValueError(f"{field} cannot be null")
        return data


class TransferOut(ApiModel):
    id: UUID
    from_account_id: UUID
    to_account_id: UUID
    amount: DecimalString
    currency: CurrencyCode
    transaction_date: date
    description: str | None
    is_voided: bool

    @classmethod
    def from_view(cls, view: TransferView) -> TransferOut:
        transfer = view.transfer
        return cls(
            id=transfer.id,
            from_account_id=transfer.from_account_id,
            to_account_id=transfer.to_account_id,
            amount=str(transfer.amount),
            currency=transfer.amount.currency.code,
            transaction_date=transfer.transaction_date,
            description=transfer.description,
            is_voided=view.is_voided,
        )


# --- Voice notes (feature 002, specs/002-voice-entries/contracts/openapi.yaml) -------------


class VoiceQuotaOut(ApiModel):
    limit: int
    used: int = Field(ge=0)
    remaining: int = Field(ge=0)
    resets_at: datetime = Field(description="Próxima medianoche en la zona del usuario (UTC)")


class VoiceDraftOut(ApiModel):
    """data-model.md › VoiceDraft.* (never persisted)."""

    kind: VoiceDraftKind | None
    account_id: UUID | None = None
    from_account_id: UUID | None = None
    to_account_id: UUID | None = None
    amount: str | None = Field(default=None, pattern=r"^\d{1,12}(\.\d{1,4})?$")
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    transaction_date: date
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX_LENGTH)
    category_id: UUID | None = None
    missing_fields: list[VoiceMissingField]
    notices: list[VoiceNotice]
    confirmable: bool

    @classmethod
    def from_draft(cls, draft: VoiceDraft) -> VoiceDraftOut:
        return cls(
            kind=draft.kind,
            account_id=draft.account_id,
            from_account_id=draft.from_account_id,
            to_account_id=draft.to_account_id,
            amount=draft.amount,
            currency=draft.currency,
            transaction_date=draft.transaction_date,
            description=draft.description,
            category_id=draft.category_id,
            missing_fields=list(draft.missing_fields),
            notices=list(draft.notices),
            confirmable=draft.confirmable,
        )


class VoiceDraftResultOut(ApiModel):
    transcript: str = Field(
        max_length=2000, description="Solo para mostrar; nunca se persiste ni se loguea"
    )
    draft: VoiceDraftOut
    quota: VoiceQuotaOut
    note_id: str = Field(
        pattern=NOTE_ID_PATTERN,
        description="Identificador opaco de la nota para POST /voice-drafts/{note_id}/outcome",
    )


# --- spec 003: voice draft outcome (data-model.md › 5) -----------------------------------------

CorrectableField = Literal[
    "kind", "account", "to_account", "amount", "date", "description", "category"
]


class VoiceDraftOutcomeIn(ApiModel):
    """data-model.md › VoiceDraftOutcome.outcome, VoiceDraftOutcome.corrected_fields."""

    outcome: Literal["confirmed", "discarded"]
    corrected_fields: list[CorrectableField] = Field(max_length=7)

    @model_validator(mode="after")
    def _consistent(self) -> VoiceDraftOutcomeIn:
        if len(set(self.corrected_fields)) != len(self.corrected_fields):
            raise ValueError("corrected_fields must not repeat")
        if self.outcome == "discarded" and self.corrected_fields:
            raise ValueError("a discarded draft has no corrected fields")
        return self
