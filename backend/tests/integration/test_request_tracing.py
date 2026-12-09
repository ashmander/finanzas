"""Spec 003 US1 (FR-001..008): every operation leaves one log line and one root span that an
operator can find by reference, user, time or operation, and that say what failed and where.

Field catalog: specs/003-traceability-voice-quality/data-model.md › 2 and › 3.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from finanzas.application.accounts import AccountService
from finanzas.config import Settings
from finanzas.infrastructure import tracing
from tests.helpers import API, register_and_login

SHORT_REF = re.compile(r"^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$")
LOG_FIELDS = {"ref", "operation", "method", "route", "status", "outcome", "duration_ms"}


@pytest.fixture
def settings() -> Settings:
    return Settings(
        env="test",
        database_url="sqlite://",
        cors_origins=["http://localhost:5173"],
        cookie_secure=False,
        log_level="DEBUG",
    )


@pytest.fixture
def logs(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    caplog.set_level(logging.DEBUG)
    return caplog


def request_lines(logs: pytest.LogCaptureFixture) -> list[dict[str, Any]]:
    lines = []
    for record in logs.records:
        try:
            event = json.loads(record.getMessage())
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("event") == "request":
            lines.append(event)
    return lines


def line_for(logs: pytest.LogCaptureFixture, ref: str) -> dict[str, Any]:
    (line,) = [entry for entry in request_lines(logs) if entry["ref"] == ref]
    return line


def root_for(exporter: InMemorySpanExporter, ref: str) -> ReadableSpan:
    (root,) = [
        s for s in exporter.get_finished_spans() if (s.attributes or {}).get("request.ref") == ref
    ]
    return root


def make_account(client: TestClient, name: str) -> str:
    response = client.post(
        f"{API}/accounts", json={"name": name, "type": "cash", "currency": "COP"}
    )
    assert response.status_code == 201
    return str(response.json()["id"])


def test_success_logs_one_line_and_one_root_span_with_db_children(
    client: TestClient, logs: pytest.LogCaptureFixture, span_exporter: InMemorySpanExporter
) -> None:
    register_and_login(client)
    response = client.get(f"{API}/accounts?status=all")
    assert response.status_code == 200
    ref = response.headers["x-request-id"]
    assert SHORT_REF.fullmatch(ref)

    line = line_for(logs, ref)
    assert set(line) >= LOG_FIELDS
    assert line["level"] == "info"
    assert line["operation"] == "list_accounts"
    assert line["route"] == "/api/v1/accounts"  # template: never the query string
    assert line["outcome"] == "ok"
    assert line["status"] == 200
    assert re.fullmatch(r"[0-9a-f-]{36}", line["user_id"])
    assert "error_code" not in line

    root = root_for(span_exporter, ref)
    attrs = dict(root.attributes or {})
    assert root.name == "GET /api/v1/accounts"
    assert attrs["openinference.span.kind"] == "CHAIN"
    assert "user.id" not in attrs  # spec 004 T074: only the log line identifies the user
    assert attrs["operation"] == "list_accounts"
    assert attrs["http.route"] == "/api/v1/accounts"
    assert attrs["http.request.method"] == "GET"
    assert attrs["http.response.status_code"] == 200
    assert attrs["outcome"] == "ok"
    assert root.status.status_code is not StatusCode.ERROR

    children = [
        s
        for s in span_exporter.get_finished_spans()
        if s.parent is not None and s.parent.span_id == root.context.span_id
    ]
    assert children
    assert all((s.attributes or {}).get("db.system") == "sqlite" for s in children)
    assert all("db.statement" in (s.attributes or {}) for s in children)


def test_user_id_reaches_the_endpoint_log_lines_too(
    app: FastAPI, client: TestClient, logs: pytest.LogCaptureFixture
) -> None:
    """FR-003: not only the `request` line. The session dependency is sync, so FastAPI runs it
    on a copy of the context; the user id must still reach the endpoint's own lines."""
    register_and_login(client)
    user_id = line_for(logs, client.get(f"{API}/accounts").headers["x-request-id"])["user_id"]
    plain = "0123456789abcdef0123456789abcdef-0123456789abcdef"
    note_id = tracing.sign_note_id(plain, user_id, app.state.note_id_key)
    response = client.post(
        f"{API}/voice-drafts/{note_id}/outcome",
        json={"outcome": "discarded", "corrected_fields": []},
    )
    assert response.status_code == 204
    ref = response.headers["x-request-id"]

    events = [json.loads(r.getMessage()) for r in logs.records if r.getMessage().startswith("{")]
    (outcome,) = [e for e in events if e.get("event") == "voice_outcome" and e["ref"] == ref]
    assert outcome["user_id"] == line_for(logs, ref)["user_id"]


def test_business_error_says_which_rule_and_where(
    client: TestClient, logs: pytest.LogCaptureFixture, span_exporter: InMemorySpanExporter
) -> None:
    register_and_login(client)
    bank = make_account(client, "Banco")
    old = make_account(client, "Vieja")
    assert client.post(f"{API}/accounts/{old}/archive").status_code == 200

    response = client.post(
        f"{API}/transfers",
        json={"from_account_id": bank, "to_account_id": old, "amount": "10000"},
        headers={"X-Request-ID": "7K3F-9QXA"},  # the browser's reference is kept
    )
    assert response.status_code == 422
    assert response.headers["x-request-id"] == "7K3F-9QXA"
    assert response.json()["reference"] == "7K3F-9QXA"

    line = line_for(logs, "7K3F-9QXA")
    assert line["level"] == "warning"
    assert line["operation"] == "create_transfer"
    assert line["outcome"] == "business_error"
    assert line["error_code"] == "account_archived"
    assert line["error_where"].startswith("finanzas.")

    root = root_for(span_exporter, "7K3F-9QXA")
    attrs = dict(root.attributes or {})
    assert root.status.status_code is StatusCode.ERROR
    assert attrs["error.code"] == "account_archived"
    assert attrs["error.where"] == line["error_where"]


def test_validation_and_auth_errors_are_business_errors(
    client: TestClient, logs: pytest.LogCaptureFixture
) -> None:
    anonymous = client.get(f"{API}/accounts")
    assert anonymous.status_code == 401
    line = line_for(logs, anonymous.headers["x-request-id"])
    assert line["error_code"] == "unauthenticated"
    assert line["outcome"] == "business_error"
    assert "user_id" not in line

    register_and_login(client)
    invalid = client.post(f"{API}/accounts", json={"name": ""})
    assert invalid.status_code == 422
    line = line_for(logs, invalid.headers["x-request-id"])
    assert line["error_code"] == "validation_error"
    assert line["operation"] == "create_account"


def test_unexpected_error_is_traced_without_its_message(
    client: TestClient,
    logs: pytest.LogCaptureFixture,
    span_exporter: InMemorySpanExporter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    register_and_login(client)

    def explode(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("monto 987654.32")

    monkeypatch.setattr(AccountService, "list_accounts", explode)
    response = client.get(f"{API}/accounts")
    assert response.status_code == 500
    ref = response.headers["x-request-id"]
    assert response.json()["reference"] == ref
    assert "987654.32" not in response.text

    line = line_for(logs, ref)
    assert line["level"] == "error"
    assert line["status"] == 500
    assert line["outcome"] == "unexpected_error"
    assert line["error_code"] == "RuntimeError"
    # The deepest frame of the app (the test's `explode` is not part of it).
    assert line["error_where"].startswith("finanzas.api.routes.accounts:list_accounts:")

    root = root_for(span_exporter, ref)
    attrs = dict(root.attributes or {})
    assert root.status.status_code is StatusCode.ERROR
    assert attrs["error.type"] == "RuntimeError"
    assert attrs["error.where"] == line["error_where"]

    everything = "\n".join(r.getMessage() for r in logs.records) + repr(
        [(s.attributes, s.status, s.events) for s in span_exporter.get_finished_spans()]
    )
    assert "987654.32" not in everything


def test_route_is_a_template_without_ids(
    client: TestClient, logs: pytest.LogCaptureFixture
) -> None:
    register_and_login(client)
    account = make_account(client, "Banco")
    response = client.get(f"{API}/accounts/{account}/balance")
    line = line_for(logs, response.headers["x-request-id"])
    assert line["route"] == "/api/v1/accounts/{account_id}/balance"
    assert account not in json.dumps(line)


def test_unmatched_route_span_name_carries_no_path(
    client: TestClient, span_exporter: InMemorySpanExporter
) -> None:
    register_and_login(client)
    secret_id = "0193a000-0000-7000-8000-00000000abcd"
    response = client.get(f"{API}/accounts/{secret_id}/no-such-thing")
    assert response.status_code == 404

    root = root_for(span_exporter, response.headers["x-request-id"])
    assert root.name == "HTTP GET"
    assert secret_id not in root.name


class _BrokenExporter(SpanExporter):
    def export(self, spans: object) -> SpanExportResult:
        raise ConnectionError("phoenix is down")

    def shutdown(self) -> None:
        return None


def test_a_broken_trace_exporter_does_not_affect_the_app(
    app: FastAPI, client: TestClient, logs: pytest.LogCaptureFixture
) -> None:  # FR-008
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(_BrokenExporter()))
    tracing.use_provider(provider)
    try:
        register_and_login(client)
        response = client.get(f"{API}/accounts")
    finally:
        tracing.use_provider(None)
    assert response.status_code == 200
    assert line_for(logs, response.headers["x-request-id"])["outcome"] == "ok"
