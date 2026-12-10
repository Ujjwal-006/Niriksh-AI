import logging
import time
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings
from app.core.logging import request_id_ctx
from app.core import metrics
from app.core.rate_limit import rate_limiter

logger = logging.getLogger(__name__)


class HardeningObservabilityMiddleware(BaseHTTPMiddleware):
    """Attach correlation IDs, security headers, rate limits, and API latency metrics."""

    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())[:12]
        token_ctx = request_id_ctx.set(req_id)
        start = time.perf_counter()

        path = request.url.path
        client_ip = request.client.host if request.client else "unknown"

        try:
            # Apply rate limiting on API endpoints (skip health probes & CORS preflight)
            if (
                settings.RATE_LIMIT_ENABLED
                and request.method != "OPTIONS"
                and path.startswith(settings.API_PREFIX)
                and not path.startswith(f"{settings.API_PREFIX}/health")
            ):
                is_auth_route = path in (
                    f"{settings.API_PREFIX}/auth/login",
                    f"{settings.API_PREFIX}/auth/register",
                )
                limit = (
                    settings.RATE_LIMIT_AUTH_RPM
                    if is_auth_route
                    else settings.RATE_LIMIT_RPM
                )
                bucket_key = f"{'auth' if is_auth_route else 'api'}:{client_ip}"
                rl = rate_limiter.check(bucket_key, limit=limit, window_seconds=60)
                if not rl.allowed:
                    elapsed_ms = (time.perf_counter() - start) * 1000.0
                    metrics.record_request(request.method, path, 429, elapsed_ms)
                    logger.warning(
                        "Rate limit exceeded ip=%s path=%s limit=%s",
                        client_ip,
                        path,
                        rl.limit,
                    )
                    return JSONResponse(
                        status_code=429,
                        content={
                            "detail": "Rate limit exceeded. Please retry after cooldown.",
                            "request_id": req_id,
                            "retry_after_seconds": rl.reset_seconds,
                        },
                        headers={
                            "Retry-After": str(rl.reset_seconds),
                            "X-RateLimit-Limit": str(rl.limit),
                            "X-RateLimit-Remaining": "0",
                            "X-Request-ID": req_id,
                        },
                    )

            response = await call_next(request)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            metrics.record_request(
                request.method, path, response.status_code, elapsed_ms
            )

            response.headers["X-Request-ID"] = req_id
            response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.2f}"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            response.headers["Permissions-Policy"] = "camera=(), geolocation=()"
            if settings.ENVIRONMENT.lower() == "production":
                response.headers["Strict-Transport-Security"] = (
                    "max-age=31536000; includeSubDomains"
                )

            logger.info(
                "HTTP %s %s -> %s (%.2fms)",
                request.method,
                path,
                response.status_code,
                elapsed_ms,
                extra={
                    "method": request.method,
                    "path": path,
                    "status_code": response.status_code,
                    "latency_ms": round(elapsed_ms, 2),
                    "client_ip": client_ip,
                },
            )
            return response

        except Exception as exc:  # noqa: BLE001
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            metrics.record_request(request.method, path, 500, elapsed_ms)
            metrics.record_exception(
                request.method,
                path,
                type(exc).__name__,
                str(exc),
                req_id,
            )
            logger.exception("Unhandled error during %s %s", request.method, path)
            return JSONResponse(
                status_code=500,
                content={
                    "detail": (
                        str(exc)
                        if settings.DEBUG
                        else "Internal server error"
                    ),
                    "request_id": req_id,
                    "error_type": type(exc).__name__,
                },
                headers={
                    "X-Request-ID": req_id,
                    "X-Process-Time-Ms": f"{elapsed_ms:.2f}",
                },
            )
        finally:
            request_id_ctx.reset(token_ctx)
