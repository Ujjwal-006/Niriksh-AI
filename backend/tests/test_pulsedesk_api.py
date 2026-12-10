from fastapi.testclient import TestClient

from tests.test_auth import register_and_login


def test_phase1_domain_endpoints_and_seed_persistence(client: TestClient) -> None:
    manager_token = register_and_login(
        client, "qa.manager@pulsedesk.dev", "ManagerPass123", "manager"
    )
    agent_token = register_and_login(
        client, "support.agent@pulsedesk.dev", "AgentPass123", "agent"
    )

    # Empty database reports honest zeroed overview
    empty_overview = client.get(
        "/api/dashboard/overview",
        headers={"Authorization": f"Bearer {manager_token}"},
    )
    assert empty_overview.status_code == 200
    assert empty_overview.json()["total_conversations"] == 0
    assert empty_overview.json()["data_source"] == "database"

    # Agent cannot create KB documents (RBAC)
    kb_forbidden = client.post(
        "/api/knowledge/documents",
        json={"doc_title": "Test Policy", "file_type": "markdown", "raw_content": "hello"},
        headers={"Authorization": f"Bearer {agent_token}"},
    )
    assert kb_forbidden.status_code == 403

    # Seed dev fixtures into real DB
    seed_resp = client.post(
        "/api/dev/seed",
        headers={"Authorization": f"Bearer {manager_token}"},
    )
    assert seed_resp.status_code == 200
    assert seed_resp.json()["seeded"] is True

    # Overview now reflects persisted DB rows
    overview = client.get(
        "/api/dashboard/overview",
        headers={"Authorization": f"Bearer {manager_token}"},
    )
    assert overview.status_code == 200
    assert overview.json()["total_conversations"] == 8

    convs = client.get(
        "/api/conversations",
        headers={"Authorization": f"Bearer {manager_token}"},
    )
    assert convs.status_code == 200
    assert len(convs.json()) == 8

    docs = client.get(
        "/api/knowledge/documents",
        headers={"Authorization": f"Bearer {manager_token}"},
    )
    assert docs.status_code == 200
    assert len(docs.json()) == 3

    evals = client.get(
        "/api/qa/evaluations",
        headers={"Authorization": f"Bearer {manager_token}"},
    )
    assert evals.status_code == 200
    assert len(evals.json()) == 7

    perf = client.get(
        "/api/agents/performance",
        headers={"Authorization": f"Bearer {manager_token}"},
    )
    assert perf.status_code == 200
    assert len(perf.json()) >= 3
