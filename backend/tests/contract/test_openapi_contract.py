"""Contract tests: the implementation must honour the design contract (constitution IV).

Schemathesis generates requests from specs/001-account-transactions/contracts/openapi.yaml
and from the 002 delta (specs/002-voice-entries/contracts/openapi.yaml), and validates status
codes, content types and response bodies against them. Voice providers are fakes: no network.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import schemathesis
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, settings
from schemathesis.generation.case import Case

from tests.fakes import FakeEntryInterpreter, FakeSpeechToText, interpretation
from tests.helpers import API, login, register

REPO = Path(__file__).resolve().parents[3]
CONTRACT = REPO / "specs/001-account-transactions/contracts/openapi.yaml"
VOICE_CONTRACT = REPO / "specs/002-voice-entries/contracts/openapi.yaml"
IMPLEMENTED_PATHS = (
    # auth/register: superseded by the 004 delta (accepted_policy_version), tested below.
    r"^/(health|auth/(login|logout)|me|currencies"
    r"|summary|accounts(/\{account_id\}(/(archive|unarchive|balance|transactions))?)?"
    r"|categories|transactions(/\{transaction_id\}(/void)?)?"
    r"|transfers(/\{transfer_id\}/void)?)$"
)


@pytest.fixture
def contract_schema(app: FastAPI) -> Any:
    schema = schemathesis.openapi.from_path(CONTRACT)
    schema.app = app
    return schema


@pytest.fixture
def session_credentials(client: TestClient) -> dict[str, Any]:
    register(client, email="contract@example.com")
    csrf = login(client, email="contract@example.com")
    return {"cookies": {"session": client.cookies["session"]}, "csrf": csrf}


schema = schemathesis.pytest.from_fixture("contract_schema").include(path_regex=IMPLEMENTED_PATHS)


@schema.parametrize()
@settings(max_examples=25, deadline=None, suppress_health_check=list(HealthCheck))
def test_implementation_matches_contract(
    case: Case[Any], session_credentials: dict[str, Any]
) -> None:
    case.call_and_validate(
        base_url=f"http://testserver{API}",
        cookies=session_credentials["cookies"],
        headers={"X-CSRF-Token": session_credentials["csrf"]},
        # Business rules (valid IANA zone, unique email...) legitimately reject some
        # schema-valid payloads with a documented 409/422, so that check does not apply.
        excluded_checks=[schemathesis.checks.positive_data_acceptance],
    )


@pytest.fixture
def voice_contract_schema(app: FastAPI) -> Any:
    app.state.speech_to_text = FakeSpeechToText("pagué 50 mil con la Nu")
    app.state.entry_interpreter = FakeEntryInterpreter(
        interpretation(account_ref="a1", amount="50000")
    )
    schema = schemathesis.openapi.from_path(VOICE_CONTRACT)
    schema.app = app
    return schema


@pytest.fixture
def voice_credentials(client: TestClient, session_credentials: dict[str, Any]) -> dict[str, Any]:
    response = client.post(
        f"{API}/accounts",
        json={"name": "Nu", "type": "savings", "currency": "COP"},
        headers={"X-CSRF-Token": session_credentials["csrf"]},
    )
    assert response.status_code == 201
    return session_credentials


voice_schema = schemathesis.pytest.from_fixture("voice_contract_schema")


@voice_schema.parametrize()
@settings(max_examples=25, deadline=None, suppress_health_check=list(HealthCheck))
def test_voice_implementation_matches_contract(
    case: Case[Any], voice_credentials: dict[str, Any]
) -> None:
    # A generated case that drops the session cookie checks that 401 is returned: keep it
    # dropped instead of re-adding the real session.
    drops_session = case.cookies is not None and "session" not in case.cookies
    case.call_and_validate(
        base_url=f"http://testserver{API}",
        cookies=None if drops_session else voice_credentials["cookies"],
        headers={"X-CSRF-Token": voice_credentials["csrf"]},
        excluded_checks=[schemathesis.checks.positive_data_acceptance],
    )


# --- spec 003 delta (specs/003-traceability-voice-quality/contracts/openapi.yaml) --------------

TRACE_CONTRACT = REPO / "specs/003-traceability-voice-quality/contracts/openapi.yaml"


@pytest.fixture
def trace_contract_schema(app: FastAPI) -> Any:
    schema = schemathesis.openapi.from_path(TRACE_CONTRACT)
    schema.app = app
    return schema


trace_schema = schemathesis.pytest.from_fixture("trace_contract_schema").include(
    path_regex=r"^/voice-drafts/\{note_id\}/outcome$"
)


@trace_schema.parametrize()
@settings(max_examples=25, deadline=None, suppress_health_check=list(HealthCheck))
def test_voice_outcome_matches_contract(
    case: Case[Any], session_credentials: dict[str, Any]
) -> None:
    drops_session = case.cookies is not None and "session" not in case.cookies
    case.call_and_validate(
        base_url=f"http://testserver{API}",
        cookies=None if drops_session else session_credentials["cookies"],
        headers={"X-CSRF-Token": session_credentials["csrf"]},
        excluded_checks=[schemathesis.checks.positive_data_acceptance],
    )


def test_every_problem_carries_the_reference_header_and_field(client: TestClient) -> None:
    """003 contract: Problem.reference and X-Request-ID on every error response."""
    response = client.get(f"{API}/accounts", headers={"X-Request-ID": "7K3F-9QXA"})
    assert response.status_code == 401
    assert response.headers["x-request-id"] == "7K3F-9QXA"
    assert response.json()["reference"] == "7K3F-9QXA"


# --- spec 004 delta (specs/004-production-deploy/contracts/openapi.yaml) -----------------------

PRODUCTION_CONTRACT = REPO / "specs/004-production-deploy/contracts/openapi.yaml"


@pytest.fixture
def production_contract_schema(app: FastAPI) -> Any:
    schema = schemathesis.openapi.from_path(PRODUCTION_CONTRACT)
    schema.app = app
    return schema


production_schema = schemathesis.pytest.from_fixture("production_contract_schema")


@production_schema.parametrize()
@settings(max_examples=25, deadline=None, suppress_health_check=list(HealthCheck))
def test_registration_and_policy_match_contract(case: Case[Any]) -> None:
    case.call_and_validate(
        base_url=f"http://testserver{API}",
        excluded_checks=[schemathesis.checks.positive_data_acceptance],
    )


def test_registration_requires_the_accepted_policy_version(client: TestClient) -> None:
    response = client.post(
        f"{API}/auth/register", json={"email": "ana@example.com", "password": "x" * 12}
    )

    assert response.status_code == 422
    fields = {e["field"] for e in response.json()["errors"]}
    assert "accepted_policy_version" in fields
