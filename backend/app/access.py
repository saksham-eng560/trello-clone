"""Who may touch what: every board belongs to one user, and its lists and cards
belong to the board's owner.

Something owned by another user is answered exactly like something that does not
exist (404), so nobody can probe which ids are in use. Ownership never changes
after creation (boards keep their owner, lists keep their board, and cards only
move between lists of the same owner), so checking it on the first read is enough;
the routers' re-read under a lock only has to confirm the row still exists.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import not_found
from app.models import Board, BoardList, Card, User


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
