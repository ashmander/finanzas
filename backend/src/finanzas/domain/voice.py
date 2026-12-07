"""Voice notes → movement drafts (feature 002, data-model.md › InterpretationContext,
Interpretation, VoiceDraft; research.md R5).

The interpreter (an LLM) only proposes; these rules decide. A draft is never persisted and
never registered without the user's confirmation, which goes through the 001 use cases.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from enum import StrEnum
from types import MappingProxyType
from uuid import UUID

from finanzas.domain.accounts import Account
from finanzas.domain.categories import Category, CategoryKind
from finanzas.domain.errors import AmountOutOfRangeError, InvalidAmountError
from finanzas.domain.money import MAX_AMOUNT, Money

DESCRIPTION_MAX_LENGTH = 140
MAX_DECIMALS = 4  # most decimals any supported currency could need; the account decides
# The note names an account that is not in the context (e.g. an archived one): never resolved,
# so it stays missing instead of falling back to the only active account (spec US3).
UNKNOWN_ACCOUNT_REF = "unknown"


class InterpretedKind(StrEnum):
    """data-model.md › Interpretation.kind"""

    EXPENSE = "expense"
    INCOME = "income"
    TRANSFER = "transfer"
    UNSUPPORTED = "unsupported"
    MULTIPLE = "multiple"


class VoiceDraftKind(StrEnum):
    """data-model.md › VoiceDraft.kind (null when the note is not a supported movement)."""

    EXPENSE = "expense"
    INCOME = "income"
    TRANSFER = "transfer"


class VoiceMissingField(StrEnum):
    """data-model.md › VoiceDraft.missing_fields"""

    ACCOUNT = "account"
    FROM_ACCOUNT = "from_account"
    TO_ACCOUNT = "to_account"
    AMOUNT = "amount"


class VoiceNotice(StrEnum):
    """data-model.md › VoiceDraft.notices — every notice blocks confirmation."""

    UNSUPPORTED_INTENT = "unsupported_intent"
    MULTIPLE_ENTRIES = "multiple_entries"
    FUTURE_DATE = "future_date"
    CURRENCY_MISMATCH = "currency_mismatch"
    SAME_ACCOUNT = "same_account"
    INVALID_AMOUNT = "invalid_amount"


# --- Context sent to the interpreter (FR-012) ----------------------------------------------


@dataclass(frozen=True, slots=True)
class ContextAccount:
    ref: str
    name: str
    currency: str


@dataclass(frozen=True, slots=True)
class ContextCategory:
    ref: str
    name: str
    kind: CategoryKind


@dataclass(frozen=True, slots=True)
class InterpretationContext:
    """data-model.md › InterpretationContext.today, .accounts, .categories.

    Only short refs (`a1`, `c1`) leave the backend; the ref → UUID maps stay private.
    """

    today: date
    accounts: tuple[ContextAccount, ...]
    categories: tuple[ContextCategory, ...]
    _account_ids: Mapping[str, UUID] = field(repr=False, compare=False)
    _category_ids: Mapping[str, UUID] = field(repr=False, compare=False)

    @classmethod
    def of(
        cls,
        *,
        today: date,
        accounts: Sequence[ContextAccount],
        categories: Sequence[ContextCategory],
        account_ids: Mapping[str, UUID],
        category_ids: Mapping[str, UUID],
    ) -> InterpretationContext:
        return cls(
            today=today,
            accounts=tuple(accounts),
            categories=tuple(categories),
            _account_ids=MappingProxyType(dict(account_ids)),
            _category_ids=MappingProxyType(dict(category_ids)),
        )

    @property
    def account_refs(self) -> tuple[str, ...]:
        return tuple(a.ref for a in self.accounts)

    @property
    def category_refs(self) -> tuple[str, ...]:
        return tuple(c.ref for c in self.categories)

    @property
    def hints(self) -> tuple[str, ...]:
        """Names that help the speech-to-text recognize "Nu", "Bancolombia"..."""
        names = [a.name for a in self.accounts] + [c.name for c in self.categories]
        return tuple(dict.fromkeys(names))

    def account(self, ref: str | None) -> ContextAccount | None:
        return next((a for a in self.accounts if a.ref == ref), None)

    def category(self, ref: str | None) -> ContextCategory | None:
        return next((c for c in self.categories if c.ref == ref), None)

    def account_id(self, ref: str | None) -> UUID | None:
        return self._account_ids.get(ref) if ref else None

    def category_id(self, ref: str | None) -> UUID | None:
        return self._category_ids.get(ref) if ref else None


def build_context(
    *, today: date, accounts: Iterable[Account], categories: Iterable[Category]
) -> InterpretationContext:
    """Context from the user's ACTIVE accounts and visible categories (FR-005)."""
    active = [a for a in accounts if a.is_active]
    cats = list(categories)
    return InterpretationContext.of(
        today=today,
        accounts=[
            ContextAccount(f"a{i}", a.name, a.currency.code) for i, a in enumerate(active, 1)
        ],
        categories=[ContextCategory(f"c{i}", c.name, c.kind) for i, c in enumerate(cats, 1)],
        account_ids={f"a{i}": a.id for i, a in enumerate(active, 1)},
        category_ids={f"c{i}": c.id for i, c in enumerate(cats, 1)},
    )


# --- Interpreter output ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Interpretation:
    """data-model.md › Interpretation.* — raw proposal, validated against a strict schema."""

    kind: InterpretedKind
    account_ref: str | None
    from_account_ref: str | None
    to_account_ref: str | None
    category_ref: str | None
    amount: str | None
    date: str | None
    description: str | None


# Words that never tell two accounts apart: "Cuenta de Nequi" and "Cuenta de Daviplata"
# share "de", and a note saying "de" names neither.
_FILLER_WORDS = frozenset(
    {
        "a",
        "al",
        "con",
        "de",
        "del",
        "el",
        "en",
        "la",
        "las",
        "lo",
        "los",
        "mi",
        "mis",
        "para",
        "por",
        "su",
        "sus",
        "tu",
        "tus",
        "un",
        "una",
        "y",
    }
)
# A said word this close to a distinguishing word names it ("ahorro" → "ahorros",
# "neki" → "nequi"): the code only overrides the model when nothing comes close.
_SIMILAR_WORD_RATIO = 0.6


def _words(text: str) -> frozenset[str]:
    """Lowercase words without accents or filler: "Bancolombia Ahorros" → {"bancolombia",
    "ahorros"}."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return frozenset(re.findall(r"[a-z0-9]+", plain)) - _FILLER_WORDS


def _resembles_any(words: frozenset[str], said: frozenset[str]) -> bool:
    return any(
        SequenceMatcher(None, word, spoken).ratio() >= _SIMILAR_WORD_RATIO
        for word in words
        for spoken in said
    )


def _is_ambiguous(ref: str | None, said: frozenset[str], context: InterpretationContext) -> bool:
    """The note only names what the chosen account shares with another one (spec 003 US4).

    "con Bancolombia" when the user has "Bancolombia Ahorros" and "Bancolombia Corriente":
    "bancolombia" is in both names and nothing close to "ahorros" or "corriente" was said.
    """
    chosen = context.account(ref)
    if chosen is None:
        return False
    name = _words(chosen.name)
    if name <= said:
        return False  # named in full
    for other in context.accounts:
        shared = name & _words(other.name)
        if other.ref != ref and shared & said and not _resembles_any(name - shared, said):
            return True
    return False


def drop_ambiguous_accounts(
    interpretation: Interpretation, transcript: str, context: InterpretationContext
) -> Interpretation:
    """Rule in code, not only in the prompt: the model picked one of two similar accounts in
    some eval runs (case 43). An ambiguous account stays missing, so the user chooses it."""
    said = _words(transcript)

    def keep(ref: str | None) -> str | None:
        return None if _is_ambiguous(ref, said, context) else ref

    return replace(
        interpretation,
        account_ref=keep(interpretation.account_ref),
        from_account_ref=keep(interpretation.from_account_ref),
        to_account_ref=keep(interpretation.to_account_ref),
    )


# --- Draft -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VoiceDraft:
    """data-model.md › VoiceDraft.* — returned to the client, never persisted."""

    kind: VoiceDraftKind | None
    transaction_date: date
    account_id: UUID | None = None
    from_account_id: UUID | None = None
    to_account_id: UUID | None = None
    amount: str | None = None
    currency: str | None = None
    description: str | None = None
    category_id: UUID | None = None
    missing_fields: tuple[VoiceMissingField, ...] = ()
    notices: tuple[VoiceNotice, ...] = ()

    @property
    def confirmable(self) -> bool:
        """data-model.md › VoiceDraft.confirmable"""
        return self.kind is not None and not self.missing_fields and not self.notices


def build_draft(interpretation: Interpretation, context: InterpretationContext) -> VoiceDraft:
    when, date_notices = _resolve_date(interpretation.date, context.today)
    description = _clean_description(interpretation.description)

    if interpretation.kind in (InterpretedKind.EXPENSE, InterpretedKind.INCOME):
        return _income_or_expense(interpretation, context, when, date_notices, description)
    if interpretation.kind is InterpretedKind.TRANSFER:
        return _transfer(interpretation, context, when, date_notices, description)
    if interpretation.kind is InterpretedKind.MULTIPLE:
        return VoiceDraft(kind=None, transaction_date=when, notices=(VoiceNotice.MULTIPLE_ENTRIES,))

    return VoiceDraft(kind=None, transaction_date=when, notices=(VoiceNotice.UNSUPPORTED_INTENT,))


def _resolve_account(ref: str | None, context: InterpretationContext) -> ContextAccount | None:
    """The mentioned account, or the only active one when none was mentioned (spec US3-4).

    A ref that is not in the context (`UNKNOWN_ACCOUNT_REF` for an archived or nonexistent
    account the note names) is missing, never replaced: the user has to pick (FR-005).
    """
    if ref is None and len(context.accounts) == 1:
        return context.accounts[0]
    return context.account(ref)


def _income_or_expense(
    interpretation: Interpretation,
    context: InterpretationContext,
    when: date,
    date_notices: list[VoiceNotice],
    description: str | None,
) -> VoiceDraft:
    kind = VoiceDraftKind(interpretation.kind.value)
    account = _resolve_account(interpretation.account_ref, context)
    amount, amount_ok = _resolve_amount(
        interpretation.amount, account.currency if account else None
    )

    missing: list[VoiceMissingField] = []
    if account is None:
        missing.append(VoiceMissingField.ACCOUNT)
    if amount is None:
        missing.append(VoiceMissingField.AMOUNT)
    notices = [*([] if amount_ok else [VoiceNotice.INVALID_AMOUNT]), *date_notices]

    category = context.category(interpretation.category_ref)
    category_id = (
        context.category_id(category.ref)
        if category is not None and category.kind.value == kind.value
        else None
    )
    return VoiceDraft(
        kind=kind,
        transaction_date=when,
        account_id=context.account_id(account.ref) if account else None,
        amount=amount,
        currency=account.currency if account else None,
        description=description,
        category_id=category_id,
        missing_fields=tuple(missing),
        notices=tuple(notices),
    )


def _transfer(
    interpretation: Interpretation,
    context: InterpretationContext,
    when: date,
    date_notices: list[VoiceNotice],
    description: str | None,
) -> VoiceDraft:
    """Transfer between the user's own accounts in one currency (spec US2, FR-010 of 001).

    No single-account default: a transfer needs two. Accounts that cannot form a valid
    transfer are not proposed: the user picks them again.
    """
    source = context.account(interpretation.from_account_ref)
    destination = context.account(interpretation.to_account_ref)
    notices: list[VoiceNotice] = []
    if source is not None and destination is not None:
        if source.ref == destination.ref:
            notices.append(VoiceNotice.SAME_ACCOUNT)
            destination = None
        elif source.currency != destination.currency:
            notices.append(VoiceNotice.CURRENCY_MISMATCH)
            source = destination = None

    amount, amount_ok = _resolve_amount(interpretation.amount, source.currency if source else None)
    missing: list[VoiceMissingField] = []
    if source is None:
        missing.append(VoiceMissingField.FROM_ACCOUNT)
    if destination is None:
        missing.append(VoiceMissingField.TO_ACCOUNT)
    if amount is None:
        missing.append(VoiceMissingField.AMOUNT)
    if not amount_ok:
        notices.append(VoiceNotice.INVALID_AMOUNT)

    return VoiceDraft(
        kind=VoiceDraftKind.TRANSFER,
        transaction_date=when,
        from_account_id=context.account_id(source.ref) if source else None,
        to_account_id=context.account_id(destination.ref) if destination else None,
        amount=amount,
        currency=source.currency if source else None,
        description=description,
        missing_fields=tuple(missing),
        notices=(*notices, *date_notices),
    )


def _resolve_amount(raw: str | None, currency: str | None) -> tuple[str | None, bool]:
    """Exact amount as a decimal string, or (None, False) when present but invalid.

    With a known currency the amount must be valid Money (no rounding: constitution I);
    without one it must at least be a positive finite decimal.
    """
    if raw is None or not raw.strip():
        return None, True
    if currency is not None:
        try:
            money = Money.of(raw, currency)
        except (InvalidAmountError, AmountOutOfRangeError):
            return None, False
        return (str(money), True) if money.is_positive() else (None, False)
    try:
        value = Decimal(raw.strip())
    except InvalidOperation:
        return None, False
    if not value.is_finite() or value <= 0 or value > MAX_AMOUNT:
        return None, False
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -MAX_DECIMALS:
        return None, False
    return format(value, "f"), True


def _resolve_date(raw: str | None, today: date) -> tuple[date, list[VoiceNotice]]:
    if not raw:
        return today, []
    try:
        when = date.fromisoformat(raw)
    except ValueError:
        return today, []
    return when, ([VoiceNotice.FUTURE_DATE] if when > today else [])


def _clean_description(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip()[:DESCRIPTION_MAX_LENGTH].strip()
    return cleaned or None
