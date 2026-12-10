import time
from typing import Any

from fastapi.testclient import TestClient
import pytest

from app.core.config import get_settings
from app.services.copilot import llm_adapter
from tests.test_auth import register_and_login
from tests.test_copilot_phase3 import _seed_policies_for_copilot


class _FakeGeminiResponse:
    def __init__(self, text: str, status_code: int = 200) -> None:
        self.status_code = status_code
        self._text = text

    def json(self) -> dict[str, Any]:
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [{"text": self._text}],
                    }
                }
            ]
        }


def _configure_gemini_auto_reply(
    monkeypatch: pytest.MonkeyPatch,
    delay_seconds: str = "0.08",
    reply_text: str = "I understand you were charged twice. Per our Billing & SLA Handbook, refunds settle in 3 to 5 business days. Please confirm your invoice suffix so I can process this.",
) -> list[dict[str, Any]]:
    captured_calls: list[dict[str, Any]] = []

    def _fake_httpx_post(url: str, json: dict[str, Any], timeout: float = 10.0) -> _FakeGeminiResponse:
        captured_calls.append({"url": url, "json": json, "timeout": timeout})
        return _FakeGeminiResponse(reply_text)

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("AUTO_REPLY_ENABLED", "true")
    monkeypatch.setenv("AUTO_REPLY_DELAY_SECONDS", delay_seconds)
    get_settings.cache_clear()
    monkeypatch.setattr(llm_adapter.httpx, "post", _fake_httpx_post)
    return captured_calls


def test_ws_auto_reply_fires_with_gemini_prompt_when_agent_idle(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = _configure_gemini_auto_reply(monkeypatch, delay_seconds="0.08")

    mgr_token = register_and_login(client, "auto.mgr@pulsedesk.dev", "ManagerPass123", "manager")
    _seed_policies_for_copilot(client, {"Authorization": f"Bearer {mgr_token}"})

    agent_token = register_and_login(client, "auto.agent@pulsedesk.dev", "AgentPass123", "agent")
    headers = {"Authorization": f"Bearer {agent_token}"}

    conv = client.post(
        "/api/conversations",
        headers=headers,
        json={
            "customer_id": "CUST-AR-1",
            "customer_name": "Priya Sharma",
            "customer_tier": "enterprise",
            "channel": "simulator",
        },
    ).json()
    cid = conv["id"]

    ws_url = f"/api/ws/conversations/{cid}?token={agent_token}"
    with client.websocket_connect(ws_url) as ws:
        init_ev = ws.receive_json()
        assert init_ev["event"] == "connected"

        ws.send_json(
            {
                "type": "customer_message",
                "content": "I was charged twice for my annual renewal! Email priya@example.com. When do I get my refund?",
            }
        )
        msg_ev = ws.receive_json()
        assert msg_ev["event"] == "message_created"
        assert len(msg_ev["data"]["messages"]) == 1

        # Wait for the automated Gemini reply broadcast
        auto_ev = ws.receive_json()
        assert auto_ev["type"] == "snapshot"
        assert auto_ev["event"] == "ai_auto_reply"

        msgs = auto_ev["data"]["messages"]
        assert len(msgs) == 2
        assert msgs[1]["sender"] == "agent"
        assert "3 to 5 business days" in msgs[1]["text_redacted"]
        assert msgs[1]["copilot_payload"]["auto_generated"] is True
        assert msgs[1]["copilot_payload"]["provider"] in ("gemini_hybrid_kb", "gemini_preloaded")
        assert msgs[1]["copilot_payload"]["match_tier"] in ("hybrid_kb", "preloaded_qa")

        action_types = {a["action_type"] for a in auto_ev["data"]["actions"]}
        assert "ai_auto_reply_10s" in action_types

    # Verify Gemini received systemInstruction + redacted customer text + KB excerpts
    assert len(captured) >= 1
    auto_call = captured[-1]
    assert "systemInstruction" in auto_call["json"]
    user_text = auto_call["json"]["contents"][0]["parts"][0]["text"]
    assert "Priya Sharma" in user_text
    assert "[REDACTED_EMAIL]" in user_text
    assert "priya@example.com" not in user_text
    assert "Billing & SLA Handbook" in user_text


def test_human_agent_reply_cancels_pending_auto_reply(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = _configure_gemini_auto_reply(monkeypatch, delay_seconds="0.18")

    token = register_and_login(client, "cancel.agent@pulsedesk.dev", "AgentPass123", "agent")
    headers = {"Authorization": f"Bearer {token}"}

    conv = client.post(
        "/api/conversations",
        headers=headers,
        json={
            "customer_id": "CUST-AR-2",
            "customer_name": "Rohan Verma",
            "customer_tier": "standard",
            "channel": "simulator",
        },
    ).json()
    cid = conv["id"]

    ws_url = f"/api/ws/conversations/{cid}?token={token}"
    with client.websocket_connect(ws_url) as ws:
        assert ws.receive_json()["event"] == "connected"

        ws.send_json({"type": "customer_message", "content": "Hello, I need help with my invoice."})
        assert ws.receive_json()["event"] == "message_created"

        # Agent replies before delay expires
        ws.send_json({"type": "agent_message", "content": "Hi Rohan, checking your invoice now!"})
        agent_ev = ws.receive_json()
        assert agent_ev["event"] == "message_created"
        assert len(agent_ev["data"]["messages"]) == 2

        # Wait past the 0.18s delay and ensure no auto-reply was inserted
        time.sleep(0.3)

    snap = client.get(f"/api/conversations/{cid}/copilot", headers=headers).json()
    assert len(snap["messages"]) == 2
    assert not any(
        (m.get("copilot_payload") or {}).get("auto_generated") for m in snap["messages"]
    )
    auto_calls = [c for c in captured if "systemInstruction" in c["json"]]
    assert len(auto_calls) == 0


def test_ws_auto_reply_falls_back_to_preloaded_qa_when_gemini_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    mgr_token = register_and_login(client, "fb.mgr@pulsedesk.dev", "ManagerPass123", "manager")
    mgr_headers = {"Authorization": f"Bearer {mgr_token}"}

    client.post(
        "/api/knowledge/qa",
        headers=mgr_headers,
        json={
            "question": "How do I enable two-factor authentication?",
            "answer": "Go to Settings -> Security -> Authenticator App to enable 2FA.",
            "category": "account",
            "keywords": ["2fa", "two-factor", "authenticator", "security"],
        },
    )

    def _failing_post(url: str, json: dict[str, Any], timeout: float = 10.0):
        raise RuntimeError("Gemini offline")

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("AUTO_REPLY_ENABLED", "true")
    monkeypatch.setenv("AUTO_REPLY_DELAY_SECONDS", "0.08")
    monkeypatch.setenv("AUTO_REPLY_GUARANTEED_FALLBACK", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(llm_adapter.httpx, "post", _failing_post)

    agent_token = register_and_login(client, "fb.agent@pulsedesk.dev", "AgentPass123", "agent")
    agent_headers = {"Authorization": f"Bearer {agent_token}"}
    conv = client.post(
        "/api/conversations",
        headers=agent_headers,
        json={
            "customer_id": "CUST-AR-4",
            "customer_name": "Kiran Rao",
            "customer_tier": "standard",
            "channel": "simulator",
        },
    ).json()

    ws_url = f"/api/ws/conversations/{conv['id']}?token={agent_token}"
    with client.websocket_connect(ws_url) as ws:
        assert ws.receive_json()["event"] == "connected"
        ws.send_json(
            {
                "type": "customer_message",
                "content": "How do I enable two-factor authentication on my account?",
            }
        )
        assert ws.receive_json()["event"] == "message_created"

        auto_ev = ws.receive_json()
        assert auto_ev["event"] == "ai_auto_reply"
        reply = auto_ev["data"]["messages"][1]
        assert reply["sender"] == "agent"
        assert "Authenticator App" in reply["text_redacted"]
        assert reply["copilot_payload"]["provider"] == "preloaded_direct_fallback"


def test_toggle_off_and_closing_ack_prevent_auto_reply(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_gemini_auto_reply(monkeypatch, delay_seconds="0.08")

    token = register_and_login(client, "toggle.agent@pulsedesk.dev", "AgentPass123", "agent")
    headers = {"Authorization": f"Bearer {token}"}

    conv = client.post(
        "/api/conversations",
        headers=headers,
        json={
            "customer_id": "CUST-AR-3",
            "customer_name": "Asha Nair",
            "customer_tier": "premium",
            "channel": "simulator",
        },
    ).json()
    cid = conv["id"]

    ws_url = f"/api/ws/conversations/{cid}?token={token}"
    with client.websocket_connect(ws_url) as ws:
        assert ws.receive_json()["event"] == "connected"

        # Pure closing acknowledgment ("ok") should not trigger auto-reply
        ws.send_json({"type": "customer_message", "content": "ok"})
        assert ws.receive_json()["event"] == "message_created"
        time.sleep(0.2)
        snap_after_ok = client.get(f"/api/conversations/{cid}/copilot", headers=headers).json()
        assert len(snap_after_ok["messages"]) == 1

        # Disable auto-reply via agent_action toggle, then send a real question
        ws.send_json(
            {
                "type": "agent_action",
                "action_type": "auto_reply_toggled",
                "payload": {"enabled": False},
            }
        )
        toggled_ev = ws.receive_json()
        assert toggled_ev["data"]["copilot"]["auto_reply_enabled"] is False

        ws.send_json({"type": "customer_message", "content": "Can I get a refund for my plan?"})
        assert ws.receive_json()["event"] == "message_created"
        time.sleep(0.2)

    snap_final = client.get(f"/api/conversations/{cid}/copilot", headers=headers).json()
    assert len(snap_final["messages"]) == 2
    assert all(m["sender"] == "customer" for m in snap_final["messages"])
