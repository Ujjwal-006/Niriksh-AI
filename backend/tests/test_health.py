from fastapi.testclient import TestClient


def test_health_endpoint_reports_honest_status(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ("ok", "degraded")
    assert data["database"]["connected"] is True
    assert "redis" in data
    assert isinstance(data["redis"]["connected"], bool)
