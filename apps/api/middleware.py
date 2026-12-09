import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Histogram
from starlette.middleware.base import BaseHTTPMiddleware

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
    """Lightweight sliding-window rate limiter per client IP (disabled for health/metrics)."""

    def __init__(self, app, max_requests: int = 300, window_seconds: int = 60):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/v1/health") or path == "/metrics":
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        with self._lock:
            q = self._hits[client_ip]
            cutoff = now - self.window_seconds
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please try again shortly."},
                )
            q.append(now)
        return await call_next(request)
