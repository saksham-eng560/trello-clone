from fastapi import APIRouter, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from app import ordering
from app.access import own_board
from app.auth import CurrentUser
from app.db import SessionDep
from app.errors import not_found
from app.models import Board, BoardList
from app.schemas import BoardCreate, BoardDetail, BoardOut, BoardUpdate, IdPath

router = APIRouter(prefix="/boards", tags=["boards"])


@router.get("", response_model=list[BoardOut])
def list_boards(user: CurrentUser, session: SessionDep):
    """The current user's boards, oldest first."""
    return session.scalars(select(Board).where(Board.owner_id == user.id).order_by(Board.id)).all()


@router.post("", response_model=BoardOut, status_code=status.HTTP_201_CREATED)
def create_board(body: BoardCreate, user: CurrentUser, session: SessionDep):
    board = Board(name=body.name, owner_id=user.id)
    session.add(board)
    session.commit()
    return board


@router.get("/{board_id}", response_model=BoardDetail)
def get_board(board_id: IdPath, user: CurrentUser, session: SessionDep):
    """The whole board in one response: lists and their cards, both in position order."""
    board = session.scalar(
        select(Board)
        .where(Board.id == board_id, Board.owner_id == user.id)
        .options(selectinload(Board.lists).selectinload(BoardList.cards))
    )
    if board is None:
        raise not_found("Board", board_id)
    return board


@router.patch("/{board_id}", response_model=BoardOut)
def rename_board(board_id: IdPath, body: BoardUpdate, user: CurrentUser, session: SessionDep):
    board = own_board(session, user, board_id)
    board.name = body.name
    session.commit()
    return board


@router.delete("/{board_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_board(board_id: IdPath, user: CurrentUser, session: SessionDep):
    own_board(session, user, board_id)
    # Take the board, then its lists in id order (see app/ordering.py), before
    # ON DELETE CASCADE removes them. Left to itself the cascade would lock the lists
    # in storage order and could deadlock with a concurrent card move.
    if not ordering.lock_rows(session, Board, [board_id]):
        raise not_found("Board", board_id)
    ordering.lock_children(session, BoardList.board_id, board_id)
    session.execute(delete(Board).where(Board.id == board_id))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
