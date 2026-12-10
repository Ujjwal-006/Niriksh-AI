# System Architecture — Niriksh AI (Phases 1–6)

## 1. Overview

**Niriksh AI** is a full-stack customer support intelligence platform pairing a **Real-Time Agent Copilot** (text & streaming voice) with an **Automated Post-Conversation QA Radar**.

All core subsystems operate against persistent database records, authenticated RBAC sessions, and explicit provider abstractions with deterministic local development fallbacks when external API keys or Redis/PostgreSQL services are not configured.

---

## 2. End-to-End Architecture

```text
+-----------------------------------------------------------------------------------+
|                        Frontend (Next.js 15 App Router + React)                   |
|  - Monochromatic Design System (#DEDEDE bg / #F0EEEE cards / #111111 primary)     |
|  - AudioWorklet PCM16 Capture (/worklets/pcm-processor.js -> 16kHz Int16 ring)    |
|  - Agent Live Workspace (/agent) & Customer Simulator (/simulator)                |
|  - Manager QA Radar (/dashboard, /qa, /analytics, /team)                          |
|  - Knowledge Base Manager (/knowledge) & Ops/Audit/Backups Console (/settings)    |
+-------------------+-----------------------------------+---------------------------+
                    | HTTPS / REST (JWT Bearer)         | WSS / WebSocket
                    v                                   v
+-----------------------------------------------------------------------------------+
|                     FastAPI Backend + Hardening Middleware                        |
|  - HardeningObservabilityMiddleware:                                              |
|      * Correlation X-Request-ID, JSON/Text structured logging                     |
|      * Fixed-window Rate Limiting (Redis atomic INCR + in-memory fallback)        |
|      * Security Headers (nosniff, DENY, Referrer-Policy, HSTS in prod)            |
|      * Per-route p50/p95 Latency & Error Metrics + Global Exception Handler       |
|  - Auth & RBAC (PBKDF2-SHA256 310k iters, JWT HS256, Agent/Manager/Admin guards)  |
|  - Voice WebSocket (/api/ws/voice/{id}):                                          |
|      * Binary PCM16 + JSON control frames, Audio Buffering & Reconnect Flush      |
|      * BaseSTTProvider -> Deepgram Nova-2 WS | OpenAI Whisper | DevFallbackSTT    |
|      * Speaker Diarization (customer vs agent) + millisecond timestamps           |
|  - Conversation WebSocket (/api/ws/conversations/{id}):                           |
|      * Non-blocking DB/RAG/LLM offloading via anyio.to_thread.run_sync            |
|      * Streaming copilot_stream suggestion deltas + full snapshot broadcast       |
|  - Hybrid RAG Engine:                                                             |
|      * PDF/Markdown/CSV ingestion + heading/clause chunking                       |
|      * Vector similarity (pgvector / cosine) + cached BM25 + RRF + Reranker       |
|      * Confidence thresholding, suppression, conflict & knowledge gap logging       |
|  - Automated QA Engine:                                                           |
|      * Module A: Pydantic-validated LLM QA Judge (0-100 rubric + evidence)        |
|      * Module B: Deterministic Compliance Rule Engine (non-overridable caps)        |
|      * Radar prioritization (bottom 5-10% + auto-flags) & human override w/ reason|
|  - Operations & Security Services:                                                |
|      * Immutable AuditLog trail, Atomic DB Backups (SQLite API / pg_dump), Jobs   |
+-------------------+-----------------------------------+---------------------------+
                    |                                   |
                    v                                   v
+---------------------------------------+   +---------------------------------------+
| PostgreSQL 16 + pgvector (or SQLite)  |   | Redis 7 + Celery Worker               |
| - Users, Teams, Conversations         |   | - Async Post-Conversation QA Queue    |
| - Redacted Messages, AgentActions     |   | - Retry Handling (max 3) & Job Logs   |
| - KB Documents & 384-d Embeddings     |   | - Distributed Rate-Limiting Counters  |
| - QA Evaluations, Flags, Evidence     |   | - Honest Inline Fallback if Offline   |
| - AuditLogs, SystemSettings           |   |                                       |
+---------------------------------------+   +---------------------------------------+
```

---

## 3. Data Flow (Text & Voice E2E Lifecycle)

1. **Ingress & Security**: HTTP/WS requests pass JWT authentication, RBAC ownership verification, rate limiting, and `X-Request-ID` tracing.
2. **Voice Streaming (Optional)**: Browser `AudioWorklet` (`pcm-processor.js`) resamples audio to 16 kHz mono Int16 PCM and streams binary frames to `/api/ws/voice/{id}` (buffering up to 60 frames locally on disconnect and flushing via `flush_buffer`).
3. **STT & Diarization**: `DeepgramStreamingSTTProvider` (or `OpenAIWhisperSTTProvider` / `DevFallbackStreamingSTTProvider`) emits interim and final timestamped segments attributed to `customer` or `agent`.
4. **PII Redaction & NLU**: `redact_pii` strips emails, phones, cards, SSNs, and API keys before database storage or AI inference. `detect_intent_and_sentiment` computes intent, sentiment score, and escalation risk.
5. **AI Optimization & Hybrid RAG**: Trivial acknowledgments (`"hi"`, `"thanks!"`) and repeated identical turns skip redundant RAG/LLM invocations. Substantive customer queries hit the cached BM25 + vector hybrid retriever and stream copilot suggestion tokens (`copilot_stream`) before broadcasting the full `snapshot`.
6. **Agent Review & Closure**: Agents review/edit/send suggestions manually (AI never auto-sends). Closing a conversation transitions status to `closed` and dispatches `enqueue_qa_evaluation`.
7. **Post-Conversation QA & Manager Radar**: Module A (LLM Judge) and Module B (Deterministic Compliance Rules) evaluate the sanitized transcript, store evidence references, compute auto-flags and priority deciles, and surface results on `/dashboard`, `/qa`, and `/analytics`, where managers can submit human overrides (logged in `audit_logs`).

---

## 4. Remaining Limitations

1. **External AI & STT Credentials Required for Neural Mode**: Without `DEEPGRAM_API_KEY` and `OPENAI_API_KEY`/`GEMINI_API_KEY`/`ANTHROPIC_API_KEY`, the platform runs explicit deterministic fallbacks (`dev_fallback_stt`, `grounded_template_fallback`, `deterministic_hash_384d`). Live neural STT accuracy and generative LLM phrasing require valid API keys.
2. **Local Windows Dev Environment vs. Containerized Postgres/Redis**: Local tests and verification on this workstation run against SQLite + inline QA execution fallback because Docker/PostgreSQL/Redis daemons are not running natively on the host. Full pgvector HNSW/IVFFlat vector indexing and Celery distributed worker execution require running the `docker-compose.yml` stack.
3. **In-Memory Telemetry & RAG Cache Scope**: `APIMetricsTracker` and the BM25 corpus cache live per backend worker process; multi-replica horizontal scaling should export metrics to Prometheus/OpenTelemetry and share cache invalidation via Redis Pub/Sub.
4. **Audio Capture Hardware in Headless Environments**: Browser `AudioWorklet` microphone streaming (`getUserMedia`) requires HTTPS (or `localhost`) and user permission; headless/automated browsers or machines without microphones use the built-in `Stream PCM16 Voice Turn` synthetic audio workflow.
5. **Single-Tenant Organization Model**: Current RBAC separates `agent`, `manager`, and `admin` across teams within one workspace; multi-tenant organization partitioning (`org_id` row-level isolation) is not yet implemented.
