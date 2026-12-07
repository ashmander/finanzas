"""OpenTelemetry spans exported to Arize Phoenix (spec 002 R8; spec 003 research.md R3, R5, R6).

Spans are created by hand, never by auto-instrumentation (which would capture prompts,
responses, URLs or SQL parameters), and only attributes in ALLOWED_ATTRIBUTES are ever set:
no transcripts, amounts, descriptions, account names or e-mails (spec 003 FR-009, SC-004).
The catalog of attributes lives in specs/003-traceability-voice-quality/data-model.md.

Every helper reads the active provider at call time, so the same code works with Phoenix,
with the in-memory exporter of the tests, and with tracing switched off (no-op).
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any
from urllib.parse import unquote

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Link, SpanContext, SpanKind, Status, StatusCode, TraceFlags
from opentelemetry.util.types import AttributeValue
from sqlalchemy import Engine, event

ROOT_ATTRIBUTES = frozenset(
    {
        "openinference.span.kind",
        "request.ref",
        "user.id",
        "operation",
        "http.request.method",
        "http.route",
        "http.response.status_code",
        "outcome",
        "error.code",
        "error.type",
        "error.where",
    }
)
DB_ATTRIBUTES = frozenset({"db.system", "db.operation", "db.statement"})
VOICE_DRAFT_ATTRIBUTES = frozenset(
    {
        "voice.note_id",
        "client.browser",
        "client.mobile",
        "audio.mime",
        "audio.bytes",
        "audio.duration_bucket",
        "context.accounts",
        "context.categories",
        "transcript.words",
        "draft.kind",
        "draft.null_fields",
        "draft.account_resolved",
        "draft.category_resolved",
        "draft.notice_count",
        "voice.result",
    }
)
PROVIDER_ATTRIBUTES = frozenset(
    {
        "llm.provider",
        "llm.model_name",
        "prompt.version",
        "schema.version",
        "llm.token_count.prompt",
        "llm.token_count.completion",
        "llm.token_count.total",
        "llm.token_count.prompt_details.audio",
        "audio.provider_ms",
        "latency_ms",
        "provider.result",
        "kind",
        "interpret.ambiguous_account",
    }
)
CORRECTABLE_FIELDS = (
    "kind",
    "account",
    "to_account",
    "amount",
    "date",
    "description",
    "category",
)
VOICE_OUTCOME_ATTRIBUTES = frozenset(
    {"voice.decision", "corrected.count", *(f"corrected.{f}" for f in CORRECTABLE_FIELDS)}
)
ALLOWED_ATTRIBUTES = (
    ROOT_ATTRIBUTES
    | DB_ATTRIBUTES
    | VOICE_DRAFT_ATTRIBUTES
    | PROVIDER_ATTRIBUTES
    | VOICE_OUTCOME_ATTRIBUTES
)

_provider: trace.TracerProvider | None = None
_NOOP = trace.NoOpTracerProvider()


def use_provider(provider: trace.TracerProvider | None) -> None:
    """Route spans to `provider` (tests use an in-memory exporter); None = no-op."""
    global _provider
    _provider = provider


# Cloud Run throttles the CPU between requests: export soon instead of every 5 s (spec 004 R17).
EXPORT_DELAY_MILLIS = 1000


def parse_otlp_headers(raw: str | None) -> dict[str, str] | None:
    """`k=v,k2=v2` with URL-encoded values, like OTEL_EXPORTER_OTLP_HEADERS."""
    if not raw:
        return None
    headers: dict[str, str] = {}
    for pair in raw.split(","):
        key, sep, value = pair.partition("=")
        if sep and key.strip():
            headers[key.strip()] = unquote(value.strip())
    return headers or None


def setup_tracing(endpoint: str | None, headers: str | None = None) -> None:
    """Export to Phoenix over OTLP/HTTP when an endpoint is configured; otherwise no-op.

    `headers` authenticates against Arize AX (FINANZAS_OTEL_HEADERS, a secret:
    `arize-space-id=...,arize-api-key=...`).
    """
    if not endpoint:
        return
    # Arize AX groups traces by project (openinference.project.name); Phoenix ignores it.
    resource = Resource.create(
        {"service.name": "finanzas", "openinference.project.name": "finanzas"}
    )
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=endpoint, headers=parse_otlp_headers(headers))
    provider.add_span_processor(
        BatchSpanProcessor(exporter, schedule_delay_millis=EXPORT_DELAY_MILLIS)
    )
    use_provider(provider)


def shutdown_tracing() -> None:
    """Flush pending spans when the instance stops (Cloud Run sends SIGTERM first)."""
    if isinstance(_provider, TracerProvider):
        _provider.force_flush()
        _provider.shutdown()


def _tracer() -> trace.Tracer:
    return (_provider or _NOOP).get_tracer("finanzas")


class TracedSpan:
    """Thin wrapper that drops any attribute outside the whitelist (and None values)."""

    def __init__(self, span: trace.Span) -> None:
        self._span = span

    def set(self, attributes: Mapping[str, AttributeValue | None]) -> None:
        for key, value in attributes.items():
            if key in ALLOWED_ATTRIBUTES and value is not None:
                self._span.set_attribute(key, value)

    def rename(self, name: str) -> None:
        self._span.update_name(name)

    def fail(self) -> None:
        """Mark as failed without a description: exception messages may carry values."""
        self._span.set_status(Status(StatusCode.ERROR))

    @property
    def context(self) -> SpanContext:
        return self._span.get_span_context()


@contextmanager
def span(
    name: str,
    attributes: Mapping[str, AttributeValue | None] | None = None,
    *,
    kind: SpanKind = SpanKind.INTERNAL,
    links: list[Link] | None = None,
) -> Iterator[TracedSpan]:
    """A child of the current span. Exceptions are neither recorded nor described."""
    with _tracer().start_as_current_span(
        name,
        kind=kind,
        links=links,
        record_exception=False,
        set_status_on_exception=False,
    ) as current:
        wrapped = TracedSpan(current)
        if attributes:
            wrapped.set(attributes)
        try:
            yield wrapped
        except BaseException:
            wrapped.fail()
            raise


# --- voice helpers (data-model.md › 4) ---------------------------------------------------------

_NOTE_ID = re.compile(r"^([0-9a-f]{32})-([0-9a-f]{16})$")


def current_note_id() -> str:
    """`{trace_id}-{span_id}` of the current span; random (same shape) when not tracing."""
    context = trace.get_current_span().get_span_context()
    if context.is_valid:
        return f"{context.trace_id:032x}-{context.span_id:016x}"
    return f"{os.urandom(16).hex()}-{os.urandom(8).hex()}"


_SIGNED_NOTE_ID = re.compile(r"^([0-9a-f]{32}-[0-9a-f]{16})\.([0-9a-f]{32})$")


def _note_mac(note_id: str, user_id: str, key: bytes) -> str:
    message = f"voice-note:{user_id}:{note_id}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()[:32]


def sign_note_id(note_id: str, user_id: str, key: bytes) -> str:
    """What the browser receives: the note id plus a MAC bound to its user, so a user can only
    report the outcome of their own notes. Spans keep the plain note id."""
    return f"{note_id}.{_note_mac(note_id, user_id, key)}"


def verify_note_id(token: str, user_id: str, key: bytes) -> str | None:
    """The plain note id if `token` was signed for `user_id`; otherwise None."""
    match = _SIGNED_NOTE_ID.fullmatch(token)
    if not match:
        return None
    note_id, mac = match.groups()
    return note_id if hmac.compare_digest(mac, _note_mac(note_id, user_id, key)) else None


def parse_note_id(note_id: str) -> SpanContext | None:
    match = _NOTE_ID.fullmatch(note_id)
    if not match:
        return None
    context = SpanContext(
        trace_id=int(match.group(1), 16),
        span_id=int(match.group(2), 16),
        is_remote=True,
        trace_flags=TraceFlags(TraceFlags.SAMPLED),
    )
    return context if context.is_valid else None


def browser_family(user_agent: str) -> tuple[str, bool]:
    """Reduce a User-Agent to a family and a mobile flag; the full string is never kept."""
    mobile = "Mobile" in user_agent or "Android" in user_agent
    if any(token in user_agent for token in ("Edg/", "EdgA/", "EdgiOS/")):
        return "edge", mobile
    # Chromium-based but not Chrome: keep them out of the "chrome" numbers.
    if "OPR/" in user_agent or "SamsungBrowser/" in user_agent:
        return "other", mobile
    if "Firefox/" in user_agent or "FxiOS/" in user_agent:
        return "firefox", mobile
    if "Chrome/" in user_agent or "CriOS/" in user_agent:
        return "chrome", mobile
    if "Safari/" in user_agent and "Version/" in user_agent:
        return "safari", mobile
    return "other", mobile


def duration_bucket(duration_ms: int) -> str:
    if duration_ms < 3000:
        return "0-3s"
    if duration_ms < 6000:
        return "3-6s"
    if duration_ms < 10000:
        return "6-10s"
    return "10-15s"


# --- database steps (research.md R3) -----------------------------------------------------------

_SPAN_KEY = "_finanzas_span"


def instrument_engine(engine: Engine) -> None:
    """One CLIENT span per SQL statement, with the parameterized statement only.

    Own listeners instead of opentelemetry-instrumentation-sqlalchemy: that one copies the
    driver's exception text (which includes bound parameters) into the span status.
    """
    system = engine.dialect.name

    @event.listens_for(engine, "before_cursor_execute")
    def _before(
        _conn: Any, _cursor: Any, statement: str, _params: Any, context: Any, _many: bool
    ) -> None:
        operation = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else "SQL"
        current = _tracer().start_span(
            operation,
            kind=SpanKind.CLIENT,
            attributes={
                "db.system": system,
                "db.operation": operation,
                "db.statement": statement,
            },
        )
        setattr(context, _SPAN_KEY, current)

    @event.listens_for(engine, "after_cursor_execute")
    def _after(
        _conn: Any, _cursor: Any, _statement: str, _params: Any, context: Any, _many: bool
    ) -> None:
        current: trace.Span | None = getattr(context, _SPAN_KEY, None)
        if current is not None:
            current.end()

    @event.listens_for(engine, "handle_error")
    def _error(exception_context: Any) -> None:
        current: trace.Span | None = getattr(exception_context.execution_context, _SPAN_KEY, None)
        if current is None:
            return
        current.set_attribute("error.type", type(exception_context.original_exception).__name__)
        current.set_status(Status(StatusCode.ERROR))
        current.end()
