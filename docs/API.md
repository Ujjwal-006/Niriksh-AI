# Niriksh AI — API Documentation

Base URL: `/api`

## Phase 1 Endpoints (Implemented)

### Health
- `GET /api/health`
  - **Auth**: Public
  - **Response**: Honest status (`ok` or `degraded`) with live database and Redis connection checks.

### Authentication, Users & Teams
- `POST /api/auth/register` — Register user (`name`, `email`, `password`, `role`)
- `POST /api/auth/login` — Authenticate and receive Bearer JWT + user profile
- `GET /api/auth/me` — Get current authenticated user
- `GET /api/auth/users` — List all users (`manager` or `admin` only)
- `PATCH /api/auth/users/{user_id}/role` — Update role/team/active status (`admin` only)
- `GET /api/teams` — List teams (`manager` or `admin` only)
- `POST /api/teams` — Create team (`admin` only)

### Dashboard, QA Radar, Analytics & Export
- `GET /api/dashboard/overview` — Manager QA Radar KPIs (`total_conversations`, `evaluated_conversations`, `average_qa_score`, `compliance_violations`, `low_resolution_rate`, `high_risk_conversations`, `awaiting_review`), trends, leaderboard, teams, KB gaps, and priority bottom-10% tickets
- `GET /api/analytics/radar` — Full analytics dataset (agent leaderboard, team performance, QA score trend, compliance trend, FCR trend, sentiment distribution, KB gaps)
- `GET /api/qa/radar` — Paginated, sortable, filterable QA Review Queue (`date_from`, `date_to`, `agent_id`, `team_id`, `min_score`, `max_score`, `has_violations`, `sentiment`, `resolution_status`, `priority_only=bottom_10_pct|auto_flagged`)
- `GET /api/qa/export` — Downloadable QA Radar report (`?format=csv|json` with active filters)
- `GET /api/conversations` — List conversations with search/status/channel filters, scoped by role
- `POST /api/conversations` — Start a new conversation (records `conversation_started`)
- `GET /api/conversations/{conversation_id}` — Conversation detail with redacted messages
- `GET /api/conversations/{conversation_id}/copilot` — Full real-time copilot snapshot (transcript, NLU, trajectory, checklist, suggestions, actions)
- `POST /api/conversations/{conversation_id}/messages` — Send `customer` or `agent` turn (redacts PII before AI/DB, runs RAG + grounded suggestions, broadcasts via WS)
- `POST /api/conversations/{conversation_id}/pause` — Pause active conversation
- `POST /api/conversations/{conversation_id}/resume` — Resume paused/closed conversation
- `POST /api/conversations/{conversation_id}/close` — Close conversation
- `POST /api/conversations/{conversation_id}/actions` — Record agent actions (`copied_suggestion`, `checklist_toggled`, etc.)
- `WS /api/ws/conversations/{conversation_id}?token=<jwt>` — Native WebSocket stream for synchronized Agent Live Workspace & Customer Simulator events (`snapshot`, `message_created`, `conversation_status`, `action_recorded`, `ping`/`pong`)
- `GET /api/knowledge/documents` — List active knowledge base documents (`?q=` search)
- `GET /api/knowledge/documents/{document_id}` — Document details with indexed chunks, sections, clauses, and page numbers
- `POST /api/knowledge/upload` — Multipart upload (`.pdf`, `.md`, `.csv`) with validation, semantic chunking, embedding, and versioning/replacement (`manager`/`admin`)
- `POST /api/knowledge/documents` — Create and index markdown/text document (`manager`/`admin`)
- `POST /api/knowledge/reindex` — Re-chunk and re-embed active documents (`manager`/`admin`)
- `DELETE /api/knowledge/documents/{document_id}` — Delete document and cascade chunks (`manager`/`admin`)
- `POST /api/rag/query` — Hybrid retrieval (Vector + BM25 + RRF + Reranking) with confidence thresholding, answer suppression, conflict detection, citations, and gap logging
- `GET /api/knowledge/gaps` — List logged low-confidence knowledge gaps
- `PATCH /api/knowledge/gaps/{gap_id}` — Update knowledge gap resolution status (`manager`/`admin`)
- `GET /api/qa/evaluations` — List latest (or `?include_all_versions=true`) QA evaluations scoped by role
- `GET /api/qa/evaluations/{evaluation_id}` — Detailed QA report (sub-scores 0–25/25/20/30, 3-bullet summary, justification, behaviors, missed opportunities, `qa_flags`, `evidence_references`, `compliance_checks`, `job_logs`)
- `POST /api/qa/evaluations/trigger/{conversation_id}` — Trigger evaluation or create next `evaluation_version` (`manager`/`admin`)
- `POST /api/qa/evaluations/{evaluation_id}/retry` — Retry failed QA evaluation (`manager`/`admin`)
- `PATCH /api/qa/evaluations/{evaluation_id}/review` — Submit human review (`approved`, `reviewed`, `disputed`, notes) (`manager`/`admin`)
- `GET /api/qa/jobs` — Inspect `qa_job_logs` (queued, retrying, failed, deduplicated) (`manager`/`admin`)
- `GET /api/qa/rules`, `POST /api/qa/rules`, `DELETE /api/qa/rules/{rule_id}` — Manage custom deterministic compliance rules
- `GET /api/agents/performance` — Agent performance metrics scoped by role
- `POST /api/dev/seed` — Development-only explicit seeding of sample teams, agents, conversations, KB docs, and QA evaluations into the database

### Phase 6: Voice Extension, Streaming RAG & Operations Hardening
- `WS /api/ws/voice/{conversation_id}?token=<jwt>&speaker_mode=auto|customer|agent` — Real-time AudioWorklet 16 kHz PCM16 streaming WebSocket supporting binary audio chunks, Deepgram/Whisper/fallback STT, speaker diarization, timestamps, pause/resume/stop lifecycle, interruption handling, and `flush_buffer` reconnect recovery
- `POST /api/rag/query/stream` — Server-Sent Events (`text/event-stream`) streaming policy citations (`citations`), incremental grounded answer chunks (`token`), and final payload (`done`)
- `GET /api/conversations/paged?page=1&page_size=20&status=...&channel=...&q=...` — SQL-paginated conversation history (`X-Total-Count` headers also returned on `GET /api/conversations`)
- `GET /api/health/live` & `GET /api/health/ready` — Container liveness and full dependency/provider readiness probes
- `GET /api/settings` & `PUT /api/settings` — Persistent workspace AI/voice/security settings with masked secret readiness status (Manager/Admin write)
- `GET /api/ops/metrics` — Per-route p50/p95/avg latency percentiles, rate limiter backend, active WebSocket connections, and recent errors (Manager/Admin)
- `GET /api/ops/jobs` — Background QA worker queue counts (`queued`, `processing`, `completed`, `retrying`, `failed`) and job execution logs (Manager/Admin)
- `GET /api/ops/audit-logs` — Paginated security & operational audit log trail (Manager/Admin)
- `GET /api/ops/backups` & `POST /api/ops/backups` — List and trigger SHA-256 verified atomic database backups (Manager/Admin)
