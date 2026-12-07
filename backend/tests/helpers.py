"""Helpers shared by API integration tests."""

from fastapi.testclient import TestClient

from finanzas.application.data_policy import CURRENT_POLICY_VERSION

API = "/api/v1"
DEFAULT_PASSWORD = "correct horse battery"


def registration_body(
    email: str = "ana@example.com", password: str = DEFAULT_PASSWORD
) -> dict[str, str]:
    """Body of POST /auth/register, accepting the current data policy (spec 004 US4)."""
    return {"email": email, "password": password, "accepted_policy_version": CURRENT_POLICY_VERSION}


def register(
    client: TestClient,
    email: str = "ana@example.com",
    password: str = DEFAULT_PASSWORD,
    timezone: str | None = None,
) -> dict[str, object]:
    body = registration_body(email, password)
    if timezone is not None:
        body["timezone"] = timezone
    response = client.post(f"{API}/auth/register", json=body)
    assert response.status_code == 201, response.text
    data: dict[str, object] = response.json()
    return data


def login(
    client: TestClient, email: str = "ana@example.com", password: str = DEFAULT_PASSWORD
) -> str:
    """Log in, keep the session cookie in the client and set the CSRF header. Returns CSRF."""
    response = client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    csrf = str(response.json()["csrf_token"])
    client.headers["X-CSRF-Token"] = csrf
    return csrf


def register_and_login(client: TestClient, email: str = "ana@example.com") -> str:
    register(client, email=email)
    return login(client, email=email)


def assert_problem(response_json: dict[str, object], status: int) -> None:
    assert response_json["status"] == status
    assert isinstance(response_json["title"], str)
    assert isinstance(response_json["type"], str)
