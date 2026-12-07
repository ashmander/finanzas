from fastapi import FastAPI
from fastapi.testclient import TestClient

from finanzas.config import Settings
from tests.helpers import API, DEFAULT_PASSWORD, assert_problem, login, register, registration_body

PROBLEM_JSON = "application/problem+json"


class TestRegister:
    def test_creates_user_with_default_timezone(self, client: TestClient) -> None:
        response = client.post(f"{API}/auth/register", json=registration_body("Ana@Example.com"))
        assert response.status_code == 201
        body = response.json()
        assert body["email"] == "ana@example.com"
        assert body["timezone"] == "America/Bogota"
        assert set(body) == {"id", "email", "timezone"}

    def test_accepts_timezone(self, client: TestClient) -> None:
        body = register(client, timezone="America/New_York")
        assert body["timezone"] == "America/New_York"

    def test_duplicate_email_is_conflict(self, client: TestClient) -> None:
        register(client)
        response = client.post(f"{API}/auth/register", json=registration_body("ANA@example.com"))
        assert response.status_code == 409
        assert response.headers["content-type"].startswith(PROBLEM_JSON)
        assert_problem(response.json(), 409)

    def test_invalid_email_reports_field(self, client: TestClient) -> None:
        response = client.post(f"{API}/auth/register", json=registration_body("not-an-email"))
        assert response.status_code == 422
        body = response.json()
        assert_problem(body, 422)
        assert any(e["field"] == "email" for e in body["errors"])

    def test_short_password_reports_field(self, client: TestClient) -> None:
        response = client.post(f"{API}/auth/register", json=registration_body(password="short"))
        assert response.status_code == 422
        assert any(e["field"] == "password" for e in response.json()["errors"])

    def test_invalid_timezone_is_rejected(self, client: TestClient) -> None:
        response = client.post(
            f"{API}/auth/register",
            json=registration_body() | {"timezone": "Mars/X"},
        )
        assert response.status_code == 422
        assert_problem(response.json(), 422)


class TestLogin:
    def test_sets_secure_session_cookie_and_returns_csrf(self, client: TestClient) -> None:
        register(client)
        response = client.post(
            f"{API}/auth/login", json={"email": "ana@example.com", "password": DEFAULT_PASSWORD}
        )
        assert response.status_code == 200
        body = response.json()
        assert body["user"]["email"] == "ana@example.com"
        assert body["csrf_token"]

        set_cookie = response.headers["set-cookie"].lower()
        assert set_cookie.startswith("session=")
        assert "httponly" in set_cookie
        assert "samesite=lax" in set_cookie
        assert "path=/api" in set_cookie

    def test_wrong_password_is_unauthorized(self, client: TestClient) -> None:
        register(client)
        response = client.post(
            f"{API}/auth/login", json={"email": "ana@example.com", "password": "wrong password!!"}
        )
        assert response.status_code == 401
        assert_problem(response.json(), 401)

    def test_unknown_email_is_unauthorized(self, client: TestClient) -> None:
        response = client.post(
            f"{API}/auth/login", json={"email": "nobody@example.com", "password": DEFAULT_PASSWORD}
        )
        assert response.status_code == 401

    def test_rate_limited_after_five_attempts_per_email(self, client: TestClient) -> None:
        register(client)
        bad = {"email": "ana@example.com", "password": "wrong password!!"}
        for _ in range(5):
            assert client.post(f"{API}/auth/login", json=bad).status_code == 401

        limited = client.post(f"{API}/auth/login", json=bad)
        assert limited.status_code == 429
        assert_problem(limited.json(), 429)
        assert "retry-after" in limited.headers

        other = {"email": "other@example.com", "password": "wrong password!!"}
        assert client.post(f"{API}/auth/login", json=other).status_code == 401


class TestSession:
    def test_me_requires_session(self, client: TestClient) -> None:
        response = client.get(f"{API}/me")
        assert response.status_code == 401
        assert_problem(response.json(), 401)

    def test_me_returns_user_and_csrf(self, client: TestClient) -> None:
        register(client)
        csrf = login(client)
        response = client.get(f"{API}/me")
        assert response.status_code == 200
        assert response.json()["user"]["email"] == "ana@example.com"
        assert response.json()["csrf_token"] == csrf

    def test_logout_requires_csrf(self, client: TestClient) -> None:
        register(client)
        login(client)
        del client.headers["X-CSRF-Token"]
        response = client.post(f"{API}/auth/logout")
        assert response.status_code == 403
        assert_problem(response.json(), 403)

    def test_wrong_csrf_is_forbidden(self, client: TestClient) -> None:
        register(client)
        login(client)
        client.headers["X-CSRF-Token"] = "forged"
        assert client.post(f"{API}/auth/logout").status_code == 403

    def test_logout_ends_session(self, client: TestClient) -> None:
        register(client)
        login(client)
        response = client.post(f"{API}/auth/logout")
        assert response.status_code == 204
        assert client.get(f"{API}/me").status_code == 401


class TestLoginRateLimitBehindProxy:
    """spec 004 US7: with one trusted proxy hop, the limit is per real client."""

    @staticmethod
    def _attempt(client: TestClient, forwarded_for: str) -> int:
        return client.post(
            f"{API}/auth/login",
            json={"email": "ana@example.com", "password": "wrong-password-123"},
            headers={"X-Forwarded-For": forwarded_for},
        ).status_code

    def test_two_clients_have_separate_counters(
        self, app: FastAPI, client: TestClient, settings: Settings
    ) -> None:
        app.state.settings = settings.model_copy(update={"trusted_proxy_hops": 1})
        register(client)

        assert [self._attempt(client, "1.1.1.1") for _ in range(6)][-1] == 429
        assert self._attempt(client, "2.2.2.2") == 401

    def test_spoofing_the_left_entry_does_not_reset_the_counter(
        self, app: FastAPI, client: TestClient, settings: Settings
    ) -> None:
        app.state.settings = settings.model_copy(update={"trusted_proxy_hops": 1})
        register(client)

        for _ in range(5):
            self._attempt(client, "1.1.1.1")

        assert self._attempt(client, "8.8.8.8, 1.1.1.1") == 429
