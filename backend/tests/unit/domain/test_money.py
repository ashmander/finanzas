from decimal import Decimal

import pytest

from finanzas.domain.errors import (
    AmountOutOfRangeError,
    CurrencyMismatchError,
    InvalidAmountError,
    UnsupportedCurrencyError,
)
from finanzas.domain.money import MAX_AMOUNT, Currency, Money

COP = Currency.of("COP")
USD = Currency.of("USD")
JPY = Currency.of("JPY")


class TestCurrency:
    def test_known_currency_has_iso_exponent(self) -> None:
        assert COP.code == "COP"
        assert COP.exponent == 2
        assert JPY.exponent == 0

    @pytest.mark.parametrize("code", ["XXX", "cop", "", "COPS"])
    def test_unsupported_code_is_rejected(self, code: str) -> None:
        with pytest.raises(UnsupportedCurrencyError):
            Currency.of(code)

    def test_supported_includes_cop_and_usd(self) -> None:
        codes = {c.code for c in Currency.supported()}
        assert {"COP", "USD"} <= codes


class TestMoneyConstruction:
    def test_of_parses_decimal_string(self) -> None:
        money = Money.of("25500.00", COP)
        assert money.amount == Decimal("25500.00")
        assert money.currency == COP

    def test_accepts_currency_code(self) -> None:
        assert Money.of("1", "USD").currency == USD

    def test_equal_regardless_of_trailing_zeros(self) -> None:
        assert Money.of("25500", COP) == Money.of("25500.00", COP)

    def test_float_is_rejected(self) -> None:
        with pytest.raises(InvalidAmountError):
            Money.of(1.5, COP)  # type: ignore[arg-type]

    @pytest.mark.parametrize(("amount", "currency"), [("10.001", COP), ("1.5", JPY)])
    def test_more_decimals_than_currency_allows_is_rejected(
        self, amount: str, currency: Currency
    ) -> None:
        with pytest.raises(InvalidAmountError):
            Money.of(amount, currency)

    @pytest.mark.parametrize("amount", ["abc", "", "NaN", "Infinity", "1e3x"])
    def test_non_numeric_is_rejected(self, amount: str) -> None:
        with pytest.raises(InvalidAmountError):
            Money.of(amount, COP)

    def test_max_amount_is_accepted(self) -> None:
        assert Money.of("999999999999.99", COP).amount == MAX_AMOUNT
        assert Money.of("-999999999999.99", COP).amount == -MAX_AMOUNT

    @pytest.mark.parametrize("amount", ["1000000000000.00", "-1000000000000"])
    def test_out_of_range_is_rejected(self, amount: str) -> None:
        with pytest.raises(AmountOutOfRangeError):
            Money.of(amount, COP)

    def test_from_minor_and_to_minor(self) -> None:
        money = Money.from_minor(2_550_000, COP)
        assert money.amount == Decimal("25500.00")
        assert money.to_minor() == 2_550_000
        assert Money.from_minor(150, JPY).amount == Decimal(150)

    def test_str_uses_currency_exponent(self) -> None:
        assert str(Money.of("25500", COP)) == "25500.00"
        assert str(Money.of("-0.5", USD)) == "-0.50"
        assert str(Money.of("150", JPY)) == "150"

    def test_zero(self) -> None:
        zero = Money.zero(COP)
        assert zero.is_zero()
        assert str(zero) == "0.00"


class TestMoneyArithmetic:
    def test_add_and_sub_same_currency(self) -> None:
        a = Money.of("100.50", COP)
        b = Money.of("0.75", COP)
        assert a + b == Money.of("101.25", COP)
        assert a - b == Money.of("99.75", COP)

    def test_neg(self) -> None:
        assert -Money.of("5", COP) == Money.of("-5", COP)

    @pytest.mark.parametrize("op", ["add", "sub"])
    def test_mixed_currencies_are_rejected(self, op: str) -> None:
        a, b = Money.of("1", COP), Money.of("1", USD)
        with pytest.raises(CurrencyMismatchError):
            _ = a + b if op == "add" else a - b

    def test_derived_sums_may_exceed_the_input_limit(self) -> None:
        # The limit validates entered amounts (Money.of); balances and totals are exact sums.
        total = Money.of("999999999999.99", COP) + Money.of("0.01", COP)
        assert total.amount == Decimal("1000000000000.00")
        assert Money.from_minor(10**15, COP).amount == Decimal("10000000000000.00")

    def test_sign_predicates(self) -> None:
        assert Money.of("1", COP).is_positive()
        assert Money.of("-1", COP).is_negative()
        assert not Money.zero(COP).is_positive()
        assert not Money.zero(COP).is_negative()
