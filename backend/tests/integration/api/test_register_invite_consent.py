"""Registration by invitation and data-processing consent (spec 004 US2, US4)."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import func, select

from finanzas.application.data_policy import CURRENT_POLICY_VERSION
from finanzas.config import Settings
from finanzas.infrastructure.models import DataConsentModel, UserModel
from finanzas.main import create_app
from tests.conftest import create_schema
from tests.fakes import FakeClock
from tests.helpers import API, DEFAULT_PASSWORD, assert_problem, registration_body

INVITED = "ana@example.com"
OUTSIDER = "outsider-sentinel@example.com"


@pytest.fixture
def closed_app(settings: Settings, clock: FakeClock) -> Iterator[FastAPI]:
    app = create_app(
        settings.model_copy(update={"invited_emails": frozenset({INVITED})}), clock=clock
    )
    create_schema(app.state.engine)
    yield app
    app.state.engine.dispose()


@pytest.fixture
def closed_client(closed_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(closed_app, raise_server_exceptions=False) as client:
        yield client


def _user_count(app: FastAPI) -> int:
    with app.state.engine.connect() as conn:
        return int(conn.execute(select(func.count()).select_from(UserModel)).scalar_one())


class TestInvitation:
    def test_invited_email_registers(self, closed_client: TestClient) -> None:
        response = closed_client.post(
            f"{API}/auth/register", json=registration_body("  ANA@example.com")
        )

        assert response.status_code == 201, response.text

    def test_not_invited_is_403_and_creates_nothing(
        self, closed_client: TestClient, closed_app: FastAPI
    ) -> None:
        response = closed_client.post(f"{API}/auth/register", json=registration_body(OUTSIDER))

        assert response.status_code == 403
        body = response.json()
        assert_problem(body, 403)
        assert body["type"] == "/problems/registration_invite_only"
        assert _user_count(closed_app) == 0

    def test_not_invited_with_existing_account_is_also_403(
        self, app: FastAPI, client: TestClient, settings: Settings
    ) -> None:
        # The account was created while registration was open; then the list was configured.
        assert (
            client.post(f"{API}/auth/register", json=registration_body(OUTSIDER)).status_code == 201
        )
        app.state.settings = settings.model_copy(update={"invited_emails": frozenset({INVITED})})

        response = client.post(f"{API}/auth/register", json=registration_body(OUTSIDER))

        assert response.status_code == 403
        assert response.json()["type"] == "/problems/registration_invite_only"

    def test_invited_duplicate_is_409(self, closed_client: TestClient) -> None:
        assert (
            closed_client.post(f"{API}/auth/register", json=registration_body(INVITED)).status_code
            == 201
        )

        response = closed_client.post(f"{API}/auth/register", json=registration_body(INVITED))

        assert response.status_code == 409
        assert response.json()["type"] == "/problems/duplicate_email"

    def test_rejected_email_is_not_logged_nor_traced(
        self,
        closed_client: TestClient,
        caplog: pytest.LogCaptureFixture,
        span_exporter: InMemorySpanExporter,
    ) -> None:
        caplog.set_level(logging.DEBUG)

        closed_client.post(f"{API}/auth/register", json=registration_body(OUTSIDER))

        assert OUTSIDER not in caplog.text
        for span in span_exporter.get_finished_spans():
            assert OUTSIDER not in str(dict(span.attributes or {}))
            assert DEFAULT_PASSWORD not in str(dict(span.attributes or {}))


class TestConsent:
    """spec 004 US4, data-model.md › DataConsent."""

    def test_missing_version_is_422(self, client: TestClient, app: FastAPI) -> None:
        response = client.post(
            f"{API}/auth/register", json={"email": INVITED, "password": DEFAULT_PASSWORD}
        )

        assert response.status_code == 422
        assert _user_count(app) == 0

    def test_outdated_version_is_409_and_creates_nothing(
        self, client: TestClient, app: FastAPI
    ) -> None:
        body = registration_body(INVITED) | {"accepted_policy_version": "0.0-old"}

        response = client.post(f"{API}/auth/register", json=body)

        assert response.status_code == 409
        assert response.json()["type"] == "/problems/policy_version_outdated"
        assert _user_count(app) == 0

    def test_current_version_stores_consent(
        self, client: TestClient, app: FastAPI, clock: FakeClock
    ) -> None:
        response = client.post(f"{API}/auth/register", json=registration_body(INVITED))

        assert response.status_code == 201
        with app.state.engine.connect() as conn:
            row = conn.execute(select(DataConsentModel)).one()
        assert str(row.user_id).replace("-", "") == response.json()["id"].replace("-", "")
        assert row.policy_version == CURRENT_POLICY_VERSION
        assert row.accepted_at.replace(tzinfo=None) == clock.now().replace(tzinfo=None)

    def test_consent_and_user_are_one_transaction(
        self, client: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from finanzas.infrastructure import repositories

        def boom(self: object, consent: object) -> None:
            raise RuntimeError("consent insert failed")

        monkeypatch.setattr(repositories.SqlDataConsentRepository, "add", boom)

        response = client.post(f"{API}/auth/register", json=registration_body(INVITED))

        assert response.status_code == 500
        assert _user_count(app) == 0
