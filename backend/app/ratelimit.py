"""Per-client request limits (slowapi, in memory: right for one uvicorn worker).

Used on login and signup now, and for the AI endpoints on Day 3.
"""

from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded


def client_ip(request: Request) -> str:
    """Render's proxy appends the address it saw to X-Forwarded-For, so the LAST entry
    is the real client; earlier entries can be typed in by anyone. Best effort:
    re-check what Render sends after the first deploy."""
    # A client may send several X-Forwarded-For lines; read them all, not just the first.
    forwarded = ", ".join(request.headers.getlist("x-forwarded-for"))
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


limiter = Limiter(key_func=client_ip)


def too_many_requests(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return JSONResponse(
        {"detail": "Too many attempts. Wait a minute and try again."},
        status_code=429,
        headers={"Retry-After": "60"},
    )
