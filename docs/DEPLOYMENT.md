# Production Deployment Guide — Niriksh AI

## 1. Prerequisites

- **Docker Engine** & **Docker Compose v2** (`docker compose`)
- TLS-terminating reverse proxy in front of frontend & backend (Nginx, Caddy, Traefik, or cloud ALB) supporting **HTTPS** and **WSS (WebSocket Secure)** upgrades (required by browser `AudioWorklet` + `getUserMedia` outside `localhost`).
- External provider API keys as needed (`DEEPGRAM_API_KEY`, `OPENAI_API_KEY` / `GEMINI_API_KEY` / `ANTHROPIC_API_KEY`).

---

## 2. Environment Configuration

Copy `.env.example` to `.env` in the repository root and configure required production values:

```bash
cp .env.example .env
```

### Mandatory Production Security Settings

| Variable | Recommended Production Value | Notes |
|---|---|---|
| `ENVIRONMENT` | `production` | Enables HSTS header & strict secret validation |
| `DEBUG` | `false` | Disables verbose stack traces in 500 JSON responses |
| `LOG_FORMAT` | `json` | Structured JSON logging with `request_id` & latency |
| `SECRET_KEY` | `<64+ char random hex>` | Backend refuses startup in `production` if default or `<32` chars |
| `ALLOW_ROLE_SELF_ASSIGN` | `false` | Restricts public registration to `agent` role only |
| `RATE_LIMIT_ENABLED` | `true` | Enforces Redis-backed per-IP fixed-window rate limits |
| `CORS_ORIGINS` | `https://app.yourdomain.com` | Exact allowed frontend origins |
| `DATABASE_URL` | `postgresql+psycopg2://copilot:<pw>@postgres:5432/pulsedesk_ai` | Uses PostgreSQL 16 + `pgvector` |
| `REDIS_URL` | `redis://redis:6379/0` | Powers Celery QA worker & distributed rate limits |
| `STT_PROVIDER` | `deepgram` (or `auto`) | Uses `DEEPGRAM_API_KEY` when set |
| `NEXT_PUBLIC_API_URL` | `https://api.yourdomain.com/api` | Used by frontend browser HTTP & WSS clients |

Generate a cryptographically random `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

---

## 3. Starting the Full Docker Compose Stack

The included `docker-compose.yml` provisions 5 services with dependency health checks:
1. `postgres` (`pgvector/pgvector:pg16`)
2. `redis` (`redis:7-alpine`)
3. `backend` (FastAPI + Uvicorn, runs `alembic upgrade head` on startup)
4. `worker` (Celery worker processing async QA evaluations)
5. `frontend` (Multi-stage production Next.js 15 build via `next start`)

```bash
docker compose up --build -d
```

Verify container health and migrations:

```bash
docker compose ps
curl -s http://localhost:8000/api/health/ready
```

---

## 4. Reverse Proxy (Nginx WebSocket & SSE Configuration)

Ensure your reverse proxy upgrades `/api/ws/` connections and disables buffering on `/api/rag/query/stream`:

```nginx
location /api/ws/ {
    proxy_pass http://127.0.0.1:8000;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_read_timeout 3600s;
}

location /api/rag/query/stream {
    proxy_pass http://127.0.0.1:8000;
    proxy_buffering off;
    proxy_cache off;
}
```

---

## 5. Database Backups & Restore

### Triggering On-Demand Backups

- **Manager/Admin UI**: Navigate to `/settings` -> **Database Backups & QA Job Queue** -> **Create Atomic Backup**.
- **API**: `POST /api/ops/backups` (requires `manager` or `admin` Bearer JWT; logged to `audit_logs`).
- **CLI inside backend container**:

```bash
docker compose exec backend python scripts/backup_db.py
```

Backups write a SHA-256 checksum manifest (`*.json`) alongside the snapshot in `BACKUP_DIR` (`/app/backups` in Docker volume `backup_data`).

### PostgreSQL Restore Procedure

```bash
docker compose exec -T postgres psql -U copilot -d pulsedesk_ai < ./backups/pulsedesk_postgres_<timestamp>.sql
```

---

## 6. Monitoring & Operations

- **Liveness Probe**: `GET /api/health/live`
- **Readiness & Provider Probe**: `GET /api/health/ready`
- **API Latency Percentiles & Error Rate**: `GET /api/ops/metrics` (also visible in `/settings`)
- **QA Background Worker Queue**: `GET /api/ops/jobs`
- **Security Audit Trail**: `GET /api/ops/audit-logs`
