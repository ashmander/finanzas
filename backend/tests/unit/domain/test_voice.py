"""Domain rules of the voice draft (data-model.md › InterpretationContext, VoiceDraft)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import pytest

from finanzas.domain.accounts import Account
from finanzas.domain.categories import Category, CategoryKind
from finanzas.domain.voice import (
    UNKNOWN_ACCOUNT_REF,
    ContextAccount,
    Interpretation,
    InterpretationContext,
    InterpretedKind,
    VoiceDraftKind,
    VoiceMissingField,
    VoiceNotice,
    build_context,
    build_draft,
    drop_ambiguous_accounts,
)

NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
TODAY = date(2026, 12, 2)
ANA = UUID("0193a000-0000-7000-8000-000000000001")


def account(name: str, currency: str = "COP", n: int = 1, *, archived: bool = False) -> Account:
    acc = Account.create(
        id=UUID(f"0193a000-0000-7000-8000-0000000001{n:02d}"),
        user_id=ANA,
        name=name,
        type="savings",
        currency=currency,
        initial_balance="0",
        created_at=NOW,
    )
    return acc.archived() if archived else acc


def category(name: str, kind: str, n: int) -> Category:
    return Category(
        id=UUID(f"0193a000-0000-7000-8000-0000000002{n:02d}"),
        user_id=None,
        name=name,
        kind=CategoryKind(kind),
    )


NU = account("Nu", n=1)
BANCOLOMBIA = account("Bancolombia", n=2)
WALLET_USD = account("Wallet USD", "USD", n=3)
OLD = account("Vieja", n=4, archived=True)
FOOD = category("Alimentación", "expense", 1)
SALARY = category("Salario", "income", 2)


def ctx(*accounts: Account) -> InterpretationContext:
    return build_context(
        today=TODAY, accounts=accounts or (NU, BANCOLOMBIA), categories=(FOOD, SALARY)
    )


def interp(kind: InterpretedKind = InterpretedKind.EXPENSE, **fields: str | None) -> Interpretation:
    values: dict[str, str | None] = {
        "account_ref": None,
        "from_account_ref": None,
        "to_account_ref": None,
        "category_ref": None,
        "amount": None,
        "date": None,
        "description": None,
    }
    values.update(fields)
    return Interpretation(kind=kind, **values)


# --- InterpretationContext (T004) --------------------------------------------------------


def test_context_uses_short_refs_and_only_active_accounts() -> None:
    context = build_context(today=TODAY, accounts=(NU, OLD, BANCOLOMBIA), categories=(FOOD,))

    assert [(a.ref, a.name, a.currency) for a in context.accounts] == [
        ("a1", "Nu", "COP"),
        ("a2", "Bancolombia", "COP"),
    ]
    assert [(c.ref, c.name, c.kind) for c in context.categories] == [
        ("c1", "Alimentación", CategoryKind.EXPENSE)
    ]
    assert context.today == TODAY


def test_context_resolves_refs_privately() -> None:
    context = build_context(today=TODAY, accounts=(NU,), categories=(FOOD,))

    assert context.account_id("a1") == NU.id
    assert context.category_id("c1") == FOOD.id
    assert context.account_id("a9") is None
    assert context.account_id(None) is None
    # Internal IDs never leak through the serializable parts of the context.
    assert str(NU.id) not in repr(context)


def test_context_hints_are_account_and_category_names() -> None:
    context = build_context(today=TODAY, accounts=(NU, BANCOLOMBIA), categories=(FOOD, SALARY))

    assert context.hints == ("Nu", "Bancolombia", "Alimentación", "Salario")


# --- build_draft: gasto / ingreso (T021) -------------------------------------------------


def test_expense_draft_resolves_account_amount_and_date() -> None:
    draft = build_draft(
        interp(account_ref="a1", amount="50000", date="2026-12-01", description="Rappi"),
        ctx(),
    )

    assert draft.kind is VoiceDraftKind.EXPENSE
    assert draft.account_id == NU.id
    assert draft.amount == "50000.00"
    assert draft.currency == "COP"
    assert draft.transaction_date == date(2026, 12, 1)
    assert draft.description == "Rappi"
    assert draft.missing_fields == ()
    assert draft.notices == ()
    assert draft.confirmable


def test_income_draft_defaults_date_to_today() -> None:
    draft = build_draft(
        interp(InterpretedKind.INCOME, account_ref="a2", amount="3200000", category_ref="c2"),
        ctx(),
    )

    assert draft.kind is VoiceDraftKind.INCOME
    assert draft.account_id == BANCOLOMBIA.id
    assert draft.transaction_date == TODAY
    assert draft.category_id == SALARY.id
    assert draft.confirmable


def test_category_of_the_wrong_kind_is_dropped() -> None:
    draft = build_draft(interp(account_ref="a1", amount="10000", category_ref="c2"), ctx())

    assert draft.category_id is None
    assert draft.confirmable


def test_unknown_category_ref_is_dropped() -> None:
    draft = build_draft(interp(account_ref="a1", amount="10000", category_ref="c9"), ctx())

    assert draft.category_id is None


def test_category_of_the_right_kind_is_kept() -> None:
    draft = build_draft(interp(account_ref="a1", amount="10000", category_ref="c1"), ctx())

    assert draft.category_id == FOOD.id


def test_future_date_is_kept_but_blocks_confirmation() -> None:
    draft = build_draft(interp(account_ref="a1", amount="10000", date="2026-12-03"), ctx())

    assert draft.transaction_date == date(2026, 12, 3)
    assert draft.notices == (VoiceNotice.FUTURE_DATE,)
    assert not draft.confirmable


def test_unparseable_date_falls_back_to_today() -> None:
    draft = build_draft(interp(account_ref="a1", amount="10000", date="ayer"), ctx())

    assert draft.transaction_date == TODAY


def test_amount_with_too_many_decimals_is_missing_not_rounded() -> None:
    draft = build_draft(interp(account_ref="a1", amount="10.505"), ctx())

    assert draft.amount is None
    assert VoiceMissingField.AMOUNT in draft.missing_fields
    assert VoiceNotice.INVALID_AMOUNT in draft.notices
    assert not draft.confirmable


def test_non_positive_amount_is_invalid() -> None:
    for raw in ("0", "-5000", "abc"):
        draft = build_draft(interp(account_ref="a1", amount=raw), ctx())
        assert draft.amount is None, raw
        assert VoiceNotice.INVALID_AMOUNT in draft.notices, raw


def test_description_is_trimmed_and_capped() -> None:
    draft = build_draft(
        interp(account_ref="a1", amount="1000", description="  " + "x" * 200 + "  "), ctx()
    )

    assert draft.description == "x" * 140

    blank = build_draft(interp(account_ref="a1", amount="1000", description="   "), ctx())
    assert blank.description is None


def test_missing_account_and_amount_are_reported() -> None:
    draft = build_draft(interp(), ctx())

    assert draft.account_id is None
    assert draft.amount is None
    assert draft.currency is None
    assert draft.missing_fields == (VoiceMissingField.ACCOUNT, VoiceMissingField.AMOUNT)
    assert not draft.confirmable


def test_amount_without_account_is_kept_as_exact_decimal() -> None:
    draft = build_draft(interp(amount="30000"), ctx())

    assert draft.amount == "30000"
    assert draft.currency is None
    assert draft.missing_fields == (VoiceMissingField.ACCOUNT,)


def test_amount_without_account_is_plain_and_bounded() -> None:
    assert build_draft(interp(amount="1e5"), ctx()).amount == "100000"
    for raw in ("1.00001", "1e15"):
        draft = build_draft(interp(amount=raw), ctx())
        assert draft.amount is None, raw
        assert VoiceNotice.INVALID_AMOUNT in draft.notices, raw


# --- build_draft: aclaración (T041, US3) -------------------------------------------------


def test_several_accounts_and_none_mentioned_leaves_account_missing() -> None:  # US3-1
    draft = build_draft(interp(amount="30000", description="almuerzo"), ctx(NU, BANCOLOMBIA))

    assert draft.kind is VoiceDraftKind.EXPENSE
    assert draft.account_id is None
    assert draft.amount == "30000"
    assert draft.missing_fields == (VoiceMissingField.ACCOUNT,)
    assert not draft.confirmable


def test_single_active_account_is_proposed_when_none_mentioned() -> None:  # US3-4
    draft = build_draft(interp(amount="30000", description="almuerzo"), ctx(NU, OLD))

    assert draft.account_id == NU.id
    assert draft.currency == "COP"
    assert draft.amount == "30000.00"
    assert draft.missing_fields == ()
    assert draft.confirmable


def test_single_account_uses_its_currency_for_the_amount() -> None:
    draft = build_draft(interp(amount="10.505"), ctx(WALLET_USD))

    assert draft.account_id == WALLET_USD.id
    assert draft.amount is None
    assert VoiceNotice.INVALID_AMOUNT in draft.notices


def test_missing_amount_is_reported() -> None:  # US3-2
    draft = build_draft(interp(account_ref="a1"), ctx())

    assert draft.missing_fields == (VoiceMissingField.AMOUNT,)
    assert VoiceNotice.INVALID_AMOUNT not in draft.notices
    assert not draft.confirmable


@pytest.mark.parametrize("ref", ["a9", UNKNOWN_ACCOUNT_REF])
def test_unknown_or_archived_account_is_missing_even_with_one_account(ref: str) -> None:
    # The archived "Vieja" is not in the context; the interpreter marks it as unknown.
    draft = build_draft(interp(account_ref=ref, amount="30000"), ctx(NU, OLD))

    assert draft.account_id is None
    assert draft.missing_fields == (VoiceMissingField.ACCOUNT,)
    assert not draft.confirmable


def test_unsupported_note_has_no_kind_and_explains() -> None:  # US3-3
    draft = build_draft(interp(InterpretedKind.UNSUPPORTED, account_ref="a1"), ctx())

    assert draft.kind is None
    assert draft.account_id is None
    assert draft.notices == (VoiceNotice.UNSUPPORTED_INTENT,)
    assert not draft.confirmable


def test_multiple_movements_have_no_kind_and_ask_for_one_note_each() -> None:
    draft = build_draft(interp(InterpretedKind.MULTIPLE, amount="30000"), ctx(NU))

    assert draft.kind is None
    assert draft.amount is None
    assert draft.notices == (VoiceNotice.MULTIPLE_ENTRIES,)
    assert not draft.confirmable


# --- build_draft: transferencia (T037, US2) ----------------------------------------------

BANCOLOMBIA_TO_NU = {"from_account_ref": "a2", "to_account_ref": "a1"}


def test_transfer_resolves_source_destination_and_amount() -> None:  # US2-1
    draft = build_draft(
        interp(InterpretedKind.TRANSFER, **BANCOLOMBIA_TO_NU, amount="200000", category_ref="c1"),
        ctx(),
    )

    assert draft.kind is VoiceDraftKind.TRANSFER
    assert draft.from_account_id == BANCOLOMBIA.id
    assert draft.to_account_id == NU.id
    assert draft.account_id is None
    assert draft.category_id is None  # transfers have no category
    assert draft.amount == "200000.00"
    assert draft.currency == "COP"
    assert draft.transaction_date == TODAY
    assert draft.missing_fields == ()
    assert draft.notices == ()
    assert draft.confirmable


def test_transfer_between_currencies_proposes_no_accounts() -> None:  # US2-2
    draft = build_draft(
        interp(InterpretedKind.TRANSFER, from_account_ref="a1", to_account_ref="a2", amount="100"),
        ctx(NU, WALLET_USD),
    )

    assert draft.kind is VoiceDraftKind.TRANSFER
    assert draft.from_account_id is None
    assert draft.to_account_id is None
    assert draft.currency is None
    assert draft.amount == "100"
    assert draft.notices == (VoiceNotice.CURRENCY_MISMATCH,)
    assert draft.missing_fields == (VoiceMissingField.FROM_ACCOUNT, VoiceMissingField.TO_ACCOUNT)
    assert not draft.confirmable


def test_transfer_to_the_same_account_keeps_only_the_source() -> None:
    draft = build_draft(
        interp(InterpretedKind.TRANSFER, from_account_ref="a1", to_account_ref="a1", amount="5000"),
        ctx(),
    )

    assert draft.from_account_id == NU.id
    assert draft.to_account_id is None
    assert draft.notices == (VoiceNotice.SAME_ACCOUNT,)
    assert draft.missing_fields == (VoiceMissingField.TO_ACCOUNT,)
    assert not draft.confirmable


def test_transfer_amount_uses_the_source_currency() -> None:
    other_usd = account("Ahorro USD", "USD", n=5)
    draft = build_draft(
        interp(InterpretedKind.TRANSFER, from_account_ref="a1", to_account_ref="a2", amount="10.5"),
        ctx(WALLET_USD, other_usd),
    )

    assert draft.amount == "10.50"
    assert draft.currency == "USD"
    assert draft.confirmable


def test_transfer_with_missing_parts_reports_each() -> None:
    draft = build_draft(interp(InterpretedKind.TRANSFER, to_account_ref="a1"), ctx(NU))

    # No single-account default for transfers: the source stays missing.
    assert draft.from_account_id is None
    assert draft.to_account_id == NU.id
    assert draft.missing_fields == (VoiceMissingField.FROM_ACCOUNT, VoiceMissingField.AMOUNT)


def test_transfer_with_unknown_account_is_missing() -> None:
    draft = build_draft(
        interp(InterpretedKind.TRANSFER, from_account_ref=UNKNOWN_ACCOUNT_REF, to_account_ref="a1"),
        ctx(),
    )

    assert draft.from_account_id is None
    assert VoiceMissingField.FROM_ACCOUNT in draft.missing_fields


def test_transfer_future_date_and_invalid_amount_block_confirmation() -> None:
    draft = build_draft(
        interp(InterpretedKind.TRANSFER, **BANCOLOMBIA_TO_NU, amount="1.001", date="2026-12-09"),
        ctx(),
    )

    assert draft.amount is None
    assert draft.notices == (VoiceNotice.INVALID_AMOUNT, VoiceNotice.FUTURE_DATE)
    assert not draft.confirmable


# --- spec 003 US4: an account the note does not tell apart stays missing ----------------------


def _ambiguity_context(*names: str) -> InterpretationContext:
    accounts = [ContextAccount(f"b{i}", n, "COP") for i, n in enumerate(names, 1)]
    return InterpretationContext.of(
        today=date(2026, 12, 2),
        accounts=accounts,
        categories=[],
        account_ids={a.ref: uuid4() for a in accounts},
        category_ids={},
    )


def _expense(account_ref: str | None) -> Interpretation:
    return Interpretation(
        kind=InterpretedKind.EXPENSE,
        account_ref=account_ref,
        from_account_ref=None,
        to_account_ref=None,
        category_ref=None,
        amount="60000",
        date=None,
        description=None,
    )


@pytest.mark.parametrize(
    ("names", "transcript", "chosen", "expected"),
    [
        # Only the shared word was said: two candidates → missing (eval case 43).
        (("Bancolombia Ahorros", "Bancolombia Corriente"), "pagué con Bancolombia", "b1", None),
        # Something that tells them apart was said, accents and case aside.
        (("Bancolombia Ahorros", "Bancolombia Corriente"), "con la de AHORROS", "b1", "b1"),
        (("Nu", "Nu Cajita"), "pagué con la Nu", "b1", "b1"),  # named in full
        (("Nu", "Nu Cajita"), "pagué con la Nu", "b2", None),  # "cajita" never said
        # Misheard name, nothing shared with another account: the model's match stands.
        (("Nu", "Bancolombia"), "pagué con la Nube", "b1", "b1"),
        (("Nu", "Bancolombia"), "pagué algo", None, None),
        (("Nu", "Bancolombia"), "con una cuenta nueva", "unknown", "unknown"),
        # Filler words are not names: "de" in both does not make them ambiguous.
        (
            ("Cuenta de Nequi", "Cuenta de Daviplata"),
            "pagué 20 mil de almuerzo con Neki",
            "b1",
            "b1",
        ),
        (("Tarjeta de crédito", "Cuenta de ahorros"), "pagué 30 mil de taxi con la TC", "b1", "b1"),
        # Close enough to the distinguishing word (plural, misheard): the model's pick stands.
        (("Bancolombia Ahorros", "Bancolombia Corriente"), "con bancolombia ahorro", "b1", "b1"),
        (("Cuenta Nequi", "Cuenta Daviplata"), "con la cuenta Neki", "b1", "b1"),
        (("Cuenta Nequi", "Cuenta Daviplata"), "con la cuenta", "b1", None),
    ],
)
def test_drop_ambiguous_accounts(
    names: tuple[str, ...], transcript: str, chosen: str | None, expected: str | None
) -> None:
    context = _ambiguity_context(*names)

    result = drop_ambiguous_accounts(_expense(chosen), transcript, context)

    assert result.account_ref == expected


def test_drop_ambiguous_accounts_checks_both_transfer_ends() -> None:
    context = _ambiguity_context("Bancolombia Ahorros", "Bancolombia Corriente", "Nu")
    transfer = Interpretation(
        kind=InterpretedKind.TRANSFER,
        account_ref=None,
        from_account_ref="b2",
        to_account_ref="b3",
        category_ref=None,
        amount="1000",
        date=None,
        description=None,
    )

    result = drop_ambiguous_accounts(transfer, "pasé mil de Bancolombia a la Nu", context)

    assert (result.from_account_ref, result.to_account_ref) == (None, "b3")
