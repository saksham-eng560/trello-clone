"""Ordering invariants: random sequences checked against a model, real lock races,
concurrent requests, and the database constraints underneath."""

import random
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.helpers import board_with_lists, create_card, create_list, get_board


def actual_layout(client, board_id):
    """[(list id, [card ids])] in display order (get_board also checks density)."""
    board = get_board(client, board_id)
    return [(lst["id"], [c["id"] for c in lst["cards"]]) for lst in board["lists"]]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_random_operations_match_a_simple_model(client, seed):
    """300 random card/list operations, each checked against a plain Python model.
    A second board must never change: that catches a shift that forgets its parent filter."""
    rng = random.Random(seed)
    bystander, _, _ = board_with_lists(client, {"X": ["x1", "x2"], "Y": ["y1"]})
    bystander_before = actual_layout(client, bystander["id"])
    spec = {"A": ["a1", "a2"], "B": ["b1"], "C": ["c1", "c2", "c3"]}
    board, lists, cards = board_with_lists(client, spec)
    order = [lists[name] for name in spec]
    cards_in = {lists[name]: [cards[t] for t in titles] for name, titles in spec.items()}

    for step in range(300):
        all_cards = [c for lid in order for c in cards_in[lid]]
        op = rng.choice(["card+", "move", "move", "move", "list>", "card-", "list+", "list-"])
        if not order:
            op = "list+"
        elif not all_cards and op in ("move", "card-"):
            op = "card+"

        if op == "card+":
            lid = rng.choice(order)
            cards_in[lid].append(create_card(client, lid, f"card{step}")["id"])
        elif op == "move":
            card = rng.choice(all_cards)
            source = next(lid for lid in order if card in cards_in[lid])
            target = rng.choice(order)
            index = rng.choice([None, *range(len(cards_in[target]) + 2)])
            body = {"list_id": target} | ({} if index is None else {"position": index})
            response = client.patch(f"/api/cards/{card}", json=body)
            assert response.status_code == 200
            if not (target == source and index is None):  # same list, no index: no-op
                cards_in[source].remove(card)
                slot = len(cards_in[target]) if index is None else index
                cards_in[target].insert(slot, card)
            assert response.json()["list_id"] == target
            assert response.json()["position"] == cards_in[target].index(card)
        elif op == "list>":
            lid, index = rng.choice(order), rng.randrange(len(order) + 1)
            response = client.patch(f"/api/lists/{lid}", json={"position": index})
            assert response.status_code == 200
            order.remove(lid)
            order.insert(index, lid)
            assert response.json()["position"] == order.index(lid)
        elif op == "card-":
            card = rng.choice(all_cards)
            assert client.delete(f"/api/cards/{card}").status_code == 204
            for lid in order:
                if card in cards_in[lid]:
                    cards_in[lid].remove(card)
        elif op == "list+":
            lid = create_list(client, board["id"], f"list{step}")["id"]
            order.append(lid)
            cards_in[lid] = []
        else:  # list-
            lid = rng.choice(order)
            assert client.delete(f"/api/lists/{lid}").status_code == 204
            order.remove(lid)
            del cards_in[lid]

        assert actual_layout(client, board["id"]) == [(lid, cards_in[lid]) for lid in order]

    assert actual_layout(client, bystander["id"]) == bystander_before


def _wait_until_a_request_waits_for_a_lock(engine, timeout=30.0):
    """Returns as soon as the request is blocked, so the long timeout only matters
    on slow links (a request to a far-away database needs a few seconds to get there)."""
    deadline = time.monotonic() + timeout
    with engine.connect() as conn:
        while time.monotonic() < deadline:
            waiting = conn.execute(
                text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = current_database() AND wait_event_type = 'Lock'"
                )
            ).scalar()
            # pg_stat_activity is a snapshot taken at its first read in a transaction.
            # End the transaction, or every later poll sees that same stale picture.
            conn.rollback()
            if waiting:
                return
            time.sleep(0.01)
    raise AssertionError("the request never blocked on the list lock")


RACES = {
    # What another transaction does while our request waits for list A's lock.
    # Board: A = [a, b], B = [x].
    "card moved": [
        "UPDATE cards SET position = position - 1 WHERE list_id = :A AND position > 0",
        "UPDATE cards SET list_id = :B, position = 1 WHERE id = :a",
    ],
    "card deleted": [
        "DELETE FROM cards WHERE id = :a",
        "UPDATE cards SET position = position - 1 WHERE list_id = :A AND position > 0",
    ],
    "target list deleted": [
        "DELETE FROM lists WHERE id = :B",  # B is the last list, so no gap to close
    ],
}


@pytest.mark.parametrize(
    ("race", "method", "body", "expected_status", "expected_detail"),
    [
        ("card moved", "patch", {"position": 1}, 409, "Card {a} was moved by another request"),
        ("card moved", "delete", None, 409, "Card {a} was moved by another request"),
        ("card deleted", "patch", {"position": 1}, 404, "Card {a} not found"),
        ("card deleted", "delete", None, 404, "Card {a} not found"),
        ("target list deleted", "patch", {"list_id": "B"}, 404, "List {B} not found"),
    ],
)
def test_request_rereads_the_card_after_waiting_for_the_lock(
    client, engine, race, method, body, expected_status, expected_detail
):
    """The race the row locks exist for, made deterministic: our request reads card "a",
    then waits for list A's lock while another transaction changes things under it."""
    board, lists, cards = board_with_lists(client, {"A": ["a", "b"], "B": ["x"]})
    ids = {"A": lists["A"], "B": lists["B"], "a": cards["a"]}
    if body == {"list_id": "B"}:
        body = {"list_id": ids["B"]}

    with ThreadPoolExecutor(max_workers=1) as pool, engine.begin() as other:
        other.execute(text("SELECT id FROM lists WHERE id IN (:A, :B) ORDER BY id FOR UPDATE"), ids)
        future = pool.submit(client.request, method, f"/api/cards/{ids['a']}", json=body)
        _wait_until_a_request_waits_for_a_lock(engine)
        for statement in RACES[race]:
            other.execute(text(statement), ids)
        # leaving the block commits `other` and releases its locks
    response = future.result(timeout=10)

    assert response.status_code == expected_status, response.text
    assert response.json()["detail"].startswith(expected_detail.format(**ids))
    get_board(client, board["id"])  # still dense


def test_concurrent_moves_never_lose_or_duplicate_cards(client):
    """Without the per-list row locks, interleaved shifts would collide on
    (list_id, position) and fail with 500s or leave gaps."""
    board, lists, cards = board_with_lists(
        client, {"A": [f"a{i}" for i in range(6)], "B": [f"b{i}" for i in range(6)], "C": []}
    )
    card_ids, list_ids = list(cards.values()), list(lists.values())

    def worker(seed):
        rng = random.Random(seed)
        return [
            client.patch(
                f"/api/cards/{rng.choice(card_ids)}",
                json={"list_id": rng.choice(list_ids), "position": rng.randrange(8)},
            ).status_code
            for _ in range(25)
        ]

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = Counter(s for batch in pool.map(worker, range(8)) for s in batch)

    # 409 is the documented answer when another request moved the same card first.
    assert set(statuses) <= {200, 409}, statuses
    assert statuses[200] >= 50, statuses  # most moves must really happen
    final = actual_layout(client, board["id"])
    assert sorted(c for _, ids in final for c in ids) == sorted(card_ids)


def test_concurrent_mixed_operations_never_fail_or_corrupt(client, engine):
    """Card and list creates, moves, reorders and deletes all at once, some aimed at ids
    another thread just deleted. Every answer must be a clean 2xx, 404 or 409."""
    board, _, _ = board_with_lists(
        client, {name: [f"{name}{i}" for i in range(4)] for name in ("A", "B", "C")}
    )
    ops = ["move", "move", "move", "card+", "card-", "list>", "list>", "list+", "list-"]

    def worker(seed):
        rng = random.Random(seed)
        statuses = []
        for _ in range(30):
            op, card, lst = rng.choice(ops), rng.randint(1, 40), rng.randint(1, 8)
            if op == "move":
                body = {"list_id": lst, "position": rng.randrange(6)}
                r = client.patch(f"/api/cards/{card}", json=body)
            elif op == "card+":
                r = client.post("/api/cards", json={"list_id": lst, "title": "new"})
            elif op == "card-":
                r = client.delete(f"/api/cards/{card}")
            elif op == "list>":
                r = client.patch(f"/api/lists/{lst}", json={"position": rng.randrange(5)})
            elif op == "list+":
                r = client.post("/api/lists", json={"board_id": board["id"], "name": "new"})
            else:
                r = client.delete(f"/api/lists/{lst}")
            statuses.append(r.status_code)
        return statuses

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = Counter(s for batch in pool.map(worker, range(8)) for s in batch)

    assert set(statuses) <= {200, 201, 204, 404, 409}, statuses
    final = get_board(client, board["id"])  # dense lists and cards
    with engine.connect() as conn:  # and no card outside the board's lists
        stored = conn.execute(text("SELECT count(*) FROM cards")).scalar()
    assert stored == sum(len(lst["cards"]) for lst in final["lists"])


@pytest.mark.parametrize("kind", ["cards", "lists"])
def test_concurrent_creates_get_distinct_positions(client, kind):
    board, lists, _ = board_with_lists(client, {"A": []})
    if kind == "cards":
        url, body = "/api/cards", {"list_id": lists["A"], "title": "t"}
    else:
        url, body = "/api/lists", {"board_id": board["id"], "name": "n"}

    def worker(_):
        return [client.post(url, json=body).status_code for _ in range(10)]

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = [s for batch in pool.map(worker, range(8)) for s in batch]
    assert statuses == [201] * 80
    final = get_board(client, board["id"])  # positions are 0..n-1
    created = len(final["lists"][0]["cards"]) if kind == "cards" else len(final["lists"]) - 1
    assert created == 80


INSERT_SIBLING = {
    "cards": "INSERT INTO cards (list_id, title, position) VALUES (:parent, 'x', :position)",
    "lists": "INSERT INTO lists (board_id, name, position) VALUES (:parent, 'x', :position)",
}


@pytest.mark.parametrize("kind", ["cards", "lists"])
@pytest.mark.parametrize("position", [0, -1])  # 0 collides with the existing sibling
def test_database_rejects_duplicate_or_negative_positions(client, engine, kind, position):
    """Safety net below the API: positions are unique per parent (checked at commit)
    and never negative."""
    board, lists, _ = board_with_lists(client, {"A": ["a"]})
    parent = lists["A"] if kind == "cards" else board["id"]
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text(INSERT_SIBLING[kind]), {"parent": parent, "position": position})


@pytest.mark.parametrize("kind", ["cards", "lists"])
def test_uniqueness_is_checked_at_commit_not_per_statement(client, engine, kind):
    """The shifts in app/ordering.py pass through a temporary duplicate. That only works
    because the unique constraint is DEFERRABLE INITIALLY DEFERRED."""
    board, lists, cards = board_with_lists(client, {"A": ["a", "b"], "B": []})
    parent_col, parent, second = (
        ("list_id", lists["A"], cards["b"])
        if kind == "cards"
        else ("board_id", board["id"], lists["B"])
    )
    with engine.begin() as conn:  # swap positions 0 and 1 via a moment with two 1s
        conn.execute(
            text(f"UPDATE {kind} SET position = 1 WHERE {parent_col} = :p AND position = 0"),
            {"p": parent},
        )
        conn.execute(text(f"UPDATE {kind} SET position = 0 WHERE id = :id"), {"id": second})
    get_board(client, board["id"])  # committed, and still dense
