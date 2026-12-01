"""Settings from environment variables (and the repo's .env file locally)."""

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


def normalize_db_url(url: str) -> str:
    """Tell SQLAlchemy to use psycopg 3 for postgres:// URLs."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    database_url: str  # required
    llm_api_key: str | None = None  # Groq key; without it the AI summary is off
    llm_model: str = "openai/gpt-oss-20b"

    @field_validator("database_url")
    @classmethod
    def _use_psycopg3(cls, url: str) -> str:
        return normalize_db_url(url)


settings = Settings()
