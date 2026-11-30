"""Dense ordering of siblings: lists within a board, cards within a list.

Siblings always hold positions 0..n-1. Clients send a target *index* (what a
drag-and-drop library reports); these helpers shift the neighbours to open or
close a gap, so the client never has to know or invent position values.

Concurrency: before shifting anything, a request locks rows with SELECT ... FOR
UPDATE so that two requests on the same board or list run one after the other
instead of interleaving their shifts. One rule keeps deadlocks out:

* Card writes lock the list row(s) they touch, in id order.
* List writes lock the board row, then *every* list row of that board, in id
  order, because shifting list positions updates (and so locks) those rows too.
  Left to the UPDATE, they would be locked in storage order and could cross a
  card move holding the same rows in id order.

So list rows are always taken in ascending id, and cards are only touched while
their list's row is held. Tests: tests/test_invariants.py (mutation-checked).

Functions take the parent foreign-key column, e.g. ``Card.list_id``, and derive
the model from it, so the same code orders both lists and cards.
"""

from collections.abc import Iterable

from sqlalchemy import func, select, update
from sqlalchemy.orm import InstrumentedAttribute, Session


def lock_rows(session: Session, model: type, ids: Iterable[int]) -> set[int]:
    """SELECT ... FOR UPDATE the given rows (in id order) and return the ids that exist."""
    stmt = select(model.id).where(model.id.in_(set(ids))).order_by(model.id).with_for_update()
    return set(session.scalars(stmt))


def lock_children(session: Session, parent_col: InstrumentedAttribute, parent_id: int) -> None:
    """Lock every row under one parent (e.g. all lists of a board), in id order."""
    model = parent_col.class_
    session.execute(
        select(model.id).where(parent_col == parent_id).order_by(model.id).with_for_update()
    )


def count_children(session: Session, parent_col: InstrumentedAttribute, parent_id: int) -> int:
    """Number of siblings under one parent, i.e. the index a new item is appended at."""
    model = parent_col.class_
    return session.scalar(select(func.count()).select_from(model).where(parent_col == parent_id))


def move(
    session: Session,
    parent_col: InstrumentedAttribute,
    item,
    new_parent_id: int,
    index: int | None,
) -> None:
    """Move ``item`` to ``index`` under ``new_parent_id`` (same or another parent).

    ``index`` is clamped to the end of the destination; ``None`` means "append".
    """
    model = parent_col.class_
    _close_gap(session, parent_col, getattr(item, parent_col.key), item.position)

    others = session.scalar(
        select(func.count())
        .select_from(model)
        .where(parent_col == new_parent_id, model.id != item.id)
    )
    index = others if index is None else min(index, others)
    session.execute(
        update(model)
        .where(parent_col == new_parent_id, model.position >= index, model.id != item.id)
        .values(position=model.position + 1)
    )
    setattr(item, parent_col.key, new_parent_id)
    item.position = index


def remove(session: Session, parent_col: InstrumentedAttribute, item) -> None:
    """Delete ``item`` and shift the siblings after it down by one."""
    parent_id, position = getattr(item, parent_col.key), item.position
    session.delete(item)
    session.flush()
    _close_gap(session, parent_col, parent_id, position)


def _close_gap(
    session: Session, parent_col: InstrumentedAttribute, parent_id: int, position: int
) -> None:
    model = parent_col.class_
    session.execute(
        update(model)
        .where(parent_col == parent_id, model.position > position)
        .values(position=model.position - 1)
    )
