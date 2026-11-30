from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

engine = create_engine(
    settings.database_url,
    # Neon suspends idle compute and drops connections; test each pooled
    # connection before use instead of failing the first request after a pause.
    pool_pre_ping=True,
    pool_recycle=300,
    pool_size=5,
    max_overflow=5,
    connect_args={
        "connect_timeout": 10,
        # Neon's pooled URL is PgBouncer in transaction mode, where consecutive
        # transactions can land on different server connections. Never auto-prepare
        # statements, so a "prepared statement does not exist" error cannot happen.
        "prepare_threshold": None,
    },
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_session() -> Iterator[Session]:
    """One session per request. Write endpoints commit explicitly; anything
    left uncommitted (e.g. after an error) is rolled back when the session closes."""
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
