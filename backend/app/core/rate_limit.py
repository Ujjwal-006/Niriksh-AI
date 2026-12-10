from dataclasses import dataclass
import threading
import time

from app.db.redis_client import get_redis_client


@dataclass
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    reset_seconds: int
    backend: str


class RateLimiter:
    """Fixed-window rate limiter with Redis primary store and in-memory fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._memory_buckets: dict[str, list[float]] = {}
        self.last_backend: str = "memory"
        self._redis_backoff_until: float = 0.0

    def check(self, key: str, limit: int, window_seconds: int = 60) -> RateLimitResult:
        if limit <= 0:
            return RateLimitResult(True, limit, limit, window_seconds, "disabled")

        now = time.time()
        mono_now = time.monotonic()
        window_id = int(now // window_seconds)
        reset_seconds = max(1, int((window_id + 1) * window_seconds - now))

        client = get_redis_client() if mono_now >= self._redis_backoff_until else None
        if client is not None:
            redis_key = f"pd:rl:{key}:{window_id}"
            try:
                pipe = client.pipeline()
                pipe.incr(redis_key, 1)
                pipe.expire(redis_key, window_seconds + 2)
                count, _ = pipe.execute()
                count_int = int(count)
                self.last_backend = "redis"
                return RateLimitResult(
                    allowed=count_int <= limit,
                    limit=limit,
                    remaining=max(0, limit - count_int),
                    reset_seconds=reset_seconds,
                    backend="redis",
                )
            except Exception:
                # Circuit-breaker backoff for 30s so offline Redis never adds 1s latency per request
                self._redis_backoff_until = mono_now + 30.0

        with self._lock:
            self.last_backend = "memory"
            cutoff = now - window_seconds
            bucket = [ts for ts in self._memory_buckets.get(key, []) if ts > cutoff]
            if len(bucket) >= limit:
                self._memory_buckets[key] = bucket
                oldest = bucket[0] if bucket else now
                return RateLimitResult(
                    allowed=False,
                    limit=limit,
                    remaining=0,
                    reset_seconds=max(1, int(window_seconds - (now - oldest))),
                    backend="memory",
                )
            bucket.append(now)
            self._memory_buckets[key] = bucket
            return RateLimitResult(
                allowed=True,
                limit=limit,
                remaining=max(0, limit - len(bucket)),
                reset_seconds=reset_seconds,
                backend="memory",
            )

    def reset(self) -> None:
        with self._lock:
            self._memory_buckets.clear()


rate_limiter = RateLimiter()
