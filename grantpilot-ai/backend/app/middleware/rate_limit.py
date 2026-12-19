"""Simple in-process rate limiter (per IP + path). Redis optional later."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

# path prefix -> (max_requests, window_seconds)
RULES: list[tuple[str, int, int]] = [
    ("/api/v1/auth/login", 20, 60),
    ("/api/v1/auth/register", 10, 60),
    ("/api/v1/billing/webhooks/", 120, 60),
    ("/api/v1/communications/", 30, 60),
    ("/api/v1/agents/", 60, 60),
    ("/api/v1/", 300, 60),
]


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, enabled: bool = True):
        super().__init__(app)
        self.enabled = enabled
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def _limit_for(self, path: str) -> tuple[int, int]:
        for prefix, max_req, window in RULES:
            if path.startswith(prefix):
                return max_req, window
        return 300, 60

    async def dispatch(self, request: Request, call_next):
        if not self.enabled or request.method == "OPTIONS":
            return await call_next(request)

        path = request.url.path
        client = request.client.host if request.client else "unknown"
        max_req, window = self._limit_for(path)
        key = f"{client}:{path if path.startswith('/api/v1/auth') else path.split('?')[0][:80]}"
        now = time.time()

        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= max_req:
                return JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Rate limit exceeded. Slow down and retry.",
                        "retry_after_seconds": window,
                    },
                    headers={"Retry-After": str(window)},
                )
            q.append(now)

        return await call_next(request)
