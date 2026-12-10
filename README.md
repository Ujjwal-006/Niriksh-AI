# Niriksh AI — Real-Time Agent Copilot & Automated QA Radar

**Niriksh AI** is a full-stack customer support intelligence platform combining a **Real-Time Text & Multilingual Voice Agent Copilot** with an **Automated Post-Conversation Quality Assurance Radar**.

Built with **FastAPI**, **Next.js 15 (App Router)**, **PostgreSQL + pgvector**, **Redis + Celery**, **WebSockets + Browser AudioWorklet**, **Hybrid RAG (Vector + BM25 + Pre-Stored Q&A)**, and **Gnani.ai / Gemini / OpenAI** adapters (with explicit deterministic fallbacks when API keys or external services are offline).

---

## Core Capabilities

### 1. Live Agent Workspace (`/agent`) & Customer Simulator (`/simulator`)
- **Synchronized WebSocket Rooms** (`/api/ws/conversations/{id}`): Real-time message delivery, live intent & sentiment detection, escalation risk scoring, and per-turn sentiment trajectory.
- **Live Mic Multilingual Voice Mode** (`/api/ws/voice/{id}`):
  - Browser `AudioWorklet` ([pcm-processor.js](frontend/public/worklets/pcm-processor.js)) captures and resamples microphone input to **16 kHz mono Int16 PCM** with live VU meter feedback, bounded 60-chunk reconnect buffering, and interruption recovery.
  - Pluggable `BaseSTTProvider` supporting **Gnani.ai Prisma v3.0** (`wss://api.vachana.ai/stt/v3/stream` with automatic Indian language / Hinglish detection), **Deepgram Nova-2**, **OpenAI Whisper**, and an explicit **Dev Fallback STT**.
  - **Gnani Timbre v3.0 TTS** (`POST /api/voice/synthesize`) with **Insert & Speak** playback in the Agent Workspace (and browser Web Speech API fallback when `GNANI_API_KEY` is absent).
  - **Speech Cadence Analytics**: Tracks live **Talk-to-Listen ratio**, **Dead-Air gaps (`> 3.0s`)**, and detected languages.
- **3-State Dynamic Compliance Checklist**: Evaluates required rules (`PENDING` → `PASSED` / `FAILED`) with matched evidence excerpts, timestamps, and negative-phrase escalation (`no_guaranteed_returns`).
- **Delayed AI Auto-Reply**: Optional configurable idle fallback (`AUTO_REPLY_ENABLED`, `AUTO_REPLY_DELAY_SECONDS`) that can respond automatically when an agent does not reply within the delay window, and cancels immediately when the agent intervenes.
- **Auto CRM Prefill**: Generates structured issue summary, disposition code, compliance count, and follow-up action upon call closure.

### 2. Knowledge Base & Hybrid RAG Engine (`/knowledge`)
- **Document Ingestion**: Supports **PDF**, **Markdown**, and **FAQ CSV** uploads with MIME/size/content validation, heading/clause-aware chunking, versioning, replacement, and re-indexing.
- **Hybrid Retrieval**: Combines semantic vector similarity (`pgvector` / cosine fallback), cached **BM25** lexical scoring, Reciprocal Rank Fusion (RRF), calibrated reranking, confidence thresholding, suppression, policy conflict detection, and Knowledge Gap tracking.
- **Pre-Stored Q&A & Self-Learning** (`/api/knowledge/qa`): Seeds 6 starter Q&A pairs in development mode, matches high-confidence pre-stored Q&As, and optionally saves learned unique Q&A candidates for manager approval.
- **Streaming Retrieval**: Server-Sent Events endpoint (`POST /api/rag/query/stream`) plus WebSocket `copilot_stream` partial reply deltas.

### 3. Automated QA Engine & Manager QA Radar (`/dashboard`, `/qa`, `/analytics`, `/team`)
- **Two-Module Post-Close Evaluation**:
  - **Module A (LLM QA Judge)**: Pydantic-validated 0–100 rubric across Policy Accuracy (0–25), Compliance Adherence (0–25), Empathy & Tone (0–20), and Resolution Quality (0–30) with transcript evidence references and 3-bullet summaries.
  - **Module B (Deterministic Compliance Rule Engine)**: Non-overridable deterministic rule checks that cap LLM scores when critical compliance violations occur.
- **Manager Radar & Analytics**: Bottom 5–10% priority queue, multi-filter search & sorting, full sanitized transcript drawer, human score override with mandatory reason, agent leaderboard, team rollups, trend charts, Knowledge Gap reports, and CSV/JSON exports.

### 4. Security, Reliability & Operations Hardening (`/settings`)
- **Auth & RBAC**: PBKDF2-SHA256 password hashing (310,000 iterations), JWT Bearer auth (`agent`, `manager`, `admin`), and strict WebSocket room authorization.
- **Security Controls**: Automatic PII redaction before storage/AI processing, fixed-window rate limiting (Redis primary + circuit-breaker memory fallback returning `429` + `Retry-After`), security headers, and startup `SECRET_KEY` enforcement in production.
- **Observability & Ops**: Correlation `X-Request-ID` with text/JSON structured logging, per-route p50/p95 API latency metrics (`/api/ops/metrics`), QA job monitor (`/api/ops/jobs`), immutable audit logs (`/api/ops/audit-logs`), SHA-256 verified atomic database backups (`/api/ops/backups`), and `/api/health`, `/api/health/live`, `/api/health/ready` probes.

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | Next.js 15 (App Router), React, TypeScript, Tailwind CSS, Lucide Icons, AudioWorklet API |
| **Backend** | Python 3.12, FastAPI, Native WebSockets, Pydantic v2, SQLAlchemy 2, Alembic |
| **Database & Cache** | PostgreSQL 16 + `pgvector` (SQLite dev fallback), Redis 7 + Celery |
| **AI & Voice** | Gemini (`gemini-2.5-flash`), OpenAI, Gnani Prisma v3.0 (ASR) & Timbre v3.0 (TTS), Deepgram, Sentence Transformers + `rank_bm25` |

---

## Repository Structure

```text
.
├── .env.example                    # Root environment template
├── docker-compose.yml              # Postgres+pgvector, Redis, Backend, Celery Worker, Frontend
├── README.md                       # Project overview & setup guide
├── docs/
│   ├── ARCHITECTURE.md             # System architecture, data flow & remaining limitations
│   ├── DEPLOYMENT.md               # Production Docker, TLS/WSS, backup & monitoring guide
│   ├── DATABASE_SCHEMA.md          # PostgreSQL + pgvector & audit schema reference
│   ├── API.md                      # REST, SSE & WebSocket API reference
│   ├── TEST_REPORT.md              # Verified end-to-end test & probe results
│   └── ROADMAP.md                  # Phased implementation roadmap
├── backend/
│   ├── alembic/versions/           # Database migrations (0001 through 0006)
│   ├── app/
│   │   ├── api/v1/                 # auth, conversations, knowledge, rag, qa, agents, voice, ops, ws
│   │   ├── core/                   # config, security, logging, rate_limit, metrics, middleware
│   │   ├── db/                     # SQLAlchemy base, session, Redis client, custom types
│   │   ├── models/                 # User, Team, Conversation, Message, KB, QA, AuditLog, SystemSetting
│   │   ├── services/               # copilot/, rag/, voice/, qa/, ops/
│   │   └── workers/                # Celery app & async QA evaluation tasks
│   ├── scripts/backup_db.py        # CLI atomic database backup helper
│   ├── tests/                      # Automated pytest suite across auth, RAG, copilot, QA, radar, voice
│   ├── Dockerfile
│   └── requirements.txt
└── frontend/
    ├── public/worklets/            # pcm-processor.js (16 kHz Int16 AudioWorklet)
    ├── src/
    │   ├── app/                    # /, /login, /register, /dashboard, /agent, /simulator, /conversations, /knowledge, /qa, /analytics, /team, /settings
    │   ├── components/             # Monochromatic UI primitives, layout shell, charts, VoiceControlsBar
    │   ├── contexts/               # AuthContext
    │   ├── hooks/                  # useAuth, useConversationSocket, useVoiceStream
    │   ├── lib/                    # Typed REST API client & config
    │   └── types/                  # Shared TypeScript interfaces
    └── Dockerfile
```

---

## Documentation

- [System Architecture & Remaining Limitations](docs/ARCHITECTURE.md)
- [Production Deployment Guide](docs/DEPLOYMENT.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [API Documentation](docs/API.md)
- [End-to-End Test Report](docs/TEST_REPORT.md)
- [Implementation Roadmap](docs/ROADMAP.md)

---

## Environment Configuration

Copy `.env.example` to `.env` in the repository root (the backend automatically loads both root `.env` and `backend/.env`):

```bash
cp .env.example .env
```

Key settings in `.env`:
- **LLM & Copilot**: `LLM_PROVIDER=auto`, `GEMINI_API_KEY=...`, `GEMINI_MODEL=gemini-2.5-flash`, `OPENAI_API_KEY=...`
- **Voice STT & TTS**: `STT_PROVIDER=auto`, `GNANI_API_KEY=...`, `GNANI_API_BASE=https://api.vachana.ai`, `GNANI_ASR_MODEL=prisma-v3.0`, `GNANI_ASR_LANGUAGE=hi-IN`, `GNANI_TTS_MODEL=timbre-v3.0`, `GNANI_TTS_VOICE=Shivani` (or `DEEPGRAM_API_KEY=...`)
- **Auto-Reply & Hybrid RAG**: `AUTO_REPLY_ENABLED=true`, `AUTO_REPLY_DELAY_SECONDS=10.0`, `HYBRID_RAG_PRELOADED_THRESHOLD=0.48`, `HYBRID_RAG_PARTIAL_THRESHOLD=0.24`
- **Database & Redis**: Defaults to local SQLite (`sqlite:///./pulsedesk.db`) and `redis://localhost:6379/0` in dev; set `DATABASE_URL=postgresql+psycopg2://...` for PostgreSQL + `pgvector`.

---

## Quick Start

### Option A: Local Development (SQLite Dev Mode)

**1. Start the Backend (FastAPI + Alembic)**
```bash
cd backend
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
- Swagger Docs: `http://127.0.0.1:8000/docs`
- Health Probes: `http://127.0.0.1:8000/api/health`, `/api/health/live`, `/api/health/ready`

**2. Start the Frontend (Next.js App Router)**
```bash
cd frontend
cp .env.example .env.local
npm install
npm run build
npm run start -- -H 127.0.0.1 -p 3000
```
*(Or run `npm run dev` during active UI development.)*
- Application URL: **http://127.0.0.1:3000**

**3. Register / Seed Data**
- Visit `http://127.0.0.1:3000/register` to create a `manager` or `agent` account, or sign in and click **Seed Development Dataset** on `/dashboard` to populate sample teams, agents, policies, conversations, and QA evaluations.

### Option B: Docker Compose (PostgreSQL + pgvector + Redis + Celery Worker + Production Next.js)

```bash
cp .env.example .env
# Set a strong SECRET_KEY (32+ chars) and optional API keys in .env
docker compose up --build -d
```

---

## Running Tests & Verification

### Backend Tests
```bash
cd backend
python -m pytest -v
```

### Frontend Typecheck & Production Build
```bash
cd frontend
npm run typecheck
npm run build
```

> **Windows Note:** If Windows Application Control blocks native `.node` SWC binaries (`@next/swc-win32-x64-msvc`), run Next.js build/start with the WebAssembly SWC fallback:
> ```powershell
> $env:NEXT_TEST_WASM_DIR="$PWD\node_modules\@next\swc-wasm-nodejs"
> npm run build
> ```
