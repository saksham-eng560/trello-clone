"""Settings come from environment variables; in local development also from <repo>/.env."""

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


def normalize_db_url(url: str) -> str:
    """Neon and Render hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the
    driver named explicitly to use psycopg 3 instead of looking for psycopg2."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    database_url: str  # required: the app refuses to start without it

    @field_validator("database_url")
    @classmethod
    def _use_psycopg3(cls, url: str) -> str:
        return normalize_db_url(url)


settings = Settings()
