"""Per-client attempt limits, counted in Postgres.

On Vercel the app runs as several short-lived instances. A counter kept in memory would
be per instance: a client would get the limit once per instance, and every deploy would
reset it. So each (limit, client) pair has one row in the shared database holding its
current window. Used on login and signup now, and for the AI endpoints on Day 3.
"""

import math
import time

from fastapi import HTTPException, Request, status
from sqlalchemy import text

from app.db import engine


def client_ip(request: Request) -> str:
    """Vercel replaces X-Forwarded-For with the client's address (it does not pass on
    what the client sent), so its last entry is the client. Behind proxies that append
    instead, earlier entries can be typed in by anyone, so never trust the first."""
    # A client may send several X-Forwarded-For lines; read them all, not just the first.
    forwarded = ", ".join(request.headers.getlist("x-forwarded-for"))
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def _now() -> float:
    """Unix time; tests replace it to move the window on without waiting."""
    return time.time()


# Start a window at the client's first attempt, or count one more attempt in it. A
# window older than :window starts over. One statement, so concurrent requests (on any
# instance) are counted exactly, and it works through PgBouncer in transaction mode.
_HIT = text(
    """
    INSERT INTO rate_limits AS r (bucket, started, hits) VALUES (:bucket, :now, 1)
    ON CONFLICT (bucket) DO UPDATE SET
        started = CASE WHEN r.started <= :now - :window THEN :now ELSE r.started END,
        hits = CASE WHEN r.started <= :now - :window THEN 1 ELSE r.hits + 1 END
    RETURNING started, hits
    """
)

# Remove up to 100 windows that ended over an hour ago. SKIP LOCKED: never wait for a
# row another request is using, so two clean-ups cannot deadlock each other.
_TIDY = text(
    """
    DELETE FROM rate_limits WHERE bucket IN (
        SELECT bucket FROM rate_limits WHERE started < :cutoff
        LIMIT 100 FOR UPDATE SKIP LOCKED
    )
    """
)


def limit(name: str, attempts: int, window: int = 60):
    """A route dependency: allow ``attempts`` requests per client per ``window`` seconds,
    the window starting at the client's first request. Over the limit: 429."""

    def check(request: Request) -> None:
        now = _now()
        bucket = f"{name}:{client_ip(request)}"[:100]
        # Its own transaction, committed before the route runs: a failed login must
        # still count, even though the route's own work is rolled back.
        with engine.begin() as conn:
            started, hits = conn.execute(
                _HIT, {"bucket": bucket, "now": now, "window": window}
            ).one()
            conn.execute(_TIDY, {"cutoff": now - 3600})
        if hits > attempts:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Too many attempts. Wait a minute and try again.",
                headers={"Retry-After": str(max(1, math.ceil(started + window - now)))},
            )

    return check
