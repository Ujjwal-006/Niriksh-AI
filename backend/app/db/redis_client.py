import logging

from app.core.config import get_settings

logger = logging.getLogger(__name__)

try:
    import redis
except ImportError:  # pragma: no cover
    redis = None  # type: ignore[assignment]


def get_redis_client() -> "redis.Redis | None":
    """Return a configured Redis client or None if redis package is unavailable."""
    if redis is None:
        return None
    settings = get_settings()
    return redis.Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=1.0,
        socket_timeout=1.0,
    )


def check_redis_health() -> dict:
    """Ping Redis honestly without masking connection errors."""
    client = get_redis_client()
    if client is None:
        return {
            "connected": False,
            "detail": "redis Python package is not installed",
        }
    try:
        client.ping()
        return {
            "connected": True,
            "detail": "ok",
        }
    except Exception as exc:  # noqa: BLE001
        logger.debug("Redis health check failed: %s", exc)
        return {
            "connected": False,
            "detail": str(exc),
        }
