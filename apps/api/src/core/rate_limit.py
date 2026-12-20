"""
Lightweight in-memory per-IP sliding-window rate limiter.

Provides a coarse defense against credential stuffing and endpoint flooding on
public /auth/* routes alongside the per-email progressive delay stored in
Postgres (login_throttle, ADR 0012). In multi-instance deployments, replace or
supplement this with a shared store (e.g., Redis) or edge rate limiting.
"""

import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, Request, status

_lock = threading.Lock()
_buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def rate_limit(max_requests: int, window_seconds: int) -> Callable[[Request], None]:
    def dependency(request: Request) -> None:
        key = (f"{request.method}:{request.url.path}", _client_ip(request))
        now = time.monotonic()
        cutoff = now - window_seconds

        with _lock:
            hits = _buckets[key]
            while hits and hits[0] <= cutoff:
                hits.popleft()

            if len(hits) >= max_requests:
                retry_after = max(1, math.ceil(window_seconds - (now - hits[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many requests, try again in {retry_after} seconds.",
                    headers={"Retry-After": str(retry_after)},
                )

            hits.append(now)

    return dependency


def reset_rate_limits() -> None:
    """Clears all recorded rate-limit buckets (intended for tests)."""
    with _lock:
        _buckets.clear()
