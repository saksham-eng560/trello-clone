"""Tables: users -> boards -> lists -> cards, plus sessions (one per logged-in browser).

``position`` orders siblings (lists within a board, cards within a list) and is
always dense: 0..n-1. See app/ordering.py. The (parent, position) uniqueness is
DEFERRABLE so a transaction may shift neighbours through a temporary duplicate;
Postgres checks it at COMMIT.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Double, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

EMAIL_MAX = 254
NAME_MAX = 200
TITLE_MAX = 500


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(EMAIL_MAX), unique=True)  # stored lower-case
    password_hash: Mapped[str] = mapped_column(String(255))  # Argon2id, see app/auth.py


class UserSession(Base):
    """A logged-in browser. Only the SHA-256 of the cookie's token is stored, so a
    copy of this table cannot be used to log in."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RateLimit(Base):
    """One client's current window for one limit (see app/ratelimit.py). In the database,
    not in memory, because every serverless instance must see the same count."""

    __tablename__ = "rate_limits"

    bucket: Mapped[str] = mapped_column(String(100), primary_key=True)  # "login:203.0.113.7"
    started: Mapped[float] = mapped_column(Double, index=True)  # Unix time of the first hit
    hits: Mapped[int]


class Board(Base):
    __tablename__ = "boards"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(NAME_MAX))

    lists: Mapped[list["BoardList"]] = relationship(
        order_by="BoardList.position", cascade="all, delete-orphan", passive_deletes=True
    )


class BoardList(Base):
    __tablename__ = "lists"
    __table_args__ = (
        UniqueConstraint("board_id", "position", deferrable=True, initially="DEFERRED"),
        CheckConstraint("position >= 0", name="lists_position_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    board_id: Mapped[int] = mapped_column(ForeignKey("boards.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(NAME_MAX))
    position: Mapped[int]

    cards: Mapped[list["Card"]] = relationship(
        order_by="Card.position", cascade="all, delete-orphan", passive_deletes=True
    )


class Card(Base):
    __tablename__ = "cards"
    __table_args__ = (
        UniqueConstraint("list_id", "position", deferrable=True, initially="DEFERRED"),
        CheckConstraint("position >= 0", name="cards_position_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(TITLE_MAX))
    position: Mapped[int]
