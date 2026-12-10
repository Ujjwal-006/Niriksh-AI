# Implementation Roadmap

## Phase 1: Foundation, Database Schema, Auth/RBAC & Connectivity (Current)
- Monorepo setup (`backend/`, `frontend/`, `docs/`, `docker-compose.yml`, `.env.example`, `README.md`)
- FastAPI core application, Pydantic configuration, structured logging
- SQLAlchemy ORM models for all 9 core tables + Alembic initial migration (`0001_initial_schema.py`)
- Honest `/api/v1/health` reporting PostgreSQL and Redis status
- JWT authentication + PBKDF2/bcrypt password hashing + RBAC (`agent`, `manager`, `admin`)
- Next.js App Router frontend with Tailwind CSS, reusable UI components, AuthContext, Login/Register pages, and role-protected dashboard shell
- Verification: pytest suite, TypeScript/Next.js build, live frontend-to-backend connectivity

## Phase 2: Knowledge Base Management & Hybrid RAG Retrieval Engine
- KB Document upload API (`.md`, `.txt`, `.pdf`) & CRUD
- Chunking pipeline + Sentence Transformers embedding adapter (with explicit deterministic fallback when offline)
- Hybrid retrieval combining `pgvector` cosine similarity, BM25 lexical scoring, Reciprocal Rank Fusion (RRF), and reranker interface
- Policy citation engine + Knowledge Base Manager UI

## Phase 3: Real-Time Conversations, Simulator & WebSocket Copilot
- Conversation & Message endpoints + native WebSockets (`/ws/conversations/{id}`)
- LLM Provider Adapter (OpenAI/Gemini/Anthropic + explicit development fallback)
- Turn-level Intent Classification, Sentiment Analysis, and Escalation Risk scoring
- Real-Time RAG Copilot suggestions with inline policy citations
- Dynamic Compliance Checklist live verification
- Agent 3-Column Live Workspace & Customer Conversation Simulator UI

## Phase 4: Background QA Worker, Compliance Rule Engine & Evaluation
- Redis-backed Celery/RQ worker for asynchronous post-conversation QA
- Compliance Rule Engine CRUD & weighted rubric evaluator
- Structured QA Evaluation pipeline triggered on conversation close
- QA Report viewer & manager review UI

## Phase 5: Manager QA Radar, Agent Analytics & Knowledge Gap Tracker
- Manager QA Radar Dashboard (KPI cards, risk alerts, violation trends, charts)
- Agent Performance Analytics (leaderboard, score breakdown, trendlines)
- Knowledge Gap Tracker (low-confidence query logging, clustering, draft KB creation)

## Phase 6: Voice Transcription Extension, System Settings & Hardening
- Voice/audio upload + Transcription Provider Adapter (Whisper + explicit dev fallback)
- System Settings & AI Provider Configuration UI (threshold tuning, rubric weights, provider health test)
- End-to-end integration test suite and final documentation polish
