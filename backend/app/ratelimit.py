"""Rate limits for login and signup, counted in Postgres.

Vercel can run several copies of the app at once, so a counter in memory would give
each copy its own limit. One database row per (limit, client) is shared by all."""

import math
import time

from fastapi import HTTPException, Request, status
from sqlalchemy import text

from app.db import engine


def client_ip(request: Request) -> str:
    """The last X-Forwarded-For entry is the real client (Vercel sets it); earlier
    entries can be faked by the client."""
    forwarded = ", ".join(request.headers.getlist("x-forwarded-for"))
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def _now() -> float:
    """Current time. Tests replace this to fast-forward the clock."""
    return time.time()


# Count one attempt, starting a new window if the old one has expired. A single
# statement, so simultaneous requests are counted exactly.
_HIT = text(
    """
    INSERT INTO rate_limits AS r (bucket, started, hits) VALUES (:bucket, :now, 1)
    ON CONFLICT (bucket) DO UPDATE SET
        started = CASE WHEN r.started <= :now - :window THEN :now ELSE r.started END,
        hits = CASE WHEN r.started <= :now - :window THEN 1 ELSE r.hits + 1 END
    RETURNING started, hits
    """
)

# Delete old rows (over an hour). SKIP LOCKED so two clean-ups never block each other.
_TIDY = text(
    """
    DELETE FROM rate_limits WHERE bucket IN (
        SELECT bucket FROM rate_limits WHERE started < :cutoff
        LIMIT 100 FOR UPDATE SKIP LOCKED
    )
    """
)


def limit(name: str, attempts: int, window: int = 60, per_client: bool = True):
    """Route dependency: allow `attempts` requests per `window` seconds, per client
    (or for everyone together when per_client is False)."""

    def check(request: Request) -> None:
        now = _now()
        bucket = f"{name}:{client_ip(request)}"[:100] if per_client else name
        # Own transaction, so a failed login still counts.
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
