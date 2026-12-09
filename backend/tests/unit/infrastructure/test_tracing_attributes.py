"""Span attribute whitelist and helpers (spec 003 FR-009, data-model.md §3–§4)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import ClassVar

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from finanzas.infrastructure import tracing

CATALOG = {
    # Root span (data-model.md › 3)
    "openinference.span.kind",
    "request.ref",
    "operation",
    "http.request.method",
    "http.route",
    "http.response.status_code",
    "outcome",
    "error.code",
    "error.type",
    "error.where",
    # Database span
    "db.system",
    "db.operation",
    "db.statement",
    # voice.draft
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
    # voice.transcribe / voice.interpret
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
    # voice.outcome
    "voice.decision",
    "corrected.count",
    "corrected.kind",
    "corrected.account",
    "corrected.to_account",
    "corrected.amount",
    "corrected.date",
    "corrected.description",
    "corrected.category",
}

NEVER = {
    "input.value",
    "output.value",
    "llm.input_messages",
    "llm.output_messages",
    "llm.invocation_parameters",
    "transcript",
    "amount",
    "description",
    "account_name",
    "email",
    "user.id",  # spec 004 T074: Arize gets no user identifier (logs keep user_id)
    "http.url",
    "user_agent.original",
}


@pytest.fixture
def exporter() -> Iterator[InMemorySpanExporter]:
    memory = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(memory))
    tracing.use_provider(provider)
    yield memory
    tracing.use_provider(None)


def test_whitelist_is_exactly_the_catalog() -> None:
    assert tracing.ALLOWED_ATTRIBUTES == CATALOG
    assert not tracing.ALLOWED_ATTRIBUTES & NEVER


def test_span_drops_unlisted_attributes_and_none(exporter: InMemorySpanExporter) -> None:
    with tracing.span(
        "x", {"request.ref": "7K3F-9QXA", "input.value": "secreto", "foo": 1, "user.id": None}
    ) as current:
        current.set({"output.value": "secreto", "outcome": "ok"})
    (finished,) = exporter.get_finished_spans()
    assert dict(finished.attributes or {}) == {"request.ref": "7K3F-9QXA", "outcome": "ok"}


def test_exception_inside_span_does_not_copy_its_message(exporter: InMemorySpanExporter) -> None:
    with pytest.raises(ValueError, match="monto"), tracing.span("x"):
        raise ValueError("monto 987654.32")
    (finished,) = exporter.get_finished_spans()
    assert "987654.32" not in repr(finished.status) + repr(finished.events)


@pytest.mark.parametrize(
    ("user_agent", "family", "mobile"),
    [
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36",
            "chrome",
            False,
        ),
        (
            "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Mobile Safari/537.36",
            "chrome",
            True,
        ),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1",
            "safari",
            True,
        ),
        (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/18.1 Safari/605.1.15",
            "safari",
            False,
        ),
        (
            "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
            "firefox",
            False,
        ),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
            "edge",
            False,
        ),
        (
            "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Mobile Safari/537.36 EdgA/131.0.0.0",
            "edge",
            True,
        ),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/18.0 EdgiOS/131.0.0.0 Mobile/15E148 Safari/605.1.15",
            "edge",
            True,
        ),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36 OPR/116.0.0.0",
            "other",
            False,
        ),
        (
            "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) "
            "SamsungBrowser/27.0 Chrome/125.0.0.0 Mobile Safari/537.36",
            "other",
            True,
        ),
        ("curl/8.7.1", "other", False),
        ("", "other", False),
    ],
)
def test_browser_family(user_agent: str, family: str, mobile: bool) -> None:
    assert tracing.browser_family(user_agent) == (family, mobile)


@pytest.mark.parametrize(
    ("ms", "bucket"),
    [
        (0, "0-3s"),
        (2999, "0-3s"),
        (3000, "3-6s"),
        (6000, "6-10s"),
        (10000, "10-15s"),
        (15500, "10-15s"),
    ],
)
def test_duration_bucket(ms: int, bucket: str) -> None:
    assert tracing.duration_bucket(ms) == bucket


NOTE_ID = re.compile(r"^[0-9a-f]{32}-[0-9a-f]{16}$")


def test_note_id_comes_from_the_current_span(exporter: InMemorySpanExporter) -> None:
    with tracing.span("voice.draft"):
        note_id = tracing.current_note_id()
    (finished,) = exporter.get_finished_spans()
    assert note_id == f"{finished.context.trace_id:032x}-{finished.context.span_id:016x}"
    parsed = tracing.parse_note_id(note_id)
    assert parsed is not None
    expected = (finished.context.trace_id, finished.context.span_id)
    assert (parsed.trace_id, parsed.span_id) == expected


def test_note_id_without_tracing_is_random_but_well_formed() -> None:
    first, second = tracing.current_note_id(), tracing.current_note_id()
    assert NOTE_ID.fullmatch(first)
    assert first != second


@pytest.mark.parametrize("bad", ["", "xyz", "0" * 32 + "-" + "0" * 16, "A" * 32 + "-" + "a" * 16])
def test_parse_note_id_rejects_malformed_or_zero(bad: str) -> None:
    assert tracing.parse_note_id(bad) is None


def test_signed_note_id_is_bound_to_its_user_and_key() -> None:
    plain = "0123456789abcdef0123456789abcdef-0123456789abcdef"
    token = tracing.sign_note_id(plain, "ana", b"k1")

    assert tracing.verify_note_id(token, "ana", b"k1") == plain
    assert tracing.verify_note_id(token, "beto", b"k1") is None  # another user
    assert tracing.verify_note_id(token, "ana", b"k2") is None  # another key
    assert tracing.verify_note_id(plain, "ana", b"k1") is None  # unsigned
    assert tracing.verify_note_id(token.upper(), "ana", b"k1") is None


class _RecordingExporter:
    instances: ClassVar[list[_RecordingExporter]] = []

    def __init__(self, *, endpoint: str, headers: dict[str, str] | None = None) -> None:
        self.endpoint = endpoint
        self.headers = headers
        _RecordingExporter.instances.append(self)

    def export(self, spans: object) -> object:  # pragma: no cover - never reached
        raise AssertionError

    def shutdown(self) -> None:
        return None

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True


@pytest.fixture
def recording_exporter(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[_RecordingExporter]]:
    _RecordingExporter.instances = []
    monkeypatch.setattr(tracing, "OTLPSpanExporter", _RecordingExporter)
    yield _RecordingExporter
    tracing.shutdown_tracing()
    tracing.use_provider(None)


def test_otlp_headers_are_parsed_for_the_exporter(
    recording_exporter: type[_RecordingExporter],
) -> None:
    """spec 004 research R17: Arize AX authenticates traces with headers."""
    tracing.setup_tracing("https://phoenix.example/v1/traces", "api_key=abc%3D123, x-team = fin")

    (exporter,) = recording_exporter.instances
    assert exporter.endpoint == "https://phoenix.example/v1/traces"
    assert exporter.headers == {"api_key": "abc=123", "x-team": "fin"}


def test_without_headers_the_exporter_gets_none(
    recording_exporter: type[_RecordingExporter],
) -> None:
    tracing.setup_tracing("http://localhost:6006/v1/traces", None)

    assert recording_exporter.instances[0].headers is None


def test_spans_are_exported_within_a_second(recording_exporter: type[_RecordingExporter]) -> None:
    """Cloud Run throttles CPU between requests: export soon, not every 5 s."""
    tracing.setup_tracing("http://localhost:6006/v1/traces", None)

    assert tracing.EXPORT_DELAY_MILLIS == 1000


def test_shutdown_without_tracing_is_a_no_op() -> None:
    tracing.use_provider(None)

    tracing.shutdown_tracing()


def test_traces_carry_the_arize_project_name(
    recording_exporter: type[_RecordingExporter],
) -> None:
    """Arize AX groups traces by the `openinference.project.name` resource attribute."""
    tracing.setup_tracing("https://otlp.arize.com/v1/traces", None)

    provider = tracing._provider
    assert isinstance(provider, TracerProvider)
    assert provider.resource.attributes["openinference.project.name"] == "finanzas"
    assert provider.resource.attributes["service.name"] == "finanzas"
