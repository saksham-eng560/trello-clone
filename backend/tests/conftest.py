"""Point the app at TEST_DATABASE_URL *before* it is imported.

The suite drops and recreates every table, so it only runs against a database
whose name contains "test", and never against the database DATABASE_URL names
(comparing hosts loosely: Neon's -pooler host and the direct host are one database).

Every test starts with empty tables and ``client`` logged in as a fresh user.
"""

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[2]
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class _Env(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    database_url: str | None = None
    test_database_url: str | None = None


def _which_database(url: str) -> tuple:
    u = make_url(url)
    host = u.host or "localhost"
    host = "localhost" if host in LOCAL_HOSTS else host.replace("-pooler.", ".")
    return (host, u.port or 5432, u.database)


def _use_test_database() -> None:
    env = _Env()
    if not env.test_database_url:
        pytest.exit("TEST_DATABASE_URL is not set (see .env.example).", returncode=2)
    if "test" not in (make_url(env.test_database_url).database or ""):
        pytest.exit(
            "Refusing to run: the TEST_DATABASE_URL database name must contain 'test' "
            "(e.g. trello_test), because the tests wipe it.",
            returncode=2,
        )
    if env.database_url and _which_database(env.database_url) == _which_database(
        env.test_database_url
    ):
        pytest.exit(
            "Refusing to run: TEST_DATABASE_URL is the same database as DATABASE_URL, "
            "and the tests wipe it.",
            returncode=2,
        )
    os.environ["DATABASE_URL"] = env.test_database_url


_use_test_database()


def log_in(client, email):
    """Create a user and a session directly (skipping password hashing, which is slow
    on purpose) and give ``client`` the session cookie. Returns the user's id."""
    from app import auth
    from app.db import SessionLocal
    from app.models import User

    with SessionLocal() as session:
        user = User(email=email, password_hash="not-a-real-hash")
        session.add(user)
        session.flush()
        token = auth.start_session(session, user)
        session.commit()
        user_id = user.id
    client.cookies.clear()
    client.cookies.set(auth.COOKIE_NAME, token)
    return user_id


@pytest.fixture(scope="session")
def client():
    from app.db import Base, engine
    from app.main import app

    Base.metadata.drop_all(engine)  # always test against the current models
    with TestClient(app) as test_client:  # runs the lifespan, which creates the tables
        yield test_client


@pytest.fixture(scope="session")
def engine(client):
    from app.db import engine

    return engine


@pytest.fixture(autouse=True)
def _fresh_state(engine, client):
    from app.ratelimit import limiter

    with engine.begin() as conn:
        conn.execute(text("SET LOCAL lock_timeout = '5s'"))  # fail fast, never hang
        conn.execute(
            text("TRUNCATE users, sessions, boards, lists, cards RESTART IDENTITY CASCADE")
        )
    limiter.reset()
    log_in(client, "owner@example.com")


@pytest.fixture(autouse=True)
def limiter_clock(monkeypatch):
    """Rate-limit windows are 60 s of wall-clock time. Against a remote database
    (Neon from far away) eleven logins can take longer than that, so the window
    reset mid-test and the 11th login was not limited. Freeze the limiter's clock:
    the tests count requests, not seconds. Returns a function that moves it on."""
    import limits.storage.memory as memory

    now = [memory.time.time()]
    monkeypatch.setattr(memory, "time", SimpleNamespace(time=lambda: now[0]))

    def advance(seconds):
        now[0] += seconds

    return advance


@pytest.fixture
def new_client(client):
    """Factory for extra clients (closed after the test). They skip the lifespan:
    the session-scoped ``client`` already created the tables."""
    from app.main import app

    made = []

    def make(asgi_app=None, **kwargs):
        made.append(TestClient(asgi_app or app, **kwargs))
        return made[-1]

    yield make
    for extra in made:
        extra.close()


@pytest.fixture
def other_client(new_client):
    """A second, separately logged-in user."""
    other = new_client()
    log_in(other, "intruder@example.com")
    return other


@pytest.fixture
def anon_client(new_client):
    """No session cookie at all."""
    return new_client()
