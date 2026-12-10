from pathlib import Path
import time

from fastapi import APIRouter

from app.core.config import get_settings
from app.core import metrics
from app.core.rate_limit import rate_limiter
from app.db.redis_client import check_redis_health
from app.db.session import check_database_health
from app.schemas.health import DatabaseHealth, HealthResponse, RedisHealth

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Return honest service, database, and Redis connectivity status."""
    settings = get_settings()
    db_status = check_database_health()
    redis_status = check_redis_health()

    overall_status = (
        "ok" if (db_status["connected"] and redis_status["connected"]) else "degraded"
    )

    return HealthResponse(
        status=overall_status,
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        database=DatabaseHealth(**db_status),
        redis=RedisHealth(**redis_status),
    )


@router.get("/health/live")
def liveness_probe() -> dict:
    """Fast process liveness probe for container orchestrators."""
    settings = get_settings()
    return {
        "status": "alive",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


@router.get("/health/ready")
def readiness_probe() -> dict:
    """Comprehensive readiness & dependency check (DB, Redis, backup dir, providers)."""
    settings = get_settings()
    start = time.perf_counter()
    db_status = check_database_health()
    redis_status = check_redis_health()
    backup_writable = False
    try:
        backup_path = Path(settings.BACKUP_DIR)
        backup_path.mkdir(parents=True, exist_ok=True)
        backup_writable = backup_path.is_dir()
    except Exception:
        backup_writable = False

    ready = bool(db_status["connected"])
    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
    return {
        "status": "ready" if (ready and redis_status["connected"]) else ("degraded" if ready else "unhealthy"),
        "ready": ready,
        "probe_latency_ms": elapsed_ms,
        "database": db_status,
        "redis": redis_status,
        "backup_storage_ready": backup_writable,
        "rate_limiter_backend": rate_limiter.last_backend,
        "providers": {
            "stt_mode": settings.STT_PROVIDER,
            "deepgram_configured": bool(settings.DEEPGRAM_API_KEY.strip()),
            "llm_mode": settings.LLM_PROVIDER,
            "openai_configured": bool(settings.OPENAI_API_KEY.strip()),
            "gemini_configured": bool(settings.GEMINI_API_KEY.strip()),
            "embedding_mode": settings.EMBEDDING_PROVIDER,
        },
        "metrics_summary": {
            "total_requests": metrics.snapshot()["total_requests"],
            "global_p95_latency_ms": metrics.snapshot()["global_p95_latency_ms"],
        },
    }
