"""Voice quality drift report from Phoenix traces (spec 003 US3, FR-013, research.md R8).

    cd backend && uv run python -m evals.voice.drift_report --since 7d [--annotate]

Joins each `voice.draft` span with its `voice.outcome` (by `voice.note_id`) and prints, per
version (interpreter model + prompt version + STT model), how many notes were confirmed or
discarded and how often each field was corrected. A rising rate for a field, compared with
the previous period or another version, is the drift signal: see evals/voice/README.md for
what to do then. Reads only telemetry (no content exists in it) and costs nothing.

With --annotate, writes a `correction` annotation (score = corrected fields, label = decision)
on every note span, so the rate is also visible in the Phoenix UI.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

CORRECTABLE_FIELDS = ("kind", "account", "to_account", "amount", "date", "description", "category")
SPAN_NAMES = ("voice.draft", "voice.interpret", "voice.transcribe", "voice.outcome")
UNKNOWN = "?"

Span = Mapping[str, Any]


@dataclass
class VersionRow:
    llm_model: str
    prompt_version: str
    stt_model: str
    notes: int = 0
    with_outcome: int = 0
    confirmed: int = 0
    discarded: int = 0
    corrected: dict[str, int] = field(default_factory=lambda: dict.fromkeys(CORRECTABLE_FIELDS, 0))

    def rate(self, name: str) -> float | None:
        """Share of confirmed drafts in which `name` was corrected."""
        return self.corrected[name] / self.confirmed if self.confirmed else None

    @property
    def discard_rate(self) -> float | None:
        return self.discarded / self.with_outcome if self.with_outcome else None


def _attributes(span: Span) -> Mapping[str, Any]:
    attributes = span.get("attributes") or {}
    return attributes if isinstance(attributes, Mapping) else {}


def _span_id(span: Span) -> str:
    return str((span.get("context") or {}).get("span_id", ""))


def compute_rates(spans: Iterable[Span]) -> list[VersionRow]:
    """Group notes by version and count their outcomes. Pure: no Phoenix needed."""
    drafts: dict[str, Span] = {}
    children: dict[str, dict[str, Span]] = defaultdict(dict)
    outcomes: dict[str, Span] = {}
    for span in spans:
        name = span.get("name")
        if name == "voice.draft":
            drafts[_span_id(span)] = span
        elif name in ("voice.interpret", "voice.transcribe"):
            children[str(span.get("parent_id"))][str(name)] = span
        elif name == "voice.outcome":
            note_id = _attributes(span).get("voice.note_id")
            if isinstance(note_id, str):
                outcomes[note_id] = span

    rows: dict[tuple[str, str, str], VersionRow] = {}
    for span_id, draft in drafts.items():
        interpret = _attributes(children[span_id].get("voice.interpret", {}))
        transcribe = _attributes(children[span_id].get("voice.transcribe", {}))
        key = (
            str(interpret.get("llm.model_name", UNKNOWN)),
            str(interpret.get("prompt.version", UNKNOWN)),
            str(transcribe.get("llm.model_name", UNKNOWN)),
        )
        row = rows.setdefault(key, VersionRow(*key))
        row.notes += 1
        outcome = outcomes.get(str(_attributes(draft).get("voice.note_id")))
        if outcome is None:
            continue
        attributes = _attributes(outcome)
        row.with_outcome += 1
        if attributes.get("voice.decision") == "discarded":
            row.discarded += 1
            continue
        row.confirmed += 1
        for name in CORRECTABLE_FIELDS:
            if attributes.get(f"corrected.{name}") is True:
                row.corrected[name] += 1
    return sorted(rows.values(), key=lambda r: (r.llm_model, r.prompt_version, r.stt_model))


def _percent(value: float | None) -> str:
    return "—" if value is None else f"{round(value * 100)} %"


def render_markdown(rows: Sequence[VersionRow]) -> str:
    header = ["Intérprete", "Prompt", "STT", "Notas", "Con resultado", "Descartadas"]
    header += [f"Corr. {name}" for name in CORRECTABLE_FIELDS]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for row in rows:
        cells = [
            row.llm_model,
            row.prompt_version,
            row.stt_model,
            str(row.notes),
            str(row.with_outcome),
            _percent(row.discard_rate),
            *(_percent(row.rate(name)) for name in CORRECTABLE_FIELDS),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    if not rows:
        lines.append("| (sin notas en el periodo) |")
    return "\n".join(lines)


def _since(value: str) -> datetime:
    match = re.fullmatch(r"(\d+)([dh])", value)
    if not match:
        raise argparse.ArgumentTypeError("use e.g. 7d or 12h")
    amount, unit = int(match.group(1)), match.group(2)
    delta = timedelta(days=amount) if unit == "d" else timedelta(hours=amount)
    return datetime.now(UTC) - delta


def _annotate(client: Any, spans: Sequence[Span]) -> int:
    outcomes = {
        _attributes(s).get("voice.note_id"): _attributes(s)
        for s in spans
        if s.get("name") == "voice.outcome"
    }
    written = 0
    for span in spans:
        if span.get("name") != "voice.draft":
            continue
        outcome = outcomes.get(_attributes(span).get("voice.note_id"))
        if outcome is None:
            continue
        client.spans.add_span_annotation(
            span_id=_span_id(span),
            annotation_name="correction",
            annotator_kind="CODE",
            label=str(outcome.get("voice.decision")),
            score=float(outcome.get("corrected.count", 0)),
            identifier="drift_report",
        )
        written += 1
    return written


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", type=_since, default=_since("7d"), help="7d, 30d, 12h…")
    parser.add_argument("--project", default="default")
    parser.add_argument(
        "--phoenix", default=os.environ.get("PHOENIX_BASE_URL", "http://localhost:6006")
    )
    parser.add_argument("--limit", type=int, default=10_000)
    parser.add_argument("--annotate", action="store_true", help="write annotations to Phoenix")
    args = parser.parse_args(argv)

    from phoenix.client import Client  # dev dependency: only this script needs it

    client = Client(base_url=args.phoenix)
    spans = client.spans.get_spans(
        project_identifier=args.project,
        start_time=args.since,
        name=list(SPAN_NAMES),
        limit=args.limit,
    )
    print(f"Desde {args.since:%Y-%m-%d %H:%M} UTC · {len(spans)} spans de voz\n")
    print(render_markdown(compute_rates(spans)))
    if args.annotate:
        print(f"\nAnotaciones escritas: {_annotate(client, spans)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
