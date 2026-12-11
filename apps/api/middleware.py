import time
from collections import defaultdict, deque
from threading import Lock

import redis
from fastapi import Request
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Histogram
from starlette.middleware.base import BaseHTTPMiddleware

from packages.domain.config import get_settings

REQUEST_COUNT = Counter(
    "stocky_http_requests_total",
    "Total HTTP requests",
    ["method", "path_prefix", "status_code"],
)
REQUEST_LATENCY = Histogram(
    "stocky_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path_prefix"],
)


class ObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - start
        parts = [p for p in request.url.path.split("/") if p]
        prefix = "/" + "/".join(parts[:3]) if parts else "/"
        REQUEST_COUNT.labels(request.method, prefix, str(response.status_code)).inc()
        REQUEST_LATENCY.labels(request.method, prefix).observe(elapsed)
        response.headers["X-Process-Time-Ms"] = f"{elapsed * 1000:.2f}"
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Distributed Redis fixed-window rate limiter with circuit-breaker fallback to in-memory sliding window."""

    def __init__(
        self,
        app,
        max_requests: int = 300,
        window_seconds: int = 60,
        redis_client: redis.Redis | None = None,
        enable_redis: bool | None = None,
    ):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()
        self._redis_retry_after = 0.0
        settings = get_settings()
        use_redis = enable_redis if enable_redis is not None else (settings.app_env != "test")
        if redis_client is not None:
            self._redis = redis_client
        elif use_redis and settings.redis_url:
            self._redis = redis.Redis.from_url(
                settings.redis_url,
                socket_connect_timeout=0.3,
                socket_timeout=0.3,
                decode_responses=True,
            )
        else:
            self._redis = None

    def _check_redis(self, client_ip: str) -> tuple[bool, int, int] | None:
        if self._redis is None or time.monotonic() < self._redis_retry_after:
            return None
        try:
            now_wall = int(time.time())
            bucket = now_wall // self.window_seconds
            key = f"stocky:rl:{client_ip}:{bucket}"
            pipe = self._redis.pipeline()
            pipe.incr(key)
            pipe.expire(key, self.window_seconds + 2)
            count, _ = pipe.execute()
            count_int = int(count)
            remaining = max(0, self.max_requests - count_int)
            reset_after = max(1, self.window_seconds - (now_wall % self.window_seconds))
            return count_int <= self.max_requests, remaining, reset_after
        except Exception:
            self._redis_retry_after = time.monotonic() + 30.0
            return None

    def _check_memory(self, client_ip: str) -> tuple[bool, int, int]:
        now = time.monotonic()
        with self._lock:
            q = self._hits[client_ip]
            cutoff = now - self.window_seconds
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                return False, 0, self.window_seconds
            q.append(now)
            remaining = max(0, self.max_requests - len(q))
            return True, remaining, self.window_seconds

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/v1/health") or path == "/metrics":
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        res = self._check_redis(client_ip)
        backend = "redis"
        if res is None:
            res = self._check_memory(client_ip)
            backend = "memory"

        allowed, remaining, reset_after = res
        if not allowed:
            return JSONResponse(
                status_code=429,
                headers={
                    "X-RateLimit-Limit": str(self.max_requests),
                    "X-RateLimit-Remaining": "0",
                    "Retry-After": str(reset_after),
                    "X-RateLimit-Backend": backend,
                },
                content={"detail": "Rate limit exceeded. Please try again shortly."},
            )
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self.max_requests)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Backend"] = backend
        return response
