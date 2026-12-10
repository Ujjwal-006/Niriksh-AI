from collections import deque
import math
import re
import threading
from typing import Any

UUID_SEG_RE = re.compile(
    r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

_MAX_SAMPLES_PER_ROUTE = 300
_lock = threading.Lock()
_latencies: dict[str, deque[float]] = {}
_counts: dict[str, int] = {}
_errors: dict[str, int] = {}
_recent_errors: deque[dict[str, Any]] = deque(maxlen=50)
_total_requests = 0
_total_5xx = 0
_total_429 = 0


def _normalize_path(path: str) -> str:
    return UUID_SEG_RE.sub("/{id}", path)


def record_request(method: str, path: str, status_code: int, latency_ms: float) -> None:
    global _total_requests, _total_5xx, _total_429
    route_key = f"{method.upper()} {_normalize_path(path)}"
    with _lock:
        _total_requests += 1
        if status_code >= 500:
            _total_5xx += 1
        if status_code == 429:
            _total_429 += 1

        _counts[route_key] = _counts.get(route_key, 0) + 1
        if status_code >= 400:
            _errors[route_key] = _errors.get(route_key, 0) + 1

        buf = _latencies.get(route_key)
        if buf is None:
            buf = deque(maxlen=_MAX_SAMPLES_PER_ROUTE)
            _latencies[route_key] = buf
        buf.append(round(float(latency_ms), 2))


def record_exception(
    method: str, path: str, exc_type: str, detail: str, request_id: str
) -> None:
    with _lock:
        _recent_errors.appendleft(
            {
                "request_id": request_id,
                "method": method,
                "path": _normalize_path(path),
                "error_type": exc_type,
                "detail": detail[:240],
            }
        )


def snapshot() -> dict[str, Any]:
    with _lock:
        endpoints: list[dict[str, Any]] = []
        all_samples: list[float] = []
        for route, samples_dq in _latencies.items():
            samples = sorted(samples_dq)
            all_samples.extend(samples)
            n = len(samples)
            avg_ms = round(sum(samples) / n, 2) if n else 0.0
            p50_ms = round(samples[int(0.50 * (n - 1))], 2) if n else 0.0
            p95_idx = min(n - 1, max(0, math.ceil(0.95 * n) - 1)) if n else 0
            p95_ms = round(samples[p95_idx], 2) if n else 0.0
            endpoints.append(
                {
                    "route": route,
                    "requests": _counts.get(route, 0),
                    "errors": _errors.get(route, 0),
                    "avg_latency_ms": avg_ms,
                    "p50_latency_ms": p50_ms,
                    "p95_latency_ms": p95_ms,
                }
            )
        endpoints.sort(key=lambda x: x["requests"], reverse=True)
        all_sorted = sorted(all_samples)
        total_n = len(all_sorted)
        global_p95 = (
            round(all_sorted[min(total_n - 1, math.ceil(0.95 * total_n) - 1)], 2)
            if total_n
            else 0.0
        )
        global_avg = round(sum(all_sorted) / total_n, 2) if total_n else 0.0
        return {
            "total_requests": _total_requests,
            "total_5xx": _total_5xx,
            "total_429": _total_429,
            "global_avg_latency_ms": global_avg,
            "global_p95_latency_ms": global_p95,
            "endpoints": endpoints[:25],
            "recent_errors": list(_recent_errors)[:20],
        }
