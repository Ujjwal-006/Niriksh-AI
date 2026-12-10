from typing import Any

from fastapi.testclient import TestClient
import pytest

from app.core.config import get_settings
from app.services.copilot import llm_adapter
from tests.test_auth import register_and_login


class _FakeGeminiResp:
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


def test_hybrid_rag_preloaded_qa_gemini_and_unique_learning(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    mgr_token = register_and_login(
        client, "hybrid.mgr@pulsedesk.dev", "ManagerPass123", "manager"
    )
    headers = {"Authorization": f"Bearer {mgr_token}"}

    # 1. Create a pre-stored Q&A pair
    create_res = client.post(
        "/api/knowledge/qa",
        headers=headers,
        json={
            "question": "What is the refund timeline for duplicate renewal charges?",
            "answer": "Duplicate renewal charges are refunded in full within 3 to 5 business days after verifying the invoice suffix.",
            "category": "billing",
            "keywords": ["duplicate", "refund", "renewal", "charged twice"],
        },
    )
    assert create_res.status_code == 201, create_res.text
    qa_id = create_res.json()["id"]

    # Configure Gemini mock
    gemini_calls: list[dict[str, Any]] = []

    def _fake_post(url: str, json: dict[str, Any], timeout: float = 10.0):
        gemini_calls.append({"url": url, "json": json})
        user_text = json["contents"][0]["parts"][0]["text"]
        if "Pre-Stored Q&A Matches:\n[QA-1]" in user_text:
            return _FakeGeminiResp(
                "No worries! Duplicate renewal charges are refunded in full within 3 to 5 business days once we verify your invoice suffix."
            )
        return _FakeGeminiResp(
            "You can export your workspace audit logs in CSV format from Settings -> Audit Logs, or share your workspace ID if you need a custom archive."
        )

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("HYBRID_RAG_SAVE_UNIQUE_CANDIDATES", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(llm_adapter.httpx, "post", _fake_post)

    # 2. Query matching the pre-stored Q&A -> Gemini adapts pre-stored answer
    res_pre = client.post(
        "/api/rag/query",
        headers=headers,
        json={
            "query": "I was charged twice for my renewal, what is the refund timeline?",
            "allow_unique_gemini": True,
        },
    )
    assert res_pre.status_code == 200, res_pre.text
    data_pre = res_pre.json()
    assert data_pre["match_tier"] == "preloaded_qa"
    assert data_pre["answer_source"] == "gemini_preloaded"
    assert "3 to 5 business days" in data_pre["answer"]
    assert len(data_pre["preloaded_matches"]) >= 1
    assert data_pre["preloaded_matches"][0]["id"] == qa_id

    # 3. Gemini failure on pre-stored question -> direct pre-stored fallback still answers!
    def _failing_post(url: str, json: dict[str, Any], timeout: float = 10.0):
        raise RuntimeError("Gemini network timeout")

    monkeypatch.setattr(llm_adapter.httpx, "post", _failing_post)
    res_fallback = client.post(
        "/api/rag/query",
        headers=headers,
        json={
            "query": "What is the refund timeline for duplicate renewal charges?",
            "allow_unique_gemini": True,
        },
    )
    assert res_fallback.status_code == 200
    data_fb = res_fallback.json()
    assert data_fb["answer_source"] == "preloaded_direct_fallback"
    assert "3 to 5 business days" in data_fb["answer"]

    # 4. Unique question (no pre-stored match) -> Gemini answers & saves pending candidate
    monkeypatch.setattr(llm_adapter.httpx, "post", _fake_post)
    unique_q = "How can I export workspace audit logs in CSV format?"
    res_unique = client.post(
        "/api/rag/query",
        headers=headers,
        json={"query": unique_q, "allow_unique_gemini": True},
    )
    assert res_unique.status_code == 200
    data_u = res_unique.json()
    assert data_u["match_tier"] == "unique_question"
    assert data_u["answer_source"] == "gemini_unique"
    assert "Audit Logs" in data_u["answer"]

    # Candidate is saved as pending_review (is_approved=False)
    pending_list = client.get(
        "/api/knowledge/qa?is_approved=false", headers=headers
    ).json()
    assert any(item["question"] == unique_q and item["source"] == "gemini_generated" for item in pending_list)
    cand_id = next(item["id"] for item in pending_list if item["question"] == unique_q)

    # Approve the Gemini-generated Q&A -> future query hits preloaded_qa directly!
    approve_res = client.patch(
        f"/api/knowledge/qa/{cand_id}",
        headers=headers,
        json={"is_approved": True},
    )
    assert approve_res.status_code == 200
    assert approve_res.json()["is_approved"] is True

    res_promoted = client.post(
        "/api/rag/query",
        headers=headers,
        json={"query": unique_q, "allow_unique_gemini": True},
    )
    assert res_promoted.status_code == 200
    assert res_promoted.json()["match_tier"] == "preloaded_qa"
