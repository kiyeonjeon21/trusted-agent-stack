from fastapi.testclient import TestClient
from trusted_agent_stack.api import app


def test_health_contract() -> None:
    response = TestClient(app).get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] in {"ready", "degraded"}
    assert payload["guardian"]["local"] is True


def test_unknown_scenario_is_rejected() -> None:
    response = TestClient(app).post(
        "/api/runs",
        json={"scenario": "does-not-exist", "guardian": "mock"},
    )

    assert response.status_code == 404
