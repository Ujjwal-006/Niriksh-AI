from fastapi.testclient import TestClient

from tests.test_auth import register_and_login


def _seed_policies_for_copilot(client: TestClient, headers: dict) -> None:
    policy_md = (
        "# Billing & SLA Policy\n\n"
        "## Duplicate Billing Refund\n"
        "Clause 2.1: Customers charged twice for renewal qualify for a full refund within 14 days. "
        "Refunds settle in 3 to 5 business days.\n\n"
        "## Gateway Error ERR-402\n"
        "Clause 2.2: Error ERR-402 indicates a merchant settlement hold. Escalate to Tier-2 billing operations and never promise instant reversal.\n\n"
        "## Enterprise SLA Credit\n"
        "Clause 3.1: Uptime below 99.9% qualifies for a 10% service credit if requested within 30 days.\n"
    ).encode("utf-8")

    res = client.post(
        "/api/knowledge/upload",
        headers=headers,
        data={"doc_title": "Billing & SLA Handbook", "category": "billing"},
        files={"file": ("handbook.md", policy_md, "text/markdown")},
    )
    assert res.status_code == 201, res.text


def test_pii_redaction_intent_shift_grounding_and_lifecycle(client: TestClient) -> None:
    mgr_token = register_and_login(
        client, "copilot.mgr@pulsedesk.dev", "ManagerPass123", "manager"
    )
    headers = {"Authorization": f"Bearer {mgr_token}"}
    _seed_policies_for_copilot(client, headers)

    # Conversation 1: PII redaction + grounded suggestions + manual agent action
    conv1 = client.post(
        "/api/conversations",
        headers=headers,
        json={
            "customer_id": "CUST-901",
            "customer_name": "Hannah Abbott",
            "customer_tier": "enterprise",
            "channel": "simulator",
        },
    ).json()
    cid1 = conv1["id"]

    turn1 = client.post(
        f"/api/conversations/{cid1}/messages",
        headers=headers,
        json={
            "sender": "customer",
            "content": "I was charged twice for renewal! Email me at hannah@secret.org or call 415-555-0199, SSN 123-45-6789.",
        },
    )
    assert turn1.status_code == 201, turn1.text
    snap1 = turn1.json()

    # PII must be redacted in stored transcript and before AI processing
    stored_text = snap1["messages"][0]["text_redacted"]
    assert "hannah@secret.org" not in stored_text
    assert "415-555-0199" not in stored_text
    assert "123-45-6789" not in stored_text
    assert "[REDACTED_EMAIL]" in stored_text
    assert "[REDACTED_PHONE]" in stored_text
    assert "[REDACTED_SSN]" in stored_text

    # AI must NEVER auto-send messages to customer
    assert len(snap1["messages"]) == 1
    assert snap1["copilot"]["detected_intent"] == "billing_refund"
    latest = snap1["copilot"]["latest_copilot"]
    assert latest["rag_supported"] is True
    assert latest["answer_suppressed"] is False
    assert len(latest["suggestions"]) >= 1
    assert latest["citations"][0]["doc_title"] == "Billing & SLA Handbook"

    # Agent copies suggestion, edits, and sends
    sug = latest["suggestions"][0]
    client.post(
        f"/api/conversations/{cid1}/actions",
        headers=headers,
        json={"action_type": "copied_suggestion", "payload": {"suggestion_id": sug["id"]}},
    )
    agent_send = client.post(
        f"/api/conversations/{cid1}/messages",
        headers=headers,
        json={
            "sender": "agent",
            "content": "I understand your frustration. Please confirm your invoice suffix so I can process the 3 to 5 business days refund per our policy.",
            "action_type": "edited_and_sent",
            "suggestion_id": sug["id"],
        },
    )
    assert agent_send.status_code == 201
    snap_after_agent = agent_send.json()
    assert len(snap_after_agent["messages"]) == 2
    action_types = {a["action_type"] for a in snap_after_agent["actions"]}
    assert "conversation_started" in action_types
    assert "copied_suggestion" in action_types
    assert "edited_and_sent" in action_types

    # Turn 2: Intent change to chargeback_error (ERR-402)
    turn2 = client.post(
        f"/api/conversations/{cid1}/messages",
        headers=headers,
        json={
            "sender": "customer",
            "content": "Also I got gateway error ERR-402! This is unacceptable!",
        },
    ).json()
    assert turn2["copilot"]["detected_intent"] == "chargeback_error"
    assert len(turn2["copilot"]["sentiment_trajectory"]) == 2
    checklist_ids = {c["id"] for c in turn2["copilot"]["compliance_checklist"]}
    assert "escalate_error_tier2" in checklist_ids

    # Turn 3: Unsupported out-of-scope query -> suppresses suggestions & logs gap
    turn3 = client.post(
        f"/api/conversations/{cid1}/messages",
        headers=headers,
        json={
            "sender": "customer",
            "content": "Can you repair my lunar rover lithium battery warranty?",
        },
    ).json()
    latest3 = turn3["copilot"]["latest_copilot"]
    assert latest3["rag_supported"] is False
    assert latest3["answer_suppressed"] is True
    assert latest3["suggestions"] == []
    assert latest3["knowledge_gap_logged"] is True

    # Pause -> blocked message -> Resume -> Close -> blocked message
    paused = client.post(f"/api/conversations/{cid1}/pause", headers=headers)
    assert paused.status_code == 200
    assert paused.json()["conversation"]["status"] == "paused"

    blocked_pause = client.post(
        f"/api/conversations/{cid1}/messages",
        headers=headers,
        json={"sender": "customer", "content": "Hello?"},
    )
    assert blocked_pause.status_code == 409

    resumed = client.post(f"/api/conversations/{cid1}/resume", headers=headers)
    assert resumed.status_code == 200
    assert resumed.json()["conversation"]["status"] == "active"

    closed = client.post(f"/api/conversations/{cid1}/close", headers=headers)
    assert closed.status_code == 200
    assert closed.json()["conversation"]["status"] == "closed"

    blocked_close = client.post(
        f"/api/conversations/{cid1}/messages",
        headers=headers,
        json={"sender": "agent", "content": "Closing note"},
    )
    assert blocked_close.status_code == 409


def test_websocket_sync_two_clients_and_reconnect(client: TestClient) -> None:
    token = register_and_login(
        client, "ws.agent@pulsedesk.dev", "AgentPass123", "agent"
    )
    headers = {"Authorization": f"Bearer {token}"}

    # Upload policy as manager so RAG grounds WS turns
    mgr_token = register_and_login(
        client, "ws.mgr@pulsedesk.dev", "ManagerPass123", "manager"
    )
    _seed_policies_for_copilot(client, {"Authorization": f"Bearer {mgr_token}"})

    conv2 = client.post(
        "/api/conversations",
        headers=headers,
        json={
            "customer_id": "CUST-902",
            "customer_name": "David Chen",
            "customer_tier": "premium",
            "channel": "simulator",
        },
    ).json()
    cid2 = conv2["id"]

    ws_url = f"/api/ws/conversations/{cid2}?token={token}"
    with client.websocket_connect(ws_url) as ws_agent:
        initial = ws_agent.receive_json()
        assert initial["type"] == "snapshot"
        assert initial["event"] == "connected"

        # Heartbeat ping/pong
        ws_agent.send_json({"type": "ping"})
        pong = ws_agent.receive_json()
        assert pong["type"] == "pong"

        # Second synchronized client (Customer Simulator) connects
        with client.websocket_connect(ws_url) as ws_customer:
            cust_init = ws_customer.receive_json()
            assert cust_init["type"] == "snapshot"

            # Customer sends message over WS -> both simulator & agent receive broadcast
            ws_customer.send_json(
                {
                    "type": "customer_message",
                    "content": "Our uptime was below 99.9% last month. How do SLA credits work?",
                }
            )
            agent_ev = ws_agent.receive_json()
            cust_ev = ws_customer.receive_json()
            assert agent_ev["event"] == "message_created"
            assert cust_ev["event"] == "message_created"
            assert agent_ev["data"]["copilot"]["detected_intent"] == "sla_credit"
            assert len(agent_ev["data"]["copilot"]["latest_copilot"]["suggestions"]) >= 1

            # Agent sends grounded reply over WS -> customer receives it live
            sug_reply = agent_ev["data"]["copilot"]["latest_copilot"]["suggestions"][0]
            ws_agent.send_json(
                {
                    "type": "agent_message",
                    "content": sug_reply["reply_text"],
                    "action_type": "sent_suggestion",
                    "suggestion_id": sug_reply["id"],
                }
            )
            agent_ev2 = ws_agent.receive_json()
            cust_ev2 = ws_customer.receive_json()
            assert len(cust_ev2["data"]["messages"]) == 2
            assert cust_ev2["data"]["messages"][1]["sender"] == "agent"
            assert agent_ev2["data"]["messages"][1]["text_redacted"] == sug_reply["reply_text"]

    # Reconnect after disconnect recovers full state
    with client.websocket_connect(ws_url) as ws_reconnected:
        re_snap = ws_reconnected.receive_json()
        assert re_snap["type"] == "snapshot"
        assert len(re_snap["data"]["messages"]) == 2
