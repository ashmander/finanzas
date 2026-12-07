"""Run the voice interpreter precision eval ONCE (spec 002 SC-003, SC-006, FR-019; tasks T049).

    cd backend && uv run python -m evals.voice.run_eval --input-price 0.75 --output-price 4.5

Uses the real `EntryInterpreter` from `backend/.env` on the text of evals/voice/cases.yaml (no
audio, so no speech-to-text cost), compares kind, account(s), amount and date, counts invented
accounts and amounts, and writes evals/voice/results/<date>.md with tokens and average cost.
Prices are USD per 1M tokens of the configured model: check OpenAI's current pricing page; without
them the report shows tokens only. It costs real money: it asks before calling unless --yes.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

import yaml

from finanzas.config import Settings
from finanzas.domain.categories import CategoryKind
from finanzas.domain.errors import VoiceDisabledError, VoiceProviderError
from finanzas.domain.voice import (
    UNKNOWN_ACCOUNT_REF,
    ContextAccount,
    ContextCategory,
    Interpretation,
    InterpretationContext,
    InterpretedKind,
)

HERE = Path(__file__).parent
CASES = HERE / "cases.yaml"
RESULTS = HERE / "results"
GOAL = 27  # spec 002 SC-003: at least 27 of the 30 original cases
GROUP_GOAL = 0.9  # spec 003 SC-007: at least 90 % of each new group
GROUPS = {
    "third_party": "Transferencias a terceros (spec 003)",
    "similar_name": "Nombres parecidos (spec 003)",
    "real_notes": "Notas reales 2026-12-07 (migración de STT)",
}

Interpret = Callable[[str, InterpretationContext], Interpretation]


@dataclass(frozen=True, slots=True)
class Case:
    id: int
    text: str
    expected: dict[str, Any]
    # "base" = the 30 cases of spec 002; spec 003 adds "third_party" and "similar_name".
    group: str = "base"
    # Own accounts, to prove a rule is generic (another user's names); None = shared context.
    context: InterpretationContext | None = None


@dataclass(slots=True)
class CaseResult:
    case: Case
    got: Interpretation | None
    mismatches: list[str] = field(default_factory=list)
    invented_account: bool = False
    invented_amount: bool = False

    @property
    def passed(self) -> bool:
        return self.got is not None and not self.mismatches


# --- Loading -----------------------------------------------------------------------------


def _context(
    today: date, raw_accounts: list[dict[str, str]], raw_categories: list[dict[str, str]]
) -> InterpretationContext:
    accounts = [ContextAccount(a["ref"], a["name"], a["currency"]) for a in raw_accounts]
    categories = [
        ContextCategory(c["ref"], c["name"], CategoryKind(c["kind"])) for c in raw_categories
    ]
    return InterpretationContext.of(
        today=today,
        accounts=accounts,
        categories=categories,
        account_ids={a.ref: uuid5(NAMESPACE_URL, f"eval:{a.ref}") for a in accounts},
        category_ids={c.ref: uuid5(NAMESPACE_URL, f"eval:{c.ref}") for c in categories},
    )


def load(path: Path = CASES) -> tuple[InterpretationContext, list[Case]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    today = date.fromisoformat(data["today"])
    context = _context(today, data["accounts"], data["categories"])
    cases = [
        Case(
            int(c["id"]),
            str(c["text"]),
            dict(c["expected"]),
            group=str(c.get("group", "base")),
            context=_context(today, c["accounts"], data["categories"]) if "accounts" in c else None,
        )
        for c in data["cases"]
    ]
    return context, cases


# --- Scoring -----------------------------------------------------------------------------


def _same_amount(expected: str | None, got: str | None) -> bool:
    if expected is None or got is None:
        return expected is got
    try:
        return Decimal(expected) == Decimal(got.strip())
    except InvalidOperation:
        return False


def _is_real_ref(ref: str | None) -> bool:
    return ref is not None and ref != UNKNOWN_ACCOUNT_REF


def score(case: Case, got: Interpretation, today: date) -> CaseResult:
    result = CaseResult(case, got)
    expected = case.expected
    kind = InterpretedKind(expected["kind"])
    if got.kind is not kind:
        result.mismatches.append(f"kind {got.kind.value} ≠ {kind.value}")
        return result
    if kind in (InterpretedKind.UNSUPPORTED, InterpretedKind.MULTIPLE):
        return result

    pairs = (
        [("from", got.from_account_ref), ("to", got.to_account_ref)]
        if kind is InterpretedKind.TRANSFER
        else [("account", got.account_ref)]
    )
    for name, ref in pairs:
        want = expected.get(name)
        if ref != want:
            result.mismatches.append(f"{name} {ref} ≠ {want}")
            # SC-006: a real account the note never named (or named outside the context).
            if _is_real_ref(ref) and not _is_real_ref(want):
                result.invented_account = True

    want_amount = expected.get("amount")
    if not _same_amount(want_amount, got.amount):
        result.mismatches.append(f"amount {got.amount} ≠ {want_amount}")
        if want_amount is None:
            result.invented_amount = True

    want_date = expected.get("date")
    accepted = {want_date} if want_date else {None, today.isoformat()}
    if got.date not in accepted:
        result.mismatches.append(f"date {got.date} ≠ {want_date or 'hoy/null'}")
    return result


def run_cases(
    interpret: Interpret, context: InterpretationContext, cases: Sequence[Case]
) -> list[CaseResult]:
    results = []
    for case in cases:
        try:
            got = interpret(case.text, case.context or context)
        except VoiceProviderError:
            results.append(CaseResult(case, None, ["error del proveedor"]))
            continue
        results.append(score(case, got, (case.context or context).today))
    return results


# --- Token usage -------------------------------------------------------------------------


@dataclass(slots=True)
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def cost_usd(self, input_price: float | None, output_price: float | None) -> float | None:
        """Total cost with prices in USD per 1M tokens, or None without prices."""
        if input_price is None or output_price is None:
            return None
        return (self.input_tokens * input_price + self.output_tokens * output_price) / 1_000_000


class _Recorder:
    """Stands in for `client.chat.completions` and adds up each response's token usage."""

    def __init__(self, completions: Any, usage: Usage) -> None:
        self._completions = completions
        self._usage = usage

    def create(self, **kwargs: Any) -> Any:
        response = self._completions.create(**kwargs)
        self._usage.calls += 1
        if response.usage is not None:
            self._usage.input_tokens += response.usage.prompt_tokens
            self._usage.output_tokens += response.usage.completion_tokens
        return response


class _UsageClient:
    def __init__(self, client: Any, usage: Usage) -> None:
        self.chat = type("Chat", (), {"completions": _Recorder(client.chat.completions, usage)})()


# --- Report ------------------------------------------------------------------------------


def report(
    results: Sequence[CaseResult],
    usage: Usage,
    *,
    model: str,
    run_date: date,
    input_price: float | None,
    output_price: float | None,
) -> str:
    base = [r for r in results if r.case.group == "base"]
    passed = sum(r.passed for r in base)
    total = len(results)
    cost = usage.cost_usd(input_price, output_price)
    group_lines = []
    for group, label in GROUPS.items():
        members = [r for r in results if r.case.group == group]
        if not members:
            continue
        ok = sum(r.passed for r in members)
        verdict = "cumple" if ok >= GROUP_GOAL * len(members) else "NO cumple"
        group_lines.append(
            f"- **{label}**: {ok}/{len(members)} (meta ≥ 90 %, SC-007 de la 003): {verdict}"
        )
    per_case = (cost / total) if cost is not None and total else None
    lines = [
        f"# Evaluación del intérprete de voz — {run_date.isoformat()}",
        "",
        f"- **Modelo**: `{model}` (desde texto, sin transcripción)",
        f"- **Acertadas (30 originales)**: {passed}/{len(base)} (meta ≥ {GOAL}/30, SC-003): "
        f"{'cumple' if passed >= GOAL else 'NO cumple'}",
        *group_lines,
        f"- **Cuentas inventadas** (SC-006): {sum(r.invented_account for r in results)}",
        f"- **Montos inventados** (SC-006): {sum(r.invented_amount for r in results)}",
        f"- **Errores del proveedor**: {sum(r.got is None for r in results)}",
        f"- **Tokens**: {usage.input_tokens} de entrada, {usage.output_tokens} de salida en "
        f"{usage.calls} llamadas"
        + (
            f" (promedio {usage.input_tokens / usage.calls:.0f} / "
            f"{usage.output_tokens / usage.calls:.0f} por frase)"
            if usage.calls
            else ""
        ),
        "- **Costo del intérprete**: "
        + (
            f"USD {cost:.5f} total, USD {per_case:.6f} por frase "
            f"(precios por 1M tokens: entrada {input_price}, salida {output_price})"
            if cost is not None and per_case is not None
            else "sin precios (pasar --input-price y --output-price)"
        ),
        "",
        "| # | Frase | Esperado | Resultado | Diferencias |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        verdict = "✅" if r.passed else "❌"
        diff = "; ".join(r.mismatches) or ""
        lines.append(
            f"| {r.case.id} | {r.case.text} | {r.case.expected['kind']} | {verdict} | {diff} |"
        )
    lines.append("")
    return "\n".join(lines)


def _output_path(run_date: date, directory: Path) -> Path:
    path = directory / f"{run_date.isoformat()}.md"
    n = 2
    while path.exists():  # never overwrite a recorded run
        path = directory / f"{run_date.isoformat()}-{n}.md"
        n += 1
    return path


# --- CLI ---------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input-price", type=float, help="USD por 1M tokens de entrada")
    parser.add_argument("--output-price", type=float, help="USD por 1M tokens de salida")
    parser.add_argument("--yes", action="store_true", help="no preguntar antes de llamar")
    args = parser.parse_args(argv)

    from finanzas.infrastructure.ai.factory import build_entry_interpreter
    from finanzas.infrastructure.ai.openai_interpreter import OpenAICompatibleInterpreter

    settings = Settings()
    interpreter = build_entry_interpreter(settings)
    if not isinstance(interpreter, OpenAICompatibleInterpreter):
        print("El intérprete está deshabilitado: configura FINANZAS_LLM_PROVIDER y la key.")
        return 2

    context, cases = load()
    print(f"{len(cases)} frases contra `{settings.llm_model}`. Consume saldo real de la key.")
    if not args.yes and input("¿Continuar? [s/N] ").strip().lower() not in ("s", "si", "sí"):
        print("Cancelado.")
        return 1

    usage = Usage()
    # Count tokens without touching the adapter: wrap only the client it calls.
    interpreter._client = _UsageClient(interpreter._client, usage)  # type: ignore[assignment]
    try:
        results = run_cases(interpreter.interpret, context, cases)
    except VoiceDisabledError:
        print("El intérprete está deshabilitado.")
        return 2

    run_date = datetime.now(ZoneInfo("America/Bogota")).date()
    text = report(
        results,
        usage,
        model=settings.llm_model,
        run_date=run_date,
        input_price=args.input_price,
        output_price=args.output_price,
    )
    RESULTS.mkdir(exist_ok=True)
    path = _output_path(run_date, RESULTS)
    path.write_text(text, encoding="utf-8")
    passed = sum(r.passed for r in results)
    print(f"{passed}/{len(results)} acertadas → {path}")
    return 0 if passed >= GOAL else 1


if __name__ == "__main__":
    sys.exit(main())
