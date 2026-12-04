from datetime import UTC, date, datetime
from uuid import UUID

import pytest

from finanzas.domain.accounts import Account
from finanzas.domain.categories import Category, CategoryKind, normalize_category_name
from finanzas.domain.errors import (
    AccountArchivedError,
    AlreadyVoidedError,
    AmountOutOfRangeError,
    CategoryKindMismatchError,
    FutureDateError,
    InvalidAmountError,
    InvalidCategoryError,
    InvalidTransactionError,
    NotVoidableError,
)
from finanzas.domain.money import Money
from finanzas.domain.transactions import Transaction, TransactionKind

NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
TODAY = date(2026, 12, 2)
USER_ID = UUID("0193a000-0000-7000-8000-000000000001")
TX_ID = UUID("0193a000-0000-7000-8000-0000000000b1")
REV_ID = UUID("0193a000-0000-7000-8000-0000000000b2")


def make_account(currency: str = "COP") -> Account:
    return Account.create(
        id=UUID("0193a000-0000-7000-8000-0000000000a1"),
        user_id=USER_ID,
        name="Efectivo",
        type="cash",
        currency=currency,
        initial_balance=None,
        created_at=NOW,
    )


FOOD = Category(
    id=UUID("0193a000-0000-7000-8000-0000000000c1"),
    user_id=None,
    name="Alimentación",
    kind=CategoryKind.EXPENSE,
)
SALARY = Category(
    id=UUID("0193a000-0000-7000-8000-0000000000c2"),
    user_id=None,
    name="Salario",
    kind=CategoryKind.INCOME,
)


def record(
    kind: str = "expense",
    amount: str = "25500",
    *,
    account: Account | None = None,
    transaction_date: date | None = None,
    description: str | None = "Mercado",
    category: Category | None = None,
) -> Transaction:
    return Transaction.record(
        id=TX_ID,
        account=account or make_account(),
        kind=kind,
        amount=amount,
        transaction_date=transaction_date,
        today=TODAY,
        description=description,
        category=category,
        recorded_at=NOW,
    )


class TestCategory:
    def test_system_category(self) -> None:
        assert FOOD.is_system
        assert FOOD.has_name("ALIMENTACIÓN")

    def test_name_is_trimmed_and_limited(self) -> None:
        assert normalize_category_name("  Mascotas ") == "Mascotas"
        for bad in ("", "  ", "x" * 41):
            with pytest.raises(InvalidCategoryError):
                normalize_category_name(bad)

    def test_create_own_category(self) -> None:
        category = Category.create(id=TX_ID, user_id=USER_ID, name=" Mascotas ", kind="expense")
        assert (category.name, category.kind, category.is_system) == (
            "Mascotas",
            CategoryKind.EXPENSE,
            False,
        )

    def test_rejects_unknown_kind(self) -> None:
        with pytest.raises(InvalidCategoryError) as exc:
            Category.create(id=TX_ID, user_id=USER_ID, name="X", kind="transfer_in")
        assert exc.value.field == "kind"


class TestRecord:
    def test_expense_is_negative(self) -> None:
        tx = record("expense", "25500", category=FOOD)
        assert tx.kind is TransactionKind.EXPENSE
        assert tx.amount == Money.of("25500", "COP")
        assert tx.signed_amount == Money.of("-25500", "COP")
        assert tx.currency.code == "COP"
        assert tx.account_id == make_account().id
        assert tx.user_id == USER_ID
        assert tx.category_id == FOOD.id
        assert tx.transaction_date == TODAY  # default: today in the user's timezone

    def test_income_is_positive(self) -> None:
        tx = record("income", "3000000", category=SALARY, description=None)
        assert tx.signed_amount == Money.of("3000000", "COP")
        assert tx.description is None

    @pytest.mark.parametrize("amount", ["0", "0.00", "-10", ""])
    def test_rejects_non_positive_amount(self, amount: str) -> None:
        with pytest.raises(InvalidAmountError) as exc:
            record(amount=amount)
        assert exc.value.field == "amount"

    def test_rejects_excess_decimals_for_account_currency(self) -> None:
        with pytest.raises(InvalidAmountError) as exc:
            record(amount="10.001")
        assert exc.value.field == "amount"
        with pytest.raises(InvalidAmountError):
            record(amount="10.5", account=make_account("JPY"))

    def test_rejects_amount_out_of_range(self) -> None:
        with pytest.raises(AmountOutOfRangeError):
            record(amount="1000000000000")

    def test_accepts_max_amount(self) -> None:
        assert (
            record(amount="999999999999.99").amount.amount
            == Money.of("999999999999.99", "COP").amount
        )

    def test_rejects_future_date(self) -> None:
        with pytest.raises(FutureDateError) as exc:
            record(transaction_date=date(2026, 12, 3))
        assert exc.value.field == "transaction_date"

    def test_accepts_past_date(self) -> None:
        assert record(transaction_date=date(2026, 11, 1)).transaction_date == date(2026, 11, 1)

    def test_rejects_archived_account(self) -> None:
        with pytest.raises(AccountArchivedError) as exc:
            record(account=make_account().archived())
        assert exc.value.field == "account_id"

    def test_description_required_without_category(self) -> None:
        for description in (None, "", "   "):
            with pytest.raises(InvalidTransactionError) as exc:
                record(description=description, category=None)
            assert exc.value.field == "description"

    def test_description_optional_with_category(self) -> None:
        assert record(description="  ", category=FOOD).description is None

    def test_description_is_trimmed_and_limited(self) -> None:
        assert record(description="  Mercado  ").description == "Mercado"
        with pytest.raises(InvalidTransactionError):
            record(description="x" * 201)

    def test_category_kind_must_match(self) -> None:
        with pytest.raises(CategoryKindMismatchError) as exc:
            record("income", category=FOOD)
        assert exc.value.field == "category_id"

    @pytest.mark.parametrize("kind", ["transfer_in", "transfer_out", "reversal", "loan"])
    def test_only_income_or_expense_can_be_recorded(self, kind: str) -> None:
        with pytest.raises(InvalidTransactionError) as exc:
            record(kind)
        assert exc.value.field == "kind"


class TestReverse:
    def test_reversal_is_opposite_with_same_date(self) -> None:
        original = record("expense", "25500", transaction_date=date(2026, 11, 20))
        later = datetime(2026, 12, 5, tzinfo=UTC)
        reversal = original.reverse(
            id=REV_ID, account=make_account(), recorded_at=later, already_voided=False
        )
        assert reversal.kind is TransactionKind.REVERSAL
        assert reversal.reverses_id == original.id
        assert reversal.amount == original.amount
        assert reversal.signed_amount == -original.signed_amount
        assert reversal.transaction_date == original.transaction_date
        assert reversal.recorded_at == later
        assert reversal.account_id == original.account_id
        assert reversal.category_id is None

    def test_cannot_void_twice(self) -> None:
        with pytest.raises(AlreadyVoidedError):
            record().reverse(
                id=REV_ID, account=make_account(), recorded_at=NOW, already_voided=True
            )

    def test_reversal_cannot_be_voided(self) -> None:
        reversal = record().reverse(
            id=REV_ID, account=make_account(), recorded_at=NOW, already_voided=False
        )
        with pytest.raises(NotVoidableError):
            reversal.reverse(
                id=TX_ID, account=make_account(), recorded_at=NOW, already_voided=False
            )

    def test_transfer_leg_cannot_be_voided_alone(self) -> None:
        leg = Transaction(
            id=TX_ID,
            user_id=USER_ID,
            account_id=make_account().id,
            kind=TransactionKind.TRANSFER_OUT,
            amount=Money.of("100", "COP"),
            signed_amount=Money.of("-100", "COP"),
            transaction_date=TODAY,
            recorded_at=NOW,
            description=None,
            category_id=None,
            transfer_id=UUID("0193a000-0000-7000-8000-0000000000d1"),
            reverses_id=None,
        )
        with pytest.raises(NotVoidableError):
            leg.reverse(id=REV_ID, account=make_account(), recorded_at=NOW, already_voided=False)

    def test_cannot_void_on_archived_account(self) -> None:
        with pytest.raises(AccountArchivedError):
            record().reverse(
                id=REV_ID, account=make_account().archived(), recorded_at=NOW, already_voided=False
            )
