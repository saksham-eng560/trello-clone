"""Point the app at TEST_DATABASE_URL *before* it is imported.

The suite drops and recreates every table, so it only runs against a database
whose name contains "test", and never against the database DATABASE_URL names
(comparing hosts loosely: Neon's -pooler host and the direct host are one database).
"""

import os
from pathlib import Path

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
def _empty_tables(engine):
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL lock_timeout = '5s'"))  # fail fast, never hang
        conn.execute(text("TRUNCATE boards, lists, cards RESTART IDENTITY CASCADE"))
