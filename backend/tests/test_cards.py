import pytest

from tests.helpers import board_with_lists, create_card, layout


def move(client, card_id, **body):
    return client.patch(f"/api/cards/{card_id}", json=body)


def test_cards_are_appended_in_order(client):
    _, ids, _ = board_with_lists(client, {"Todo": []})
    created = [create_card(client, ids["Todo"], title) for title in ("a", "b")]
    assert [(c["title"], c["position"]) for c in created] == [("a", 0), ("b", 1)]


def test_create_card_on_missing_list_is_404(client):
    response = client.post("/api/cards", json={"list_id": 999, "title": "a"})
    assert response.status_code == 404
    assert response.json() == {"detail": "List 999 not found"}


@pytest.mark.parametrize(
    "body",
    [{"title": ""}, {"title": "  "}, {"title": "x" * 501}, {"title": "a", "position": 0}, {}],
)
def test_bad_card_input_is_rejected(client, body):
    _, ids, _ = board_with_lists(client, {"Todo": []})
    assert client.post("/api/cards", json={"list_id": ids["Todo"], **body}).status_code == 422


def test_card_title_at_max_length_is_accepted(client):
    _, ids, _ = board_with_lists(client, {"Todo": []})
    response = client.post("/api/cards", json={"list_id": ids["Todo"], "title": "x" * 500})
    assert response.status_code == 201


def test_rename_card(client):
    board, lists, cards = board_with_lists(client, {"Todo": ["a", "b"]})
    response = move(client, cards["a"], title=" A! ")
    assert response.status_code == 200
    expected = {"id": cards["a"], "list_id": lists["Todo"], "title": "A!", "position": 0}
    assert response.json() == expected
    assert layout(client, board["id"]) == {"Todo": ["A!", "b"]}


@pytest.mark.parametrize("extra", [{}, {"title": "A"}, {"position": None}])
def test_own_list_id_without_position_does_not_move(client, extra):
    """A client that PATCHes the whole card ({title, list_id}) must not reorder it."""
    board, lists, cards = board_with_lists(client, {"Todo": ["a", "b", "c"]})
    response = move(client, cards["a"], list_id=lists["Todo"], **extra)
    assert response.status_code == 200
    assert response.json()["position"] == 0
    assert layout(client, board["id"])["Todo"][1:] == ["b", "c"]


def test_huge_position_is_clamped_not_an_error(client):
    board, _, cards = board_with_lists(client, {"Todo": ["a", "b"]})
    assert move(client, cards["a"], position=2**63).json()["position"] == 1
    assert layout(client, board["id"]) == {"Todo": ["b", "a"]}


@pytest.mark.parametrize("card", ["a", "c"])
def test_delete_first_or_last_card(client, card):
    board, _, cards = board_with_lists(client, {"Todo": ["a", "b", "c"]})
    assert client.delete(f"/api/cards/{cards[card]}").status_code == 204
    assert layout(client, board["id"]) == {"Todo": [t for t in "abc" if t != card]}


def test_delete_only_card_then_add_again(client):
    board, lists, cards = board_with_lists(client, {"Todo": ["a"]})
    assert client.delete(f"/api/cards/{cards['a']}").status_code == 204
    assert create_card(client, lists["Todo"], "b")["position"] == 0
    assert layout(client, board["id"]) == {"Todo": ["b"]}


def test_card_can_move_to_a_list_on_another_board(client):
    """Allowed on purpose (Trello allows it too); the UI only moves within a board."""
    first, _, cards = board_with_lists(client, {"Todo": ["a"]})
    second, lists, _ = board_with_lists(client, {"Elsewhere": []})
    assert move(client, cards["a"], list_id=lists["Elsewhere"]).status_code == 200
    assert layout(client, first["id"]) == {"Todo": []}
    assert layout(client, second["id"]) == {"Elsewhere": ["a"]}


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("get", "/api/boards/2147483648", None),
        ("delete", "/api/lists/0", None),
        ("patch", "/api/cards/99999999999", {"title": "x"}),
        ("post", "/api/cards", {"list_id": 2**31, "title": "x"}),
        ("post", "/api/lists", {"board_id": 10**30, "name": "x"}),
        ("patch", "/api/cards/1", {"list_id": 2**63}),
    ],
)
def test_ids_outside_the_integer_column_range_are_422(client, method, url, body):
    """Postgres would reject the comparison itself (a 500), so the API refuses first."""
    assert client.request(method, url, json=body).status_code == 422


@pytest.mark.parametrize(
    ("card", "index", "expected"),
    [
        ("a", 2, ["b", "c", "a", "d"]),  # down
        ("d", 1, ["a", "d", "b", "c"]),  # up
        ("b", 1, ["a", "b", "c", "d"]),  # same slot: no-op
        ("a", 99, ["b", "c", "d", "a"]),  # past the end: last
    ],
)
def test_move_within_list(client, card, index, expected):
    board, _, cards = board_with_lists(client, {"Todo": ["a", "b", "c", "d"]})
    response = move(client, cards[card], position=index)
    assert response.status_code == 200
    assert response.json()["position"] == expected.index(card)
    assert layout(client, board["id"]) == {"Todo": expected}


@pytest.mark.parametrize(
    ("index", "expected_done"),
    [(0, ["b", "x", "y"]), (1, ["x", "b", "y"]), (2, ["x", "y", "b"]), (None, ["x", "y", "b"])],
)
def test_move_to_another_list(client, index, expected_done):
    board, lists, cards = board_with_lists(client, {"Todo": ["a", "b", "c"], "Done": ["x", "y"]})
    body = {"list_id": lists["Done"]} | ({} if index is None else {"position": index})
    response = move(client, cards["b"], **body)
    assert response.status_code == 200
    assert response.json()["list_id"] == lists["Done"]
    assert layout(client, board["id"]) == {"Todo": ["a", "c"], "Done": expected_done}


def test_move_into_empty_list(client):
    board, lists, cards = board_with_lists(client, {"Todo": ["a"], "Done": []})
    assert move(client, cards["a"], list_id=lists["Done"], position=3).json()["position"] == 0
    assert layout(client, board["id"]) == {"Todo": [], "Done": ["a"]}


def test_move_and_rename_together(client):
    board, lists, cards = board_with_lists(client, {"Todo": ["a"], "Done": ["x"]})
    response = move(client, cards["a"], list_id=lists["Done"], position=0, title="A")
    assert response.status_code == 200
    assert layout(client, board["id"]) == {"Todo": [], "Done": ["A", "x"]}


def test_move_to_missing_list_is_404_and_changes_nothing(client):
    board, _, cards = board_with_lists(client, {"Todo": ["a", "b"]})
    response = move(client, cards["a"], list_id=999, position=0, title="renamed")
    assert response.status_code == 404
    assert response.json() == {"detail": "List 999 not found"}
    assert layout(client, board["id"]) == {"Todo": ["a", "b"]}


@pytest.mark.parametrize("body", [{}, {"position": -1}, {"title": ""}, {"listId": 2}])
def test_bad_card_patch_is_rejected(client, body):
    _, _, cards = board_with_lists(client, {"Todo": ["a"]})
    assert move(client, cards["a"], **body).status_code == 422


def test_delete_card_closes_gap(client):
    board, _, cards = board_with_lists(client, {"Todo": ["a", "b", "c"]})
    assert client.delete(f"/api/cards/{cards['b']}").status_code == 204
    assert layout(client, board["id"]) == {"Todo": ["a", "c"]}
    assert client.delete(f"/api/cards/{cards['b']}").status_code == 404


@pytest.mark.parametrize(("method", "body"), [("patch", {"title": "x"}), ("delete", None)])
def test_missing_card_is_404(client, method, body):
    response = client.request(method, "/api/cards/999", json=body)
    assert response.status_code == 404
    assert response.json() == {"detail": "Card 999 not found"}
