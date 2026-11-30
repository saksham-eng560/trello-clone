import pytest
from sqlalchemy import text

from tests.helpers import board_with_lists, create_board, get_board, layout


def test_create_and_list_boards(client):
    assert client.get("/api/boards").json() == []
    alpha = create_board(client, "  Alpha  ")
    create_board(client, "Beta")
    assert alpha == {"id": 1, "name": "Alpha"}
    assert [b["name"] for b in client.get("/api/boards").json()] == ["Alpha", "Beta"]


def test_new_board_has_no_lists(client):
    board = create_board(client)
    assert get_board(client, board["id"]) == {"id": board["id"], "name": "Board", "lists": []}


def test_get_board_returns_lists_and_cards_in_order(client):
    board, _, _ = board_with_lists(client, {"Todo": ["a", "b", "c"], "Doing": [], "Done": ["d"]})
    assert layout(client, board["id"]) == {"Todo": ["a", "b", "c"], "Doing": [], "Done": ["d"]}


def test_rename_board(client):
    board = create_board(client, "Old")
    response = client.patch(f"/api/boards/{board['id']}", json={"name": " New "})
    assert response.status_code == 200
    assert response.json() == {"id": board["id"], "name": "New"}


@pytest.mark.parametrize(
    "body",
    [{}, {"name": ""}, {"name": "   "}, {"name": "x" * 201}, {"name": 5}, {"name": "ok", "x": 1}],
)
def test_bad_board_input_is_rejected(client, body):
    assert client.post("/api/boards", json=body).status_code == 422


def test_board_name_at_max_length_is_accepted(client):
    assert client.post("/api/boards", json={"name": "x" * 200}).status_code == 201


@pytest.mark.parametrize(
    ("method", "body"), [("get", None), ("patch", {"name": "x"}), ("delete", None)]
)
def test_missing_board_is_404(client, method, body):
    response = client.request(method, "/api/boards/999", json=body)
    assert response.status_code == 404
    assert response.json() == {"detail": "Board 999 not found"}


def test_non_integer_id_is_422(client):
    assert client.get("/api/boards/abc").status_code == 422


def test_delete_board_removes_its_lists_and_cards_only(client, engine):
    doomed, _, _ = board_with_lists(client, {"Todo": ["a", "b"], "Done": ["c"]})
    kept, _, _ = board_with_lists(client, {"Keep": ["k"]})

    assert client.delete(f"/api/boards/{doomed['id']}").status_code == 204
    assert client.get(f"/api/boards/{doomed['id']}").status_code == 404
    assert layout(client, kept["id"]) == {"Keep": ["k"]}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM lists")).scalar() == 1
        assert conn.execute(text("SELECT count(*) FROM cards")).scalar() == 1
