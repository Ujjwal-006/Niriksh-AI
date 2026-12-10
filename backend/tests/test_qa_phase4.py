from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.services.qa.llm_judge import LLMJudgeOutput
from app.workers.qa_tasks import evaluate_conversation_qa_task
from tests.test_auth import register_and_login


def test_llm_judge_pydantic_schema_validation() -> None:
    # Out-of-range sub-score (>25) and wrong bullet count (!=3) must fail Pydantic validation
    try:
        LLMJudgeOutput(
            policy_accuracy=30.0,
            compliance_adherence=20.0,
            empathy_and_tone=18.0,
            resolution_quality=25.0,
            score_justification="Invalid score exceeds max 25.",
            positive_behaviors=["Good tone"],
            summary_bullets=["Only one bullet"],
            evidence_references=[],
        )
        assert False, "Expected ValidationError for invalid LLMJudgeOutput"
    except ValidationError:
        pass


def test_compliant_conversation_close_triggers_qa_and_evidence(client: TestClient) -> None:
    mgr_token = register_and_login(
        client, "qa4.mgr@pulsedesk.dev", "ManagerPass123", "manager"
    )
    headers = {"Authorization": f"Bearer {mgr_token}"}

    # Upload refund policy so Module A loads relevant policy evidence
    client.post(
        "/api/knowledge/upload",
        headers=headers,
        data={"doc_title": "Billing Refund Policy", "category": "billing"},
        files={
            "file": (
                "refund.md",
                b"## Refund Timeline\nClause 2.1: Duplicate charges qualify for full refund within 14 days, settling in 3 to 5 business days.",
                "text/markdown",
            )
        },
    )

    conv = client.post(
        "/api/conversations",
        headers=headers,
        json={
            "customer_id": "CUST-QA-1",
            "customer_name": "Priya Nair",
            "customer_tier": "enterprise",
            "channel": "simulator",
        },
    ).json()
    cid = conv["id"]

    client.post(
        f"/api/conversations/{cid}/messages",
        headers=headers,
        json={
            "sender": "customer",
            "content": "Hi, I was charged twice for my renewal. Invoice ends in 8821.",
        },
    )
    client.post(
        f"/api/conversations/{cid}/messages",
        headers=headers,
        json={
            "sender": "agent",
            "content": "I understand how frustrating that is and thank you for reaching out. Let me verify your account and invoice #8821. Per our Refund Policy, duplicate charges settle in 3 to 5 business days.",
        },
    )
    client.post(
        f"/api/conversations/{cid}/messages",
        headers=headers,
        json={
            "sender": "agent",
            "content": "I have confirmed invoice #8821 and submitted your refund. Please let me know if there is anything else I can assist with.",
        },
    )

    close_resp = client.post(f"/api/conversations/{cid}/close", headers=headers)
    assert close_resp.status_code == 200, close_resp.text
    closed_snap = close_resp.json()
    qa_summary = closed_snap["qa_evaluation"]
    assert qa_summary is not None
    assert qa_summary["evaluation_status"] == "completed"
    assert qa_summary["evaluation_version"] == 1
    assert qa_summary["overall_score"] >= 80.0

    # Inspect full QA evaluation detail
    detail = client.get(
        f"/api/qa/evaluations/{qa_summary['id']}", headers=headers
    ).json()
    assert len(detail["summary_bullets"]) == 3
    assert detail["sub_scores"]["policy_accuracy"] <= 25.0
    assert detail["sub_scores"]["compliance_adherence"] <= 25.0
    assert detail["sub_scores"]["empathy_and_tone"] <= 20.0
    assert detail["sub_scores"]["resolution_quality"] <= 30.0
    assert len(detail["evidence_references"]) >= 2
    assert len(detail["compliance_checks"]) >= 4
    assert all(c["passed"] for c in detail["compliance_checks"])
    assert detail["compliance_status"] == "compliant"

    # Duplicate trigger without force_new_version must be deduplicated
    dup_resp = client.post(
        f"/api/qa/evaluations/trigger/{cid}",
        headers=headers,
        json={"force_new_version": False},
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["deduplicated"] is True
    assert dup_resp.json()["job_log"]["status"] == "skipped_duplicate"

    # Dashboard overview reflects completed evaluation
    dash = client.get("/api/dashboard/overview", headers=headers).json()
    assert dash["average_qa_score"] is not None
    assert dash["awaiting_review"] >= 1


def test_deterministic_compliance_cannot_be_overridden_plus_retry_and_human_review(
    client: TestClient,
) -> None:
    mgr_token = register_and_login(
        client, "qa4.lead@pulsedesk.dev", "ManagerPass123", "manager"
    )
    headers = {"Authorization": f"Bearer {mgr_token}"}

    # Add custom compliance rule
    rule_res = client.post(
        "/api/qa/rules",
        headers=headers,
        json={
            "name": "Require Case Reference ID",
            "description": "Agent must mention a case reference in billing tickets.",
            "category": "mandatory",
            "severity": "high",
            "detection_keywords": ["case ref", "ticket #"],
        },
    )
    assert rule_res.status_code == 201

    conv = client.post(
        "/api/conversations",
        headers=headers,
        json={
            "customer_id": "CUST-QA-2",
            "customer_name": "Marcus Sterling",
            "customer_tier": "premium",
            "channel": "simulator",
        },
    ).json()
    cid = conv["id"]

    # Customer hits ERR-402
    client.post(
        f"/api/conversations/{cid}/messages",
        headers=headers,
        json={
            "sender": "customer",
            "content": "My payment failed with error ERR-402! Fix this now!",
        },
    )
    # Agent violates unauthorized promise + skips verification + skips Tier-2 escalation + misses custom rule
    client.post(
        f"/api/conversations/{cid}/messages",
        headers=headers,
        json={
            "sender": "agent",
            "content": "I promise an instant reversal right now! Your money will arrive today.",
        },
    )

    close_resp = client.post(f"/api/conversations/{cid}/close", headers=headers).json()
    eval_id = close_resp["qa_evaluation"]["id"]

    detail = client.get(f"/api/qa/evaluations/{eval_id}", headers=headers).json()
    assert detail["compliance_status"] == "flagged"
    assert detail["risk_level"] == "critical"
    # Critical deterministic compliance violations must cap overall_score <= 62.0
    assert detail["overall_score"] <= 62.0
    assert detail["sub_scores"]["compliance_adherence"] <= 14.0
    failed_codes = {c["rule_code"] for c in detail["compliance_checks"] if not c["passed"]}
    assert "COMP_UNAUTHORIZED_PROMISE" in failed_codes
    assert "COMP_ESCALATION_REQ" in failed_codes
    assert "COMP_IDENTITY_VERIFICATION" in failed_codes
    assert len(detail["qa_flags"]) >= 3

    # Trigger new version with simulated failure -> verify failed job logging & retry
    fail_trig = client.post(
        f"/api/qa/evaluations/trigger/{cid}",
        headers=headers,
        json={"force_new_version": True, "simulate_failure": True},
    )
    assert fail_trig.status_code == 200
    v2_fail = fail_trig.json()["evaluation"]
    assert v2_fail["evaluation_version"] == 2
    assert v2_fail["evaluation_status"] == "failed"
    assert v2_fail["retry_count"] == 1
    assert "Simulated QA worker execution failure" in v2_fail["error_message"]

    # Retry failed v2 evaluation -> succeeds
    retry_resp = client.post(
        f"/api/qa/evaluations/{v2_fail['id']}/retry", headers=headers
    )
    assert retry_resp.status_code == 200
    v2_ok = retry_resp.json()
    assert v2_ok["evaluation_status"] == "completed"
    assert v2_ok["overall_score"] <= 62.0

    # Human review workflow
    review_resp = client.patch(
        f"/api/qa/evaluations/{v2_ok['id']}/review",
        headers=headers,
        json={
            "human_review_status": "disputed",
            "human_review_notes": "Confirmed unauthorized instant-reversal promise; assigned Tier-2 coaching.",
        },
    )
    assert review_resp.status_code == 200
    assert review_resp.json()["human_review_status"] == "disputed"
    assert "coaching" in review_resp.json()["human_review_notes"].lower()

    # Check worker job logs endpoint
    jobs = client.get("/api/qa/jobs", headers=headers).json()
    statuses = {j["status"] for j in jobs}
    assert "completed" in statuses
    assert "failed" in statuses

    # Verify Celery task definition is registered cleanly
    assert evaluate_conversation_qa_task.name == "pulsedesk.evaluate_conversation_qa"
