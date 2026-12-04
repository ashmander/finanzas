"""OpenTelemetry spans for voice notes, exported to Arize Phoenix (research.md R8, FR-013).

Spans are created by hand, never by auto-instrumentation (which would capture prompts and
responses), and only attributes in ALLOWED_ATTRIBUTES are ever set: no transcripts, amounts,
descriptions or account names (FR-011, SC-005).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.util.types import AttributeValue

ALLOWED_ATTRIBUTES = frozenset(
    {
        "provider",
        "model",
        "latency_ms",
        "input_tokens",
        "output_tokens",
        "audio_ms",
        "audio_bytes",
        "kind",
        "outcome",
        "error_code",
        "missing_count",
        "notice_count",
    }
)

_provider: trace.TracerProvider | None = None


def use_provider(provider: trace.TracerProvider | None) -> None:
    """Route voice spans to `provider` (tests use an in-memory exporter); None = no-op."""
    global _provider
    _provider = provider


def setup_tracing(endpoint: str | None) -> None:
    """Export to Phoenix over OTLP/HTTP when an endpoint is configured; otherwise no-op."""
    if not endpoint:
        return
    provider = TracerProvider(resource=Resource.create({"service.name": "finanzas"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    use_provider(provider)


class VoiceSpan:
    """Thin wrapper that drops any attribute outside the whitelist."""

    def __init__(self, span: trace.Span) -> None:
        self._span = span

    def set(self, **attributes: AttributeValue | None) -> None:
        for key, value in attributes.items():
            if key in ALLOWED_ATTRIBUTES and value is not None:
                self._span.set_attribute(key, value)


@contextmanager
def voice_span(name: str, **attributes: AttributeValue | None) -> Iterator[VoiceSpan]:
    tracer = (_provider or trace.NoOpTracerProvider()).get_tracer("finanzas.voice")
    with tracer.start_as_current_span(name, record_exception=False) as span:
        wrapped = VoiceSpan(span)
        wrapped.set(**attributes)
        yield wrapped
