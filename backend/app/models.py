"""Tables: boards -> lists -> cards.

``position`` orders siblings (lists within a board, cards within a list) and is
always dense: 0..n-1. See app/ordering.py. The (parent, position) uniqueness is
DEFERRABLE so a transaction may shift neighbours through a temporary duplicate;
Postgres checks it at COMMIT.
"""

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

NAME_MAX = 200
TITLE_MAX = 500


class Board(Base):
    __tablename__ = "boards"

    id: Mapped[int] = mapped_column(primary_key=True)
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
