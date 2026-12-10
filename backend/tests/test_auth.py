from fastapi.testclient import TestClient


def register_and_login(
    client: TestClient, email: str, password: str, role: str = "agent"
) -> str:
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "name": f"Test {role.title()}",
            "password": password,
            "role": role,
        },
    )
    assert reg.status_code == 201, reg.text
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


def test_register_duplicate_email_fails(client: TestClient) -> None:
    payload = {
        "email": "dup@pulsedesk.dev",
        "name": "Duplicate User",
        "password": "StrongPassword123",
        "role": "agent",
    }
    res1 = client.post("/api/auth/register", json=payload)
    assert res1.status_code == 201
    res2 = client.post("/api/auth/register", json=payload)
    assert res2.status_code == 409


def test_login_and_me_profile(client: TestClient) -> None:
    token = register_and_login(client, "agent1@pulsedesk.dev", "AgentPass123", "agent")
    me = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me.status_code == 200
    body = me.json()
    assert body["email"] == "agent1@pulsedesk.dev"
    assert body["role"] == "agent"


def test_rbac_blocks_agent_from_manager_endpoint(client: TestClient) -> None:
    agent_token = register_and_login(client, "agent2@pulsedesk.dev", "AgentPass123", "agent")
    manager_token = register_and_login(
        client, "manager1@pulsedesk.dev", "ManagerPass123", "manager"
    )

    forbidden = client.get(
        "/api/auth/users",
        headers={"Authorization": f"Bearer {agent_token}"},
    )
    assert forbidden.status_code == 403

    allowed = client.get(
        "/api/auth/users",
        headers={"Authorization": f"Bearer {manager_token}"},
    )
    assert allowed.status_code == 200
    assert len(allowed.json()) == 2


def test_admin_can_update_user_role(client: TestClient) -> None:
    agent_token = register_and_login(client, "promote@pulsedesk.dev", "AgentPass123", "agent")
    admin_token = register_and_login(client, "admin1@pulsedesk.dev", "AdminPass123", "admin")

    me_resp = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {agent_token}"},
    )
    user_id = me_resp.json()["id"]

    forbidden = client.patch(
        f"/api/auth/users/{user_id}/role",
        json={"role": "admin"},
        headers={"Authorization": f"Bearer {agent_token}"},
    )
    assert forbidden.status_code == 403

    updated = client.patch(
        f"/api/auth/users/{user_id}/role",
        json={"role": "manager"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert updated.status_code == 200
    assert updated.json()["role"] == "manager"
