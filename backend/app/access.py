"""Ownership checks. A board belongs to one user; its lists and cards belong to the
board's owner. Another user's data gets the same 404 as data that doesn't exist,
so nobody can guess which ids are in use."""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Board, BoardList, Card, User


def not_found(kind: str, obj_id: int) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{kind} {obj_id} not found")


def conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def own_board(session: Session, user: User, board_id: int) -> Board:
    board = session.scalar(select(Board).where(Board.id == board_id, Board.owner_id == user.id))
    if board is None:
        raise not_found("Board", board_id)
    return board


def own_list(session: Session, user: User, list_id: int) -> BoardList:
    lst = session.scalar(
        select(BoardList)
        .join(Board, Board.id == BoardList.board_id)
        .where(BoardList.id == list_id, Board.owner_id == user.id)
    )
    if lst is None:
        raise not_found("List", list_id)
    return lst


def own_card(session: Session, user: User, card_id: int) -> Card:
    card = session.scalar(
        select(Card)
        .join(BoardList, BoardList.id == Card.list_id)
        .join(Board, Board.id == BoardList.board_id)
        .where(Card.id == card_id, Board.owner_id == user.id)
    )
    if card is None:
        raise not_found("Card", card_id)
    return card
