import pytest
from hypothesis import given
from hypothesis import strategies as st

from finanzas.domain.money import MAX_AMOUNT, Currency, Money

pytestmark = pytest.mark.property

currencies = st.sampled_from(Currency.supported())


def _max_minor(currency: Currency) -> int:
    return int(MAX_AMOUNT.scaleb(currency.exponent))  # int() truncates toward zero


@st.composite
def money(draw: st.DrawFn, currency: Currency | None = None, fraction: int = 1) -> Money:
    cur = currency if currency is not None else draw(currencies)
    bound = _max_minor(cur) // fraction
    return Money.from_minor(draw(st.integers(-bound, bound)), cur)


@st.composite
def same_currency_triple(draw: st.DrawFn) -> tuple[Money, Money, Money]:
    cur = draw(currencies)
    return (
        draw(money(cur, fraction=4)),
        draw(money(cur, fraction=4)),
        draw(money(cur, fraction=4)),
    )


@given(money())
def test_minor_round_trip_is_exact(m: Money) -> None:
    assert Money.from_minor(m.to_minor(), m.currency) == m


@given(money())
def test_string_round_trip_is_exact(m: Money) -> None:
    assert Money.of(str(m), m.currency) == m


@given(same_currency_triple())
def test_addition_is_associative(triple: tuple[Money, Money, Money]) -> None:
    a, b, c = triple
    assert (a + b) + c == a + (b + c)


@given(same_currency_triple())
def test_subtraction_is_addition_of_negation(triple: tuple[Money, Money, Money]) -> None:
    a, b, _ = triple
    assert a - b == a + (-b)


@given(money())
def test_additive_inverse_is_zero(m: Money) -> None:
    assert (m + (-m)).is_zero()
