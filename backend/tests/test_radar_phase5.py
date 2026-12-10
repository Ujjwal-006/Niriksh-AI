import csv
import io

from fastapi.testclient import TestClient

from tests.test_auth import register_and_login


def test_seeded_dashboard_radar_filters_bottom_decile_and_exports(
    client: TestClient,
) -> None:
    mgr_token = register_and_login(
        client, "radar.mgr@pulsedesk.dev", "ManagerPass123", "manager"
    )
    headers = {"Authorization": f"Bearer {mgr_token}"}

    # 1. Seed realistic multi-team development conversations
    seed_res = client.post("/api/dev/seed", headers=headers)
    assert seed_res.status_code == 200
    assert seed_res.json()["seeded"] is True

    # 2. Verify Dashboard Overview & Analytics Radar metrics from real DB rows
    overview = client.get("/api/dashboard/overview", headers=headers).json()
    assert overview["data_source"] == "database"
    assert overview["total_conversations"] == 8
    assert overview["evaluated_conversations"] == 7
    assert overview["average_qa_score"] is not None
    assert overview["compliance_violations"] >= 1
    assert overview["low_resolution_rate"] > 0.0
    assert overview["high_risk_conversations"] >= 1
    assert len(overview["qa_score_trend"]) >= 1
    assert len(overview["compliance_trend"]) >= 1
    assert len(overview["fcr_trend"]) >= 1
    assert len(overview["agent_leaderboard"]) == 4
    assert len(overview["team_performance"]) == 2
    assert overview["knowledge_gap_summary"]["total_gaps"] >= 2

    # 3. Verify Radar Queue prioritizes bottom 10% & auto-flags
    radar = client.get("/api/qa/radar?page=1&page_size=10", headers=headers).json()
    assert radar["total"] == 8
    assert radar["bottom_decile_count"] >= 1
    first_item = radar["items"][0]
    assert first_item["is_bottom_decile"] is True
    assert "compliance_violation" in first_item["auto_flags"]

    # 4. Verify Filters: violations only, sentiment, resolution status, score range, team
    viol_only = client.get(
        "/api/qa/radar?has_violations=true", headers=headers
    ).json()
    assert viol_only["total"] >= 1
    assert all(
        it["compliance_status"] == "flagged" for it in viol_only["items"]
    )

    angry_only = client.get("/api/qa/radar?sentiment=angry", headers=headers).json()
    assert angry_only["total"] >= 1
    assert all(it["sentiment"] == "angry" for it in angry_only["items"])

    unresolved_only = client.get(
        "/api/qa/radar?resolution_status=unresolved", headers=headers
    ).json()
    assert unresolved_only["total"] >= 1
    assert all(
        "unresolved_issue" in it["auto_flags"] for it in unresolved_only["items"]
    )

    bottom_only = client.get(
        "/api/qa/radar?priority_only=bottom_10_pct", headers=headers
    ).json()
    assert bottom_only["total"] == radar["bottom_decile_count"]
    assert all(it["is_bottom_decile"] for it in bottom_only["items"])

    # 5. Verify Export CSV & JSON
    csv_resp = client.get("/api/qa/export?format=csv", headers=headers)
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    rows = list(csv.reader(io.StringIO(csv_resp.text)))
    assert len(rows) == 9  # header + 8 records

    json_resp = client.get("/api/qa/export?format=json", headers=headers)
    assert json_resp.status_code == 200
    assert len(json_resp.json()["items"]) == 8


def test_real_conversation_updates_radar_and_supports_human_override(
    client: TestClient,
) -> None:
    mgr_token = register_and_login(
        client, "radar.lead@pulsedesk.dev", "ManagerPass123", "manager"
    )
    headers = {"Authorization": f"Bearer {mgr_token}"}

    # Upload policy and run a real live conversation through Copilot -> Close -> QA -> Radar
    client.post(
        "/api/knowledge/upload",
        headers=headers,
        data={"doc_title": "Refund Policy Live", "category": "billing"},
        files={
            "file": (
                "policy.md",
                b"## Refund Window\nClause 2.1: Duplicate charges qualify for full refund within 14 days, settling in 3 to 5 business days.",
                "text/markdown",
            )
        },
    )

    conv = client.post(
        "/api/conversations",
        headers=headers,
        json={
            "customer_id": "CUST-REAL-701",
            "customer_name": "Claire Temple",
            "customer_tier": "enterprise",
            "channel": "simulator",
        },
    ).json()
    cid = conv["id"]

    turn1 = client.post(
        f"/api/conversations/{cid}/messages",
        headers=headers,
        json={
            "sender": "customer",
            "content": "I was charged twice on my renewal! Invoice ends in 4412.",
        },
    ).json()
    sug = turn1["copilot"]["latest_copilot"]["suggestions"][0]

    # Agent copies and sends grounded suggestion
    client.post(
        f"/api/conversations/{cid}/actions",
        headers=headers,
        json={"action_type": "copied_suggestion", "payload": {"suggestion_id": sug["id"]}},
    )
    client.post(
        f"/api/conversations/{cid}/messages",
        headers=headers,
        json={
            "sender": "agent",
            "content": f"Thank you for reaching out. I verified invoice #4412. {sug['reply_text']}",
            "action_type": "edited_and_sent",
            "suggestion_id": sug["id"],
        },
    )

    closed = client.post(f"/api/conversations/{cid}/close", headers=headers).json()
    eval_id = closed["qa_evaluation"]["id"]

    # Inspect full conversation detail for manager review
    detail = client.get(f"/api/qa/evaluations/{eval_id}", headers=headers).json()
    assert len(detail["transcript"]) == 2
    assert len(detail["retrieved_policies"]) >= 1
    assert len(detail["suggestions_history"]) >= 1
    assert any(a["action_type"] == "edited_and_sent" for a in detail["agent_actions"])
    original_score = detail["overall_score"]

    # Override without reason must fail 400
    bad_override = client.patch(
        f"/api/qa/evaluations/{eval_id}/review",
        headers=headers,
        json={
            "human_review_status": "reviewed",
            "override_overall_score": 95.0,
            "override_reason": "no",
        },
    )
    assert bad_override.status_code == 400

    # Valid human score override with reason
    good_override = client.patch(
        f"/api/qa/evaluations/{eval_id}/review",
        headers=headers,
        json={
            "human_review_status": "approved",
            "human_review_notes": "Clean handling with proper verification.",
            "override_overall_score": 96.5,
            "override_reason": "Agent demonstrated exemplary tone and complete policy citation.",
        },
    )
    assert good_override.status_code == 200
    overridden = good_override.json()
    assert overridden["overall_score"] == 96.5
    assert overridden["human_override_score"] == 96.5
    assert overridden["original_ai_score"] == original_score
    assert overridden["human_review_status"] == "approved"

    # Radar & Analytics reflect the real conversation and overridden score
    radar = client.get("/api/qa/radar?q=CUST-REAL-701", headers=headers).json()
    assert radar["total"] == 1
    assert radar["items"][0]["overall_score"] == 96.5

    analytics = client.get("/api/analytics/radar", headers=headers).json()
    assert analytics["total_conversations"] == 1
    assert analytics["average_qa_score"] == 96.5
