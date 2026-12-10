# Niriksh AI — Customer Support Copilot & Automated QA Radar

A production-oriented AI-powered customer support intelligence platform featuring a minimalist monochromatic design system, FastAPI + SQLAlchemy + Alembic backend, Next.js 15 App Router frontend, WebSocket AudioWorklet streaming voice support, Hybrid RAG (Vector + BM25 + Reranking), and Automated Post-Conversation QA Radar.

> **Current Status:** **Phases 1–6 Complete** — UI Foundation & RBAC, Hybrid RAG Knowledge Base, Real-Time Agent Copilot & Simulator, Automated Post-Conversation QA Engine, Manager QA Radar & Analytics, and Voice Extension & Production Hardening.

---

## Documentation

- [System Architecture & Remaining Limitations](docs/ARCHITECTURE.md)
- [Production Deployment Guide](docs/DEPLOYMENT.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [API Documentation](docs/API.md)
- [End-to-End Test Report](docs/TEST_REPORT.md)
- [Implementation Roadmap](docs/ROADMAP.md)

---

## Quick Start (Local Development)

### 1. Backend (FastAPI + SQLAlchemy + Alembic)
```bash
cd backend
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
- Swagger Docs: `http://127.0.0.1:8000/docs`
- Health Probes: `http://127.0.0.1:8000/api/health`, `/api/health/live`, `/api/health/ready`

### 2. Frontend (Next.js App Router + Tailwind CSS + AudioWorklet)
```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```
- Application URL: `http://localhost:3000`

### 3. Docker Compose (PostgreSQL + pgvector + Redis + Celery Worker + Production Next.js)
```bash
cp .env.example .env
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

> **Windows Note:** If Windows Application Control blocks native `.node` SWC binaries (`@next/swc-win32-x64-msvc`), run with the WebAssembly SWC fallback:
> ```powershell
> $env:NEXT_TEST_WASM_DIR="$PWD\node_modules\@next\swc-wasm-nodejs"
> npm run build
> ```
