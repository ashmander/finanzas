"""Money value objects (data-model.md › Value Objects › Currency, Money).

Amounts are exact `Decimal`s bound to an ISO 4217 currency. Nothing in this module rounds:
an amount with more decimals than the currency allows is rejected (constitution I).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal, InvalidOperation

from finanzas.domain.errors import (
    AmountOutOfRangeError,
    CurrencyMismatchError,
    InvalidAmountError,
    UnsupportedCurrencyError,
)

# ISO 4217 minor-unit exponents of the currencies the app supports.
_SUPPORTED_CURRENCIES: dict[str, int] = {
    "COP": 2,
    "USD": 2,
    "EUR": 2,
    "MXN": 2,
    "JPY": 0,
}

MAX_AMOUNT = Decimal("999999999999.99")


@dataclass(frozen=True, slots=True)
class Currency:
    code: str
    exponent: int

    @classmethod
    def of(cls, code: str) -> Currency:
        exponent = _SUPPORTED_CURRENCIES.get(code)
        if exponent is None:
            raise UnsupportedCurrencyError(field="currency")
        return cls(code, exponent)

    @classmethod
    def supported(cls) -> list[Currency]:
        return [cls(code, exp) for code, exp in sorted(_SUPPORTED_CURRENCIES.items())]

    @property
    def quantum(self) -> Decimal:
        return Decimal(1).scaleb(-self.exponent)


@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal
    currency: Currency

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Decimal) or not self.amount.is_finite():
            raise InvalidAmountError(field="amount")
        canonical = self.amount.quantize(self.currency.quantum, rounding=ROUND_DOWN)
        if canonical != self.amount:
            raise InvalidAmountError(
                "Amount has more decimals than the currency allows", field="amount"
            )
        if canonical.is_zero():
            canonical = abs(canonical)  # avoid "-0.00"
        # Canonical representation: exactly `exponent` decimals (stable str/eq/hash).
        object.__setattr__(self, "amount", canonical)

    # --- constructors -----------------------------------------------------------------------

    @classmethod
    def of(cls, amount: str | Decimal | int, currency: Currency | str) -> Money:
        """Parse an entered amount: |amount| ≤ MAX_AMOUNT, else AmountOutOfRangeError.

        The limit applies to amounts users enter. Derived values (balances, totals) come from
        `from_minor` and arithmetic and are exact sums with no upper limit.
        """
        cur = currency if isinstance(currency, Currency) else Currency.of(currency)
        if isinstance(amount, bool) or not isinstance(amount, str | Decimal | int):
            raise InvalidAmountError(field="amount")
        try:
            value = Decimal(amount.strip()) if isinstance(amount, str) else Decimal(amount)
        except InvalidOperation:
            raise InvalidAmountError(field="amount") from None
        if value.is_finite() and abs(value) > MAX_AMOUNT:
            raise AmountOutOfRangeError(field="amount")
        return cls(value, cur)

    @classmethod
    def zero(cls, currency: Currency | str) -> Money:
        return cls.of(0, currency)

    @classmethod
    def from_minor(cls, minor: int, currency: Currency | str) -> Money:
        cur = currency if isinstance(currency, Currency) else Currency.of(currency)
        return cls(Decimal(minor).scaleb(-cur.exponent), cur)

    # --- conversions ------------------------------------------------------------------------

    def to_minor(self) -> int:
        return int(self.amount.scaleb(self.currency.exponent))

    def __str__(self) -> str:
        return f"{self.amount:.{self.currency.exponent}f}"

    # --- arithmetic -------------------------------------------------------------------------

    def _check_same_currency(self, other: Money) -> None:
        if other.currency != self.currency:
            raise CurrencyMismatchError

    def __add__(self, other: Money) -> Money:
        self._check_same_currency(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._check_same_currency(other)
        return Money(self.amount - other.amount, self.currency)

    def __neg__(self) -> Money:
        return Money(-self.amount, self.currency)

    def is_zero(self) -> bool:
        return self.amount == 0

    def is_positive(self) -> bool:
        return self.amount > 0

    def is_negative(self) -> bool:
        return self.amount < 0
