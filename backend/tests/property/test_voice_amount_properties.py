"""data-model.md › VoiceDraft.amount: exact or missing, never rounded (constitution I, FR-009)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finanzas.domain.accounts import Account
from finanzas.domain.money import MAX_AMOUNT, Currency, Money
from finanzas.domain.voice import (
    Interpretation,
    InterpretedKind,
    VoiceMissingField,
    VoiceNotice,
    build_context,
    build_draft,
)

pytestmark = pytest.mark.property

currencies = st.sampled_from(Currency.supported())


def _draft_for(amount: str, currency: Currency) -> tuple[str | None, tuple[VoiceNotice, ...]]:
    account = Account.create(
        id=UUID("0193a000-0000-7000-8000-000000000101"),
        user_id=UUID("0193a000-0000-7000-8000-000000000001"),
        name="Cuenta",
        type="savings",
        currency=currency.code,
        initial_balance="0",
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    context = build_context(today=date(2026, 12, 2), accounts=[account], categories=[])
    draft = build_draft(
        Interpretation(
            kind=InterpretedKind.EXPENSE,
            account_ref="a1",
            from_account_ref=None,
            to_account_ref=None,
            category_ref=None,
            amount=amount,
            date=None,
            description=None,
        ),
        context,
    )
    if draft.amount is None:
        assert VoiceMissingField.AMOUNT in draft.missing_fields
    return draft.amount, draft.notices


@given(currency=currencies, data=st.data())
def test_valid_amounts_are_kept_exactly(currency: Currency, data: st.DataObject) -> None:
    max_minor = int(MAX_AMOUNT.scaleb(currency.exponent))
    minor = data.draw(st.integers(1, max_minor))
    expected = Money.from_minor(minor, currency)

    amount, notices = _draft_for(str(expected.amount), currency)

    assert amount is not None
    assert Decimal(amount) == expected.amount
    assert VoiceNotice.INVALID_AMOUNT not in notices


@given(currency=currencies, data=st.data())
def test_extra_decimals_are_never_rounded(currency: Currency, data: st.DataObject) -> None:
    whole = data.draw(st.integers(0, 10**9))
    extra = data.draw(st.integers(1, 9))
    raw = f"{whole}.{'0' * currency.exponent}{extra}"

    amount, notices = _draft_for(raw, currency)

    assert amount is None
    assert VoiceNotice.INVALID_AMOUNT in notices


@given(currency=currencies, value=st.integers(-(10**12), 0))
def test_non_positive_amounts_are_invalid(currency: Currency, value: int) -> None:
    amount, notices = _draft_for(str(value), currency)

    assert amount is None
    assert VoiceNotice.INVALID_AMOUNT in notices
