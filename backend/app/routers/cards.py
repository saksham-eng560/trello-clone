from fastapi import APIRouter, Response, status

from app import ordering
from app.access import own_card, own_list
from app.auth import CurrentUser
from app.db import SessionDep
from app.errors import conflict, not_found
from app.models import BoardList, Card
from app.schemas import CardCreate, CardOut, CardUpdate, IdPath

router = APIRouter(prefix="/cards", tags=["cards"])


def _lock_and_reload(session, card_id: int, source: int, list_ids: list[int]):
    """Lock the lists, then re-read the card. Another request may have moved or
    deleted it between our first read and getting the locks; if it left ``source``
    we would be editing a list we do not hold, so answer 409 instead."""
    locked = ordering.lock_rows(session, BoardList, list_ids)
    card = session.get(Card, card_id, populate_existing=True)
    if card is None:
        raise not_found("Card", card_id)
    if card.list_id != source:
        raise conflict(f"Card {card_id} was moved by another request; reload and retry")
    return card, locked


@router.post("", response_model=CardOut, status_code=status.HTTP_201_CREATED)
def create_card(body: CardCreate, user: CurrentUser, session: SessionDep):
    own_list(session, user, body.list_id)
    if not ordering.lock_rows(session, BoardList, [body.list_id]):
        raise not_found("List", body.list_id)  # deleted meanwhile
    position = ordering.count_children(session, Card.list_id, body.list_id)
    card = Card(list_id=body.list_id, title=body.title, position=position)
    session.add(card)
    session.commit()
    return card


@router.patch("/{card_id}", response_model=CardOut)
def update_card(card_id: IdPath, body: CardUpdate, user: CurrentUser, session: SessionDep):
    """Rename and/or move. Drag-and-drop sends {list_id, position}: the destination
    list and the card's index in it. ``list_id`` alone moves the card to the end of
    another list (and is a no-op for the list it is already in)."""
    card = own_card(session, user, card_id)
    source = card.list_id
    target = source if body.list_id is None else body.list_id
    if target != source:
        own_list(session, user, target)  # only into the user's own lists
    if body.position is not None or target != source:
        card, locked = _lock_and_reload(session, card_id, source, [source, target])
        if target not in locked:
            raise not_found("List", target)
        ordering.move(session, Card.list_id, card, target, body.position)
    if body.title is not None:
        card.title = body.title
    session.commit()
    return card


@router.delete("/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_card(card_id: IdPath, user: CurrentUser, session: SessionDep):
    card = own_card(session, user, card_id)
    card, _ = _lock_and_reload(session, card_id, card.list_id, [card.list_id])
    ordering.remove(session, Card.list_id, card)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
