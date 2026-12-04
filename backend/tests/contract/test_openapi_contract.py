"""Contract tests: the implementation must honour the design contract (constitution IV).

Schemathesis generates requests from specs/001-account-transactions/contracts/openapi.yaml
and validates status codes, content types and response bodies against it. Only operations
already implemented are included; every operation of the contract is now included.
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

from tests.helpers import API, login, register

CONTRACT = Path(__file__).resolve().parents[3] / (
    "specs/001-account-transactions/contracts/openapi.yaml"
)
IMPLEMENTED_PATHS = (
    r"^/(health|auth/(register|login|logout)|me|currencies"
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
