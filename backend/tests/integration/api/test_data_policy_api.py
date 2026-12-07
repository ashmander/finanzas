"""Public data policy (spec 004 US4, FR-017; data-model.md › DataPolicy)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from finanzas.application.data_policy import CURRENT_POLICY_VERSION
from finanzas.config import Settings
from tests.helpers import API

REQUIRED_SECTIONS = {
    "responsable",
    "finalidades",
    "datos",
    "voz",
    "derechos",
    "encargados",
    "retencion",
    "seguridad",
    "cambios",
}
REQUIRED_PROCESSORS = {"Google Cloud", "Neon", "OpenAI", "Arize (Phoenix Cloud)"}


def test_policy_is_public_and_complete(client: TestClient, settings: Settings) -> None:
    response = client.get(f"{API}/legal/data-policy")  # no session

    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=300"
    policy = response.json()
    assert policy["version"] == CURRENT_POLICY_VERSION
    assert policy["effective_date"]
    assert policy["controller"] == {
        "name": settings.data_controller_name,
        "contact": settings.data_controller_contact,
    }
    assert {s["id"] for s in policy["sections"]} >= REQUIRED_SECTIONS
    assert all(s["title"] and s["paragraphs"] for s in policy["sections"])
    assert {p["name"] for p in policy["processors"]} >= REQUIRED_PROCESSORS
    assert all(p["country"] for p in policy["processors"])


def test_policy_states_rights_deadlines_and_that_voice_is_not_stored(client: TestClient) -> None:
    sections = {
        s["id"]: " ".join(s["paragraphs"])
        for s in client.get(f"{API}/legal/data-policy").json()["sections"]
    }

    assert "10 días hábiles" in sections["derechos"]
    assert "15 días hábiles" in sections["derechos"]
    assert "no se guarda" in sections["voz"]
    assert "90 días" in sections["retencion"]  # logs
    assert "15 días" in sections["retencion"]  # traces (Phoenix Cloud free plan)


def test_controller_comes_from_settings(
    client: TestClient, app: object, settings: Settings
) -> None:
    app.state.settings = settings.model_copy(  # type: ignore[attr-defined]
        update={"data_controller_name": "Ana Pérez", "data_controller_contact": "privacidad@ana.co"}
    )

    controller = client.get(f"{API}/legal/data-policy").json()["controller"]

    assert controller == {"name": "Ana Pérez", "contact": "privacidad@ana.co"}
