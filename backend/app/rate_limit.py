"""In-memory sliding-window rate limiting middleware.

Kept in-process on purpose: the Render free tier has no Redis, and the
handoff forbids adding one in V1.0. Limits are per client IP and route
group; exceeding them returns 429.
"""
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import config


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def _group(self, path: str) -> tuple[str, int]:
        if path.startswith("/api/auth") or path.startswith("/oauth/token"):
            return ("auth", config.RATE_LIMIT_AUTH_PER_MIN)
        if path.startswith("/api/") or path.startswith("/oauth/"):
            return ("api", config.RATE_LIMIT_API_PER_MIN)
        return ("other", 300)

    async def dispatch(self, request: Request, call_next):
        group, limit = self._group(request.url.path)
        if group == "other":
            return await call_next(request)
        ip = request.client.host if request.client else "unknown"
        key = (ip, group)
        now = time.time()
        window = self._hits[key]
        while window and window[0] <= now - 60:
            window.popleft()
        if len(window) >= limit:
            return JSONResponse(
                {"detail": "rate limit exceeded, try again later"}, status_code=429
            )
        window.append(now)
        return await call_next(request)
