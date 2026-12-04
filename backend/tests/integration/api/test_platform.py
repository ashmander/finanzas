from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.helpers import API, assert_problem, register_and_login


class TestHealth:
    def test_health_is_public(self, client: TestClient) -> None:
        response = client.get(f"{API}/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


class TestRequestId:
    def test_generated_when_missing(self, client: TestClient) -> None:
        assert client.get(f"{API}/health").headers["x-request-id"]

    def test_echoes_valid_incoming_id(self, client: TestClient) -> None:
        response = client.get(f"{API}/health", headers={"X-Request-ID": "abc-123"})
        assert response.headers["x-request-id"] == "abc-123"

    def test_replaces_invalid_incoming_id(self, client: TestClient) -> None:
        response = client.get(f"{API}/health", headers={"X-Request-ID": "bad id\n<script>"})
        assert response.headers["x-request-id"] != "bad id\n<script>"


class TestProblemDetails:
    def test_unknown_route_is_problem_json(self, client: TestClient) -> None:
        response = client.get(f"{API}/does-not-exist")
        assert response.status_code == 404
        assert response.headers["content-type"].startswith("application/problem+json")
        assert_problem(response.json(), 404)

    @pytest.fixture
    def failing_client(self, app: FastAPI) -> Iterator[TestClient]:
        @app.get(f"{API}/_boom")
        def boom() -> None:
            raise RuntimeError("secret internal detail")

        with TestClient(app, raise_server_exceptions=False) as c:
            yield c

    def test_unexpected_error_is_generic_500(self, failing_client: TestClient) -> None:
        response = failing_client.get(f"{API}/_boom")
        assert response.status_code == 500
        body = response.json()
        assert_problem(body, 500)
        assert "secret internal detail" not in response.text


class TestCurrencies:
    def test_requires_auth(self, client: TestClient) -> None:
        assert client.get(f"{API}/currencies").status_code == 401

    def test_lists_supported_currencies(self, client: TestClient) -> None:
        register_and_login(client)
        response = client.get(f"{API}/currencies")
        assert response.status_code == 200
        assert {"code": "COP", "exponent": 2} in response.json()


class TestSecurityHeaders:
    def test_security_headers_present(self, client: TestClient) -> None:
        headers = client.get(f"{API}/health").headers
        assert headers["x-content-type-options"] == "nosniff"
        assert "default-src" in headers["content-security-policy"]
        assert headers["referrer-policy"] == "no-referrer"
        assert headers["x-frame-options"] == "DENY"
        assert headers["cache-control"] == "no-store"

    def test_cors_allows_configured_origin(self, client: TestClient) -> None:
        response = client.options(
            f"{API}/health",
            headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
        )
        assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
        assert response.headers["access-control-allow-credentials"] == "true"

    def test_cors_rejects_unknown_origin(self, client: TestClient) -> None:
        response = client.options(
            f"{API}/health",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
        assert "access-control-allow-origin" not in response.headers
