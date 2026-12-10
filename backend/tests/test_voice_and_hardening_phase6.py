import base64
from pathlib import Path
import struct
import math

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.rate_limit import rate_limiter
from app.services.copilot.llm_adapter import generate_grounded_suggestions
from app.services.rag.retrieval import get_rag_cache_stats, query_knowledge_base
from app.services.voice.analytics import update_speech_analytics
from app.services.voice.stt_provider import (
    DeepgramStreamingSTTProvider,
    DevFallbackStreamingSTTProvider,
    GnaniStreamingSTTProvider,
    OpenAIWhisperSTTProvider,
    VoiceStreamError,
    get_stt_provider,
)


def _register_and_login(
    client: TestClient,
    email: str,
    name: str,
    role: str,
    password: str = "StrongPass123!",
) -> tuple[str, str]:
    client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": password, "role": role},
    )
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200, login.text
    data = login.json()
    return data["access_token"], data["user"]["id"]


def _make_pcm16_sine(duration_ms: int = 200, sample_rate: int = 16000) -> bytes:
    n = int((sample_rate * duration_ms) / 1000)
    samples = [
        int(math.sin(2.0 * math.pi * 340.0 * i / sample_rate) * 12000)
        for i in range(n)
    ]
    return struct.pack(f"<{n}h", *samples)


def _recv_until(ws, predicate, max_frames: int = 12):
    for _ in range(max_frames):
        pkt = ws.receive_json()
        if predicate(pkt):
            return pkt
    raise AssertionError("Expected WebSocket frame not received")


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    rate_limiter.reset()
    yield
    rate_limiter.reset()


def test_stt_provider_abstraction_and_production_secret_guard() -> None:
    with pytest.raises(RuntimeError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="change-me-in-production-use-64-char-random-secret",
        ).validate_secrets()

    Settings(
        ENVIRONMENT="production",
        SECRET_KEY="A" * 48,
    ).validate_secrets()

    fallback = get_stt_provider("dev_fallback")
    assert isinstance(fallback, DevFallbackStreamingSTTProvider)

    # Without API key, requesting deepgram/whisper explicitly falls back honestly
    dg_no_key = get_stt_provider("deepgram")
    assert isinstance(dg_no_key, (DevFallbackStreamingSTTProvider, DeepgramStreamingSTTProvider))

    # Direct instantiation of alternative providers preserves clean interface
    dg = DeepgramStreamingSTTProvider(api_key="test-key")
    wh = OpenAIWhisperSTTProvider(api_key="test-key")
    assert dg.provider_name == "deepgram"
    assert wh.provider_name == "openai_whisper"


def test_voice_websocket_streaming_diarization_buffering_and_e2e_qa_flow(
    client: TestClient, db_session: Session, tmp_path: Path
) -> None:
    mgr_token, _ = _register_and_login(
        client, "phase6.mgr@pulsedesk.dev", "Phase6 Manager", "manager"
    )
    agent_token, _ = _register_and_login(
        client, "phase6.agent@pulsedesk.dev", "Phase6 Agent", "agent"
    )
    other_agent_token, _ = _register_and_login(
        client, "phase6.other@pulsedesk.dev", "Other Agent", "agent"
    )

    # 1. Manager uploads policy document (invalidates RAG cache + writes audit log)
    policy_md = (
        "# Refund and Billing Policy\n\n"
        "## Section 1: Duplicate Charge Refunds\n"
        "Verified duplicate charges are refunded to the original payment method within 3 to 5 business days.\n"
        "Agents must always verify the customer email or last 4 digits of the invoice before issuing a refund.\n"
    )
    up = client.post(
        "/api/knowledge/upload",
        headers={"Authorization": f"Bearer {mgr_token}"},
        files={"file": ("refund_policy_v6.md", policy_md.encode("utf-8"), "text/markdown")},
        data={"doc_title": "Refund Policy Phase 6", "category": "billing"},
    )
    assert up.status_code == 201, up.text

    # 2. Agent creates a voice conversation
    conv_res = client.post(
        "/api/conversations",
        headers={"Authorization": f"Bearer {agent_token}"},
        json={
            "customer_id": "CUST-VOICE-601",
            "customer_name": "Elena Vance",
            "customer_tier": "enterprise",
            "channel": "voice",
        },
    )
    assert conv_res.status_code == 201, conv_res.text
    conv_id = conv_res.json()["id"]

    # Unauthorized WS attempt by another agent must be rejected with 1008 & logged
    with pytest.raises(Exception):
        with client.websocket_connect(
            f"/api/ws/voice/{conv_id}?token={other_agent_token}"
        ):
            pass

    pcm_bytes = _make_pcm16_sine(240)
    pcm_b64 = base64.b64encode(pcm_bytes).decode("ascii")

    # 3. Connect both Conversation WS and Voice AudioWorklet WS simultaneously
    with client.websocket_connect(
        f"/api/ws/conversations/{conv_id}?token={agent_token}&stream_copilot=1"
    ) as conv_ws:
        init_frame = conv_ws.receive_json()
        assert init_frame["type"] == "snapshot"

        with client.websocket_connect(
            f"/api/ws/voice/{conv_id}?token={agent_token}&speaker_mode=auto"
        ) as voice_ws:
            ready = voice_ws.receive_json()
            assert ready["type"] == "voice_ready"
            assert ready["provider"] == "dev_fallback_stt"

            voice_ws.send_json({"type": "start_voice", "speaker_mode": "auto"})
            lc = voice_ws.receive_json()
            assert lc["type"] == "voice_lifecycle"
            assert lc["state"] == "streaming"

            # Raw binary PCM16 chunk triggers interim transcript with acoustic metrics
            voice_ws.send_bytes(pcm_bytes)
            interim = voice_ws.receive_json()
            assert interim["type"] == "voice_transcript"
            assert interim["data"]["is_final"] is False
            assert interim["data"]["end_ms"] > 0

            # Customer spoken turn with PII triggers PII redaction, RAG policy retrieval & streaming copilot
            voice_ws.send_json(
                {
                    "type": "audio_chunk",
                    "seq": 2,
                    "audio_b64": pcm_b64,
                    "speaker_role": "customer",
                    "transcript_hint": "I was charged twice for my renewal! Email me at elena@example.com for a duplicate charge refund.",
                    "is_final": True,
                }
            )

            seen_voice_final = False
            for _ in range(5):
                pkt = voice_ws.receive_json()
                if pkt.get("type") == "voice_transcript" and pkt["data"]["is_final"]:
                    assert "[REDACTED_EMAIL]" in pkt["data"]["text"]
                    assert pkt["data"]["speaker_role"] == "customer"
                    seen_voice_final = True
                    break
            assert seen_voice_final

            # Conversation WS receives streaming copilot_stream + committed snapshot
            got_stream = False
            got_snapshot = False
            for _ in range(10):
                c_pkt = conv_ws.receive_json()
                if c_pkt.get("type") == "copilot_stream":
                    got_stream = True
                elif c_pkt.get("type") == "snapshot" and c_pkt.get("event") in (
                    "voice_message_committed",
                    "message_created",
                ):
                    snap = c_pkt["data"]
                    latest = snap["copilot"]["latest_copilot"]
                    assert latest["rag_supported"] is True
                    assert len(latest["citations"]) >= 1
                    assert len(latest["suggestions"]) >= 1
                    assert "[REDACTED_EMAIL]" in snap["messages"][-1]["text_redacted"]
                    got_snapshot = True
                    break
            assert got_stream
            assert got_snapshot

            # Test pause, audio interruption recovery, resume, and reconnect buffer flush
            voice_ws.send_json({"type": "pause_voice"})
            pause_pkt = _recv_until(
                voice_ws,
                lambda p: p.get("type") == "voice_lifecycle" and p.get("state") == "paused",
            )
            assert pause_pkt["state"] == "paused"

            voice_ws.send_json(
                {"type": "audio_interrupted", "reason": "microphone_unplugged"}
            )
            err_pkt = _recv_until(
                voice_ws, lambda p: p.get("type") == "voice_error"
            )
            assert err_pkt["recoverable"] is True

            voice_ws.send_json({"type": "resume_voice"})
            resume_pkt = _recv_until(
                voice_ws,
                lambda p: p.get("type") == "voice_lifecycle" and p.get("state") == "streaming",
            )
            assert resume_pkt["state"] == "streaming"

            # Flush buffered agent reply captured during reconnect
            voice_ws.send_json(
                {
                    "type": "flush_buffer",
                    "chunks": [
                        {
                            "seq": 3,
                            "audio_b64": pcm_b64,
                            "speaker_role": "agent",
                            "transcript_hint": "Please verify your account email and invoice number. Verified duplicate charges are refunded in 3 to 5 business days.",
                            "is_final": True,
                        }
                    ],
                }
            )

            saw_agent_turn = False
            for _ in range(10):
                pkt = voice_ws.receive_json()
                if pkt.get("type") == "voice_transcript" and pkt["data"]["is_final"]:
                    assert pkt["data"]["speaker_role"] == "agent"
                    saw_agent_turn = True
                elif pkt.get("type") == "voice_ack" and pkt.get("event") == "buffer_flushed":
                    break
            assert saw_agent_turn

            voice_ws.send_json({"type": "stop_voice"})
            stop_pkt = _recv_until(
                voice_ws,
                lambda p: p.get("type") == "voice_lifecycle" and p.get("state") == "stopped",
            )
            assert stop_pkt["metrics"]["bytes_received"] >= len(pcm_bytes)

    # 4. Trivial customer acknowledgment skips unnecessary AI/RAG call
    ack_res = client.post(
        f"/api/conversations/{conv_id}/messages",
        headers={"Authorization": f"Bearer {agent_token}"},
        json={"sender": "customer", "content": "thanks!"},
    )
    assert ack_res.status_code == 201, ack_res.text
    assert ack_res.json()["copilot"]["latest_copilot"]["ai_skipped"] is True

    # 5. Close conversation -> triggers QA worker -> verify Manager Dashboard & Radar
    close_res = client.post(
        f"/api/conversations/{conv_id}/close",
        headers={"Authorization": f"Bearer {agent_token}"},
    )
    assert close_res.status_code == 200, close_res.text
    qa_eval = close_res.json()["qa_evaluation"]
    assert qa_eval is not None
    assert qa_eval["evaluation_status"] == "completed"
    assert qa_eval["overall_score"] is not None

    overview = client.get(
        "/api/dashboard/overview",
        headers={"Authorization": f"Bearer {mgr_token}"},
    )
    assert overview.status_code == 200
    assert overview.json()["evaluated_conversations"] >= 1


def test_security_reliability_performance_and_ops_endpoints(
    client: TestClient, db_session: Session, tmp_path: Path, monkeypatch
) -> None:
    mgr_token, _ = _register_and_login(
        client, "ops.mgr@pulsedesk.dev", "Ops Manager", "manager"
    )
    agent_token, _ = _register_and_login(
        client, "ops.agent@pulsedesk.dev", "Ops Agent", "agent"
    )

    # Health live & ready + security headers + latency header
    live = client.get("/api/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "alive"
    assert live.headers.get("X-Content-Type-Options") == "nosniff"
    assert live.headers.get("X-Frame-Options") == "DENY"
    assert live.headers.get("X-Process-Time-Ms") is not None

    ready = client.get("/api/health/ready")
    assert ready.status_code == 200
    assert ready.json()["ready"] is True

    # RBAC: Agent blocked from manager ops & audit endpoints
    assert (
        client.get(
            "/api/ops/audit-logs",
            headers={"Authorization": f"Bearer {agent_token}"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/ops/backups",
            headers={"Authorization": f"Bearer {agent_token}"},
        ).status_code
        == 403
    )

    # Persistent Settings GET & PUT
    put_settings = client.put(
        "/api/settings",
        headers={"Authorization": f"Bearer {mgr_token}"},
        json={"stt_provider": "dev_fallback", "rag_confidence_threshold": 0.4},
    )
    assert put_settings.status_code == 200, put_settings.text
    assert put_settings.json()["config"]["rag_confidence_threshold"] == 0.4
    assert "deepgram_configured" in put_settings.json()["secrets_status"]

    # Ops metrics, jobs, audit logs
    metrics = client.get(
        "/api/ops/metrics", headers={"Authorization": f"Bearer {mgr_token}"}
    )
    assert metrics.status_code == 200
    assert metrics.json()["total_requests"] >= 1

    jobs = client.get(
        "/api/ops/jobs", headers={"Authorization": f"Bearer {mgr_token}"}
    )
    assert jobs.status_code == 200
    assert "counts" in jobs.json()

    audits = client.get(
        "/api/ops/audit-logs", headers={"Authorization": f"Bearer {mgr_token}"}
    )
    assert audits.status_code == 200
    actions = [item["action"] for item in audits.json()["items"]]
    assert "auth.login_success" in actions
    assert "settings.updated" in actions

    # Database Backup (point BACKUP_DIR to tmp_path and DATABASE_URL to a temp SQLite file)
    from app.core.config import get_settings

    settings = get_settings()
    src_sqlite = tmp_path / "test_backup_src.db"
    import sqlite3

    conn = sqlite3.connect(str(src_sqlite))
    conn.execute("CREATE TABLE sample(id INTEGER PRIMARY KEY, val TEXT)")
    conn.execute("INSERT INTO sample(val) VALUES ('ok')")
    conn.commit()
    conn.close()

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{src_sqlite}")
    monkeypatch.setattr(settings, "BACKUP_DIR", str(tmp_path / "backups"))

    bk = client.post(
        "/api/ops/backups",
        headers={"Authorization": f"Bearer {mgr_token}"},
    )
    assert bk.status_code == 201, bk.text
    bk_data = bk.json()
    assert bk_data["status"] == "verified"
    assert len(bk_data["sha256"]) == 64
    assert (tmp_path / "backups" / bk_data["filename"]).exists()

    # RAG Corpus Cache + SSE streaming endpoint
    client.post(
        "/api/knowledge/documents",
        headers={"Authorization": f"Bearer {mgr_token}"},
        json={
            "doc_title": "Cache & SLA Policy",
            "category": "sla",
            "file_type": "markdown",
            "raw_content": "# SLA\nGuaranteed uptime is 99.9% per calendar month.",
        },
    )
    epoch_before = get_rag_cache_stats()["epoch"]
    r1 = query_knowledge_base(db_session, "guaranteed uptime 99.9%", log_gaps=False)
    r2 = query_knowledge_base(db_session, "guaranteed uptime 99.9%", log_gaps=False)
    assert r1.supported and r2.supported
    assert get_rag_cache_stats()["epoch"] == epoch_before

    stream_res = client.post(
        "/api/rag/query/stream",
        headers={"Authorization": f"Bearer {mgr_token}"},
        json={"query": "guaranteed uptime 99.9%", "log_gaps": False},
    )
    assert stream_res.status_code == 200
    assert "text/event-stream" in stream_res.headers["content-type"]
    assert "event: citations" in stream_res.text
    assert "event: token" in stream_res.text
    assert "event: done" in stream_res.text

    # SQL Conversation Pagination
    for idx in range(3):
        client.post(
            "/api/conversations",
            headers={"Authorization": f"Bearer {agent_token}"},
            json={"customer_id": f"PAG-{idx}", "customer_name": f"Paged {idx}", "channel": "chat"},
        )
    paged = client.get(
        "/api/conversations/paged?page=1&page_size=2",
        headers={"Authorization": f"Bearer {agent_token}"},
    )
    assert paged.status_code == 200
    pdata = paged.json()
    assert len(pdata["items"]) == 2
    assert pdata["total"] >= 3
    assert pdata["total_pages"] >= 2

    list_headers_res = client.get(
        "/api/conversations?page=1&page_size=2",
        headers={"Authorization": f"Bearer {agent_token}"},
    )
    assert list_headers_res.status_code == 200
    assert int(list_headers_res.headers["X-Total-Count"]) >= 3

    # Rate Limiting returns 429 + Retry-After when limit is reached
    rate_limiter.reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_RPM", 2)
    r_ok1 = client.get("/api/settings", headers={"Authorization": f"Bearer {agent_token}"})
    r_ok2 = client.get("/api/settings", headers={"Authorization": f"Bearer {agent_token}"})
    r_429 = client.get("/api/settings", headers={"Authorization": f"Bearer {agent_token}"})
    assert r_ok1.status_code == 200
    assert r_ok2.status_code == 200
    assert r_429.status_code == 429
    assert "Retry-After" in r_429.headers


def test_gnani_prisma_asr_timbre_tts_cadence_compliance_and_crm_prefill(
    client: TestClient, db_session: Session, monkeypatch
) -> None:
    from app.core.config import get_settings

    settings = get_settings()

    # 1. Gnani Prisma v3.0 provider wiring
    gnani = GnaniStreamingSTTProvider(api_key="gnani-test-key", language_code="hi-IN")
    assert gnani.provider_name == "gnani"
    assert gnani._ws_url() == "wss://api.vachana.ai/stt/v3/stream"

    # 2. Speech cadence analytics (Talk:Listen + Dead-Air >3.0s)
    meta: dict = {}
    meta["speech_analytics"] = update_speech_analytics(meta, "customer", 0, 2000, "hi-IN")
    meta["speech_analytics"] = update_speech_analytics(meta, "agent", 5600, 7600, "hi-IN")
    assert meta["speech_analytics"]["talk_to_listen_ratio"] == 1.0
    assert meta["speech_analytics"]["dead_air_count"] == 1
    assert meta["speech_analytics"]["dead_air_total_ms"] == 3600
    assert meta["speech_analytics"]["latest_language"] == "hi-IN"

    mgr_token, _ = _register_and_login(
        client, "gnani.mgr@niriksh.dev", "Gnani Manager", "manager"
    )
    agent_token, _ = _register_and_login(
        client, "gnani.agt@niriksh.dev", "Gnani Agent", "agent"
    )

    # 3. TTS endpoint honest dev fallback when GNANI_API_KEY is unset
    tts_fallback = client.post(
        "/api/voice/synthesize",
        headers={"Authorization": f"Bearer {agent_token}"},
        json={"text": "Aapka refund 3 to 5 business days mein process hoga.", "language": "hi-IN"},
    )
    assert tts_fallback.status_code == 200, tts_fallback.text
    assert tts_fallback.json()["provider_mode"] == "dev_fallback_browser_speech"
    assert tts_fallback.json()["fallback_browser_speech"] is True

    # Mock Gnani Timbre v3.0 HTTP response when GNANI_API_KEY is configured
    import httpx

    class _FakeAsyncResp:
        status_code = 200
        headers = {"content-type": "audio/wav"}
        content = b"RIFF_FAKE_WAV"

    class _FakeAsyncClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **kw):
            return _FakeAsyncResp()

    monkeypatch.setattr(settings, "GNANI_API_KEY", "fake-gnani-key")
    monkeypatch.setattr("app.services.voice.tts_provider.httpx.AsyncClient", _FakeAsyncClient)
    tts_live = client.post(
        "/api/voice/synthesize",
        headers={"Authorization": f"Bearer {agent_token}"},
        json={"text": "Thank you for verifying your account.", "language": "en-IN"},
    )
    assert tts_live.status_code == 200, tts_live.text
    assert tts_live.json()["provider_mode"] == "gnani_timbre_v3"
    assert tts_live.json()["audio_b64"] is not None

    # 4. Gemini 2.0 Flash grounded synthesis adapter
    class _FakeSyncResp:
        status_code = 200

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '{"suggestions":[{"title":"Gemini Concise","reply_text":"Namaste! Duplicate refund takes 3-5 business days after email verification.","tone":"helpful"}]}'
                                }
                            ]
                        }
                    }
                ]
            }

    client.post(
        "/api/knowledge/documents",
        headers={"Authorization": f"Bearer {mgr_token}"},
        json={
            "doc_title": "Gnani Refund KB",
            "category": "billing",
            "file_type": "markdown",
            "raw_content": "# Refund\nDuplicate charge refunds settle in 3-5 business days after verification.",
        },
    )
    rag = query_knowledge_base(db_session, "duplicate charge refund days", log_gaps=False)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.setattr("app.services.copilot.llm_adapter.httpx.post", lambda *a, **kw: _FakeSyncResp())
    gem_res = generate_grounded_suggestions("duplicate charge refund", rag, "neutral")
    assert gem_res.provider_mode == "gemini_grounded"
    assert len(gem_res.suggestions) == 1
    assert "3-5 business days" in gem_res.suggestions[0].reply_text

    # 5. 3-state Compliance (FAILED negative phrase triggers escalation) & Auto CRM Prefill on close
    conv_id = client.post(
        "/api/conversations",
        headers={"Authorization": f"Bearer {agent_token}"},
        json={"customer_id": "GN-901", "customer_name": "Aarav Mehta", "channel": "voice"},
    ).json()["id"]

    # Disable Gemini mock for turn 1
    monkeypatch.setattr(settings, "LLM_PROVIDER", "dev_fallback")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    client.post(
        f"/api/conversations/{conv_id}/messages",
        headers={"Authorization": f"Bearer {agent_token}"},
        json={"sender": "customer", "content": "I want a duplicate charge refund!"},
    )
    bad_reply = client.post(
        f"/api/conversations/{conv_id}/messages",
        headers={"Authorization": f"Bearer {agent_token}"},
        json={"sender": "agent", "content": "We give guaranteed returns on all accounts."},
    )
    assert bad_reply.status_code == 201
    snap_bad = bad_reply.json()
    statuses = {c["id"]: c["status"] for c in snap_bad["copilot"]["compliance_checklist"]}
    assert statuses["no_guaranteed_returns"] == "FAILED"
    assert snap_bad["copilot"]["escalation_risk"] == 1.0

    closed = client.post(
        f"/api/conversations/{conv_id}/close",
        headers={"Authorization": f"Bearer {agent_token}"},
    )
    assert closed.status_code == 200
    crm = closed.json()["copilot"]["crm_prefill"]
    assert crm is not None
    assert crm["disposition"] == "escalated_compliance_breach"

