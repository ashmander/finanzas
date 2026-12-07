"""Scoring of the voice eval (evals/voice/run_eval.py), with fakes: no network, no cost."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from evals.voice.run_eval import (
    CASES,
    Case,
    Usage,
    _output_path,
    _UsageClient,
    load,
    report,
    run_cases,
    score,
)

from finanzas.domain.errors import VoiceProviderError
from finanzas.domain.voice import Interpretation, InterpretationContext, InterpretedKind
from tests.fakes import interpretation

TODAY = date(2026, 12, 2)


def case(**expected: Any) -> Case:
    return Case(1, "x", expected)


def test_cases_file_has_30_cases_with_the_required_ones() -> None:
    context, all_cases = load(CASES)
    cases = [c for c in all_cases if c.group == "base"]

    assert len(cases) == 30
    assert len({c.id for c in all_cases}) == len(all_cases)
    assert {c.id for c in cases} == set(range(1, 31))
    assert context.today == TODAY
    kinds = {c.expected["kind"] for c in cases}
    assert kinds == {"expense", "income", "transfer", "unsupported", "multiple"}
    by_text = {c.text: c.expected for c in cases}
    assert by_text["gasté mil de vacaciones para comprar agua"]["account"] == "a4"
    assert any(e.get("account") == "unknown" for e in by_text.values())
    for c in all_cases:
        refs = set((c.context or context).account_refs)
        for key in ("account", "from", "to"):
            assert c.expected.get(key) in refs | {None, "unknown"}, (c.id, key)


def test_spec_003_cases_cover_third_party_transfers_and_similar_names() -> None:  # FR-017
    context, cases = load(CASES)
    third_party = [c for c in cases if c.group == "third_party"]
    similar = [c for c in cases if c.group == "similar_name"]
    assert len(third_party) >= 5
    assert len(similar) >= 5
    assert sum(c.expected["kind"] == "expense" for c in third_party) >= 4
    assert any(c.expected.get("to") == "unknown" for c in third_party)
    # Generic rule: at least one case with another user's accounts...
    other = [c for c in similar if c.context is not None]
    assert other
    assert all(c.context is not None and c.context.today == context.today for c in other)
    # ...and the ambiguous and the no-match cases.
    assert any(c.expected.get("account") is None for c in similar)


def test_a_case_with_its_own_accounts_is_interpreted_with_them() -> None:
    context, cases = load(CASES)
    own = next(c for c in cases if c.context is not None)
    seen: list[InterpretationContext] = []

    def interpret(_text: str, ctx: InterpretationContext) -> Interpretation:
        seen.append(ctx)
        return interpretation(InterpretedKind.UNSUPPORTED)

    run_cases(interpret, context, [own])
    assert seen == [own.context]


def test_exact_match_passes_and_amount_compares_as_decimal() -> None:
    got = interpretation(account_ref="a1", amount="50000.00", date="2026-12-01")

    result = score(
        case(kind="expense", account="a1", amount="50000", date="2026-12-01"), got, TODAY
    )

    assert result.passed


def test_missing_date_accepts_null_or_today() -> None:
    expected = case(kind="expense", account="a1", amount="1", date=None)

    assert score(expected, interpretation(account_ref="a1", amount="1"), TODAY).passed
    assert score(
        expected, interpretation(account_ref="a1", amount="1", date="2026-12-02"), TODAY
    ).passed
    assert not score(
        expected, interpretation(account_ref="a1", amount="1", date="2026-12-01"), TODAY
    ).passed


def test_wrong_kind_fails_and_unsupported_only_compares_kind() -> None:
    assert not score(case(kind="income"), interpretation(), TODAY).passed
    assert score(
        case(kind="unsupported"),
        interpretation(InterpretedKind.UNSUPPORTED, account_ref="a1", amount="9"),
        TODAY,
    ).passed


def test_transfer_compares_source_and_destination() -> None:
    expected = case(kind="transfer", **{"from": "a2", "to": "a1"}, amount="200000", date=None)
    swapped = interpretation(
        InterpretedKind.TRANSFER, from_account_ref="a1", to_account_ref="a2", amount="200000"
    )

    result = score(expected, swapped, TODAY)

    assert result.mismatches == ["from a1 ≠ a2", "to a2 ≠ a1"]
    assert not result.invented_account  # both accounts were named, just swapped


def test_invented_account_and_amount_are_counted() -> None:  # SC-006
    unnamed = score(
        case(kind="expense", account=None, amount=None, date=None),
        interpretation(account_ref="a1", amount="30000"),
        TODAY,
    )
    archived = score(
        case(kind="expense", account="unknown", amount="60000", date=None),
        interpretation(account_ref="a2", amount="60000"),
        TODAY,
    )
    marked = score(
        case(kind="expense", account="unknown", amount="60000", date=None),
        interpretation(account_ref="unknown", amount="60000"),
        TODAY,
    )

    assert unnamed.invented_account
    assert unnamed.invented_amount
    assert archived.invented_account
    assert marked.passed


def test_provider_errors_fail_the_case_and_the_run_continues() -> None:
    context, cases = load(CASES)
    calls: list[str] = []

    def interpret(text: str, _: InterpretationContext) -> Interpretation:
        calls.append(text)
        if len(calls) == 1:
            raise VoiceProviderError
        return interpretation(InterpretedKind.UNSUPPORTED)

    results = run_cases(interpret, context, cases[:3])

    assert len(calls) == 3
    assert results[0].got is None
    assert not results[0].passed


def test_usage_client_adds_tokens_and_cost() -> None:
    response = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=400, completion_tokens=50))
    completions = SimpleNamespace(create=lambda **_: response)
    usage = Usage()
    client = _UsageClient(SimpleNamespace(chat=SimpleNamespace(completions=completions)), usage)

    client.chat.completions.create(model="m")
    client.chat.completions.create(model="m")

    assert (usage.calls, usage.input_tokens, usage.output_tokens) == (2, 800, 100)
    assert usage.cost_usd(1.0, 10.0) == (800 * 1.0 + 100 * 10.0) / 1_000_000
    assert usage.cost_usd(None, 10.0) is None


def test_report_summarizes_goal_tokens_and_cost() -> None:
    context, cases = load(CASES)
    results = run_cases(lambda *_: interpretation(InterpretedKind.UNSUPPORTED), context, cases)
    usage = Usage(calls=30, input_tokens=12_000, output_tokens=1_500)

    text = report(results, usage, model="m", run_date=TODAY, input_price=1.0, output_price=10.0)

    assert "**Acertadas (30 originales)**: 3/30" in text
    assert "NO cumple" in text
    assert "**Transferencias a terceros (spec 003)**: 0/" in text
    assert "**Nombres parecidos (spec 003)**: 0/" in text
    assert "promedio 400 / 50 por frase" in text
    assert "total, USD" in text
    assert text.count("\n| ") == 1 + len(cases)  # header + one row per case


def test_output_path_never_overwrites(tmp_path: Path) -> None:
    first = _output_path(TODAY, tmp_path)
    first.write_text("x")

    assert first.name == "2026-12-02.md"
    assert _output_path(TODAY, tmp_path).name == "2026-12-02-2.md"
