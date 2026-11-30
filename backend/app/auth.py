"""Passwords and login sessions.

Passwords: Argon2id with OWASP's minimum profile (19 MiB, 2 passes, 1 lane). At
most two hashes run at once, so a burst of logins cannot exhaust the free
instance's 512 MB of memory; a request that cannot get a slot within a few
seconds gets a 503 instead of tying up a worker thread that board requests need.

Sessions: a random token travels in an HttpOnly, SameSite=Strict cookie (Secure
over HTTPS). JavaScript cannot read it, and other sites cannot make the browser
send it. The database keeps only the token's SHA-256, and logout deletes the
row, so a token stops working the moment the user logs out.
"""

import hashlib
import secrets
import threading
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.models import User, UserSession

COOKIE_NAME = "session"
SESSION_LIFETIME = timedelta(days=30)

_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)
_hashing_slots = threading.BoundedSemaphore(2)
HASH_WAIT_SECONDS = 5.0


@contextmanager
def _hashing_slot():
    if not _hashing_slots.acquire(timeout=HASH_WAIT_SECONDS):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Too many sign-ins at once. Try again shortly."
        )
    try:
        yield
    finally:
        _hashing_slots.release()


def hash_password(password: str) -> str:
    with _hashing_slot():
        return _hasher.hash(password)


def _password_matches(password_hash: str, password: str) -> bool:
    with _hashing_slot():
        try:
            return _hasher.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False


# Verified against when the email is unknown, so "no such user" takes as long as
# "wrong password" and response times do not reveal which emails have accounts.
_DUMMY_HASH = _hasher.hash("timing-equaliser")


def authenticate(session: Session, email: str, password: str) -> User | None:
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        _password_matches(_DUMMY_HASH, password)
        return None
    return user if _password_matches(user.password_hash, password) else None


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(session: Session, user: User) -> str:
    """Store a new session for ``user`` and return its token, which only the cookie keeps."""
    session.execute(delete(UserSession).where(UserSession.expires_at <= func.now()))  # tidy up
    token = secrets.token_urlsafe(32)
    session.add(
        UserSession(
            token_hash=_digest(token),
            user_id=user.id,
            expires_at=datetime.now(UTC) + SESSION_LIFETIME,
        )
    )
    return token


def end_session(session: Session, token: str) -> None:
    session.execute(delete(UserSession).where(UserSession.token_hash == _digest(token)))


def _cookie_options(request: Request) -> dict:
    # Behind Render's proxy the scheme is https (uvicorn --forwarded-allow-ips);
    # plain-http local development must not set Secure or browsers drop the cookie.
    return {"httponly": True, "samesite": "strict", "secure": request.url.scheme == "https"}


def set_session_cookie(response: Response, request: Request, token: str) -> None:
    max_age = int(SESSION_LIFETIME.total_seconds())
    response.set_cookie(COOKIE_NAME, token, max_age=max_age, **_cookie_options(request))


def clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(COOKIE_NAME, **_cookie_options(request))


def current_user(request: Request, session: SessionDep) -> User:
    """Dependency for every protected route: the user behind the session cookie, or 401."""
    token = request.cookies.get(COOKIE_NAME)
    user = None
    if token:
        user = session.scalar(
            select(User)
            .join(UserSession, UserSession.user_id == User.id)
            .where(UserSession.token_hash == _digest(token), UserSession.expires_at > func.now())
        )
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not logged in")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
