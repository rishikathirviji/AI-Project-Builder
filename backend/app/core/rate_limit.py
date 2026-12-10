import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Depends, HTTPException, Request, status

from app.core.auth import AuthenticatedUser
from app.core.config import settings
from app.core.dependencies import get_current_user


class SlidingWindowRateLimiter:
    """Lightweight in-memory per-user rate limiter for expensive AI endpoints."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str) -> int | None:
        """Record a hit; return retry-after seconds if limit exceeded, else None."""
        if self.max_requests <= 0:
            return None
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - q[0])) + 1)
                return retry_after
            q.append(now)
        return None


_ai_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.ai_rate_limit_per_minute, window_seconds=60
)


def enforce_ai_rate_limit(
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> None:
    """Dependency that rate-limits AI generation and debugging scan calls per user."""
    client_host = request.client.host if request.client else "unknown"
    key = f"{current_user.id}:{client_host}"
    retry_after = _ai_rate_limiter.check(key)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded for AI requests. Please wait a moment and try again.",
            headers={"Retry-After": str(retry_after)},
        )
