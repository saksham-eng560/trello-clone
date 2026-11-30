from fastapi import APIRouter, Response, status

from app import ordering
from app.access import own_board, own_list
from app.auth import CurrentUser
from app.db import SessionDep
from app.errors import not_found
from app.models import Board, BoardList
from app.schemas import IdPath, ListCreate, ListOut, ListUpdate

router = APIRouter(prefix="/lists", tags=["lists"])


def _lock_board_and_reload(session, list_id: int, board_id: int) -> BoardList:
    """Lock the board and all its lists (see app/ordering.py), then re-read the list:
    it may have changed or been deleted before we got the locks. Lists never change board."""
    ordering.lock_rows(session, Board, [board_id])
    ordering.lock_children(session, BoardList.board_id, board_id)
    lst = session.get(BoardList, list_id, populate_existing=True)
    if lst is None:
        raise not_found("List", list_id)
    return lst


@router.post("", response_model=ListOut, status_code=status.HTTP_201_CREATED)
def create_list(body: ListCreate, user: CurrentUser, session: SessionDep):
    own_board(session, user, body.board_id)
    if not ordering.lock_rows(session, Board, [body.board_id]):
        raise not_found("Board", body.board_id)  # deleted meanwhile
    position = ordering.count_children(session, BoardList.board_id, body.board_id)
    lst = BoardList(board_id=body.board_id, name=body.name, position=position)
    session.add(lst)
    session.commit()
    return lst


@router.patch("/{list_id}", response_model=ListOut)
def update_list(list_id: IdPath, body: ListUpdate, user: CurrentUser, session: SessionDep):
    """Rename and/or reorder within the board (``position`` = target index)."""
    lst = own_list(session, user, list_id)
    if body.position is not None:
        lst = _lock_board_and_reload(session, list_id, lst.board_id)
        ordering.move(session, BoardList.board_id, lst, lst.board_id, body.position)
    if body.name is not None:
        lst.name = body.name
    session.commit()
    return lst


@router.delete("/{list_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_list(list_id: IdPath, user: CurrentUser, session: SessionDep):
    lst = own_list(session, user, list_id)
    lst = _lock_board_and_reload(session, list_id, lst.board_id)
    ordering.remove(session, BoardList.board_id, lst)  # its cards go via ON DELETE CASCADE
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
