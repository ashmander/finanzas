"""SPA served by the API and security headers per kind of route (spec 004 research R3, R14)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from finanzas.config import Settings
from finanzas.main import create_app
from tests.conftest import create_schema
from tests.fakes import FakeClock
from tests.helpers import API

INDEX_HTML = "<!doctype html><html><body><div id=root></div></body></html>"
ASSET = "assets/app-abc123.js"


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(INDEX_HTML)
    (tmp_path / ASSET).write_text("console.log('app')")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    return tmp_path


def _client(settings: Settings, clock: FakeClock) -> Iterator[TestClient]:
    app = create_app(settings, clock=clock)
    create_schema(app.state.engine)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.state.engine.dispose()


@pytest.fixture
def spa_client(settings: Settings, clock: FakeClock, dist: Path) -> Iterator[TestClient]:
    yield from _client(settings.model_copy(update={"static_dir": str(dist)}), clock)


@pytest.fixture
def production_client(settings: Settings, clock: FakeClock, dist: Path) -> Iterator[TestClient]:
    # model_copy skips validation: these tests are about headers, not about production config.
    prod = settings.model_copy(
        update={
            "env": "production",
            "static_dir": str(dist),
            "cookie_secure": True,
            "voice_note_secret": SecretStr("p" * 32),
        }
    )
    yield from _client(prod, clock)


class TestSpa:
    @pytest.mark.parametrize("path", ["/", "/accounts/123", "/privacidad"])
    def test_app_routes_serve_index_without_cache(self, spa_client: TestClient, path: str) -> None:
        response = spa_client.get(path)

        assert response.status_code == 200
        assert response.text == INDEX_HTML
        assert response.headers["content-type"].startswith("text/html")
        assert response.headers["cache-control"] == "no-cache"

    def test_hashed_assets_are_immutable(self, spa_client: TestClient) -> None:
        response = spa_client.get(f"/{ASSET}")

        assert response.status_code == 200
        assert response.headers["cache-control"] == "public, max-age=31536000, immutable"

    def test_other_root_files_are_served_without_long_cache(self, spa_client: TestClient) -> None:
        response = spa_client.get("/favicon.svg")

        assert response.status_code == 200
        assert response.text == "<svg/>"
        assert response.headers["cache-control"] == "no-cache"

    def test_missing_asset_is_404_not_index(self, spa_client: TestClient) -> None:
        assert spa_client.get("/assets/missing-000.js").status_code == 404

    def test_unknown_api_route_stays_problem_json(self, spa_client: TestClient) -> None:
        response = spa_client.get(f"{API}/does-not-exist")

        assert response.status_code == 404
        assert response.headers["content-type"].startswith("application/problem+json")

    def test_path_traversal_is_not_served(self, spa_client: TestClient, dist: Path) -> None:
        (dist.parent / "secret.txt").write_text("top secret")

        response = spa_client.get("/..%2Fsecret.txt")

        assert "top secret" not in response.text

    def test_without_static_dir_nothing_is_served_outside_api(self, client: TestClient) -> None:
        assert client.get("/").status_code == 404
        assert client.get(f"{API}/health").status_code == 200


class TestSecurityHeaders:
    def test_api_keeps_strict_csp(self, spa_client: TestClient) -> None:
        headers = spa_client.get(f"{API}/health").headers

        assert headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
        assert headers["cache-control"] == "no-store"
        assert headers["x-content-type-options"] == "nosniff"

    def test_spa_gets_its_own_csp(self, spa_client: TestClient) -> None:
        headers = spa_client.get("/").headers
        csp = headers["content-security-policy"]

        assert "default-src 'self'" in csp
        assert "script-src 'self'" in csp
        assert "media-src 'self' blob:" in csp
        assert "connect-src 'self'" in csp
        assert "frame-ancestors 'none'" in csp
        assert "unsafe-inline" not in csp
        assert headers["permissions-policy"] == "microphone=(self), camera=(), geolocation=()"
        assert headers["x-frame-options"] == "DENY"
        assert headers["x-content-type-options"] == "nosniff"

    def test_no_hsts_outside_production(self, spa_client: TestClient) -> None:
        assert "strict-transport-security" not in spa_client.get("/").headers
        assert "strict-transport-security" not in spa_client.get(f"{API}/health").headers

    def test_hsts_in_production(self, production_client: TestClient) -> None:
        for path in ("/", f"{API}/health"):
            hsts = production_client.get(path).headers["strict-transport-security"]
            assert hsts == "max-age=31536000"


def test_head_requests_are_served(spa_client: TestClient) -> None:
    response = spa_client.head(f"/{ASSET}")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
