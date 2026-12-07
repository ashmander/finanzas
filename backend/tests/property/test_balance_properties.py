"""SC-002: balances match an exact manual sum, to the cent, over ≥10.000 random transactions.

Transactions go through the real use cases and SQL repositories (in-memory SQLite), mixing
incomes, expenses and voids (reversals) with random past dates.
"""

from __future__ import annotations

import random
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy.orm import Session, sessionmaker

from finanzas.application.accounts import AccountService
from finanzas.application.auth import AuthService
from finanzas.application.balances import BalanceService
from finanzas.application.data_policy import CURRENT_POLICY_VERSION
from finanzas.application.transactions import TransactionService
from finanzas.domain.money import Currency, Money
from finanzas.domain.users import User
from finanzas.infrastructure.db import (
    SqlAlchemyUnitOfWork,
    create_db_engine,
    create_session_factory,
)
from finanzas.infrastructure.models import Base
from tests.conftest import create_schema
from tests.fakes import FakeClock, FakeHasher, FakeTokens

pytestmark = pytest.mark.property

TODAY = date(2026, 12, 2)


@pytest.fixture
def factory() -> Iterator[sessionmaker[Session]]:
    engine = create_db_engine("sqlite://")
    create_schema(engine)
    yield create_session_factory(engine)
    Base.metadata.drop_all(engine)
    engine.dispose()


class Ledger:
    """Runs operations through one unit of work and keeps the expected balances by hand."""

    def __init__(self, factory: sessionmaker[Session], initial: str, currency: str) -> None:
        self.uow = SqlAlchemyUnitOfWork(factory)
        self.clock = FakeClock()
        self.user: User = AuthService(
            uow=self.uow,
            clock=self.clock,
            hasher=FakeHasher(),
            tokens=FakeTokens(),
            session_ttl=timedelta(days=1),
        ).register(f"{uuid4()}@example.com", "correct horse battery", CURRENT_POLICY_VERSION)
        self.accounts = AccountService(uow=self.uow, clock=self.clock)
        self.txs = TransactionService(uow=self.uow, clock=self.clock)
        self.balances = BalanceService(uow=self.uow, clock=self.clock)
        self.account_id: UUID = self.accounts.create(
            self.user.id, name="Cuenta", type="cash", currency=currency, initial_balance=initial
        ).account.id
        self.initial = Decimal(initial)
        self.movements: list[tuple[date, Decimal]] = []
        self.recorded: list[tuple[UUID, date, Decimal]] = []

    def record(self, kind: str, minor: int, days_ago: int, exponent: int) -> None:
        amount = Decimal(minor).scaleb(-exponent)
        on = TODAY - timedelta(days=days_ago)
        tx = self.txs.record(
            self.user,
            account_id=self.account_id,
            kind=kind,
            amount=amount,
            transaction_date=on,
            description="p",
        ).transaction
        signed = amount if kind == "income" else -amount
        self.movements.append((on, signed))
        self.recorded.append((tx.id, on, signed))

    def void(self, index: int) -> None:
        if not self.recorded:
            return
        tx_id, on, signed = self.recorded.pop(index % len(self.recorded))
        self.txs.void(self.user, tx_id)
        self.movements.append((on, -signed))

    def expected(self, as_of: date | None = None) -> Decimal:
        return self.initial + sum(
            (s for on, s in self.movements if as_of is None or on <= as_of), Decimal(0)
        )

    def check(self, currency: str) -> None:
        # Expected values are derived sums: built directly, not parsed as user input.
        cur = Currency.of(currency)
        current = self.accounts.get(self.user.id, self.account_id).balance
        assert current == Money(self.expected(), cur)
        for as_of in {TODAY - timedelta(days=d) for d in (0, 7, 30, 90, 365)}:
            got = self.balances.balance_as_of(self.user, self.account_id, as_of).balance
            assert got == Money(self.expected(as_of), cur)
        page = self.balances.ledger(self.user, self.account_id, limit=200)
        if page.items:
            assert page.items[0].running_balance == current


operation = st.one_of(
    st.tuples(
        st.sampled_from(["income", "expense"]),
        st.integers(min_value=1, max_value=99_999_999_99),
        st.integers(min_value=0, max_value=400),
    ),
    st.tuples(st.just("void"), st.integers(min_value=0, max_value=10_000), st.just(0)),
)


@settings(max_examples=40, deadline=None, suppress_health_check=list(HealthCheck))
@given(
    # ±(10**12 - 1) minor units stay within MAX_AMOUNT for every exponent (JPY has 0).
    initial_minor=st.integers(min_value=-(10**12 - 1), max_value=10**12 - 1),
    currency=st.sampled_from([("COP", 2), ("USD", 2), ("JPY", 0)]),
    ops=st.lists(operation, max_size=60),
)
def test_random_operations_keep_exact_balance(
    factory: sessionmaker[Session],
    initial_minor: int,
    currency: tuple[str, int],
    ops: list[tuple[str, int, int]],
) -> None:
    code, exponent = currency
    initial = str(Decimal(initial_minor).scaleb(-exponent))
    ledger = Ledger(factory, initial, code)
    try:
        for kind, value, days_ago in ops:
            if kind == "void":
                ledger.void(value)
            else:
                ledger.record(kind, value, days_ago, exponent)
        ledger.check(code)
    finally:
        ledger.uow.close()


def test_ten_thousand_transactions_match_manual_sum(factory: sessionmaker[Session]) -> None:
    rng = random.Random(20261202)  # noqa: S311 - reproducible test data, not crypto
    ledger = Ledger(factory, "1200000.00", "COP")
    try:
        while len(ledger.movements) < 10_000:
            if ledger.recorded and rng.random() < 0.1:
                ledger.void(rng.randrange(len(ledger.recorded)))
            else:
                ledger.record(
                    rng.choice(["income", "expense"]),
                    rng.randint(1, 5_000_000_00),
                    rng.randint(0, 730),
                    2,
                )
        ledger.check("COP")
    finally:
        ledger.uow.close()
