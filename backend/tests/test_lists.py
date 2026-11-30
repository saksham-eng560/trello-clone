import pytest
from sqlalchemy import text

from tests.helpers import board_with_lists, create_board, create_list, layout


def test_lists_are_appended_in_order(client):
    board = create_board(client)
    created = [create_list(client, board["id"], name) for name in ("A", "B", "C")]
    assert [(lst["name"], lst["position"]) for lst in created] == [("A", 0), ("B", 1), ("C", 2)]


def test_positions_are_per_board(client):
    first, second = create_board(client), create_board(client)
    assert create_list(client, first["id"], "A")["position"] == 0
    assert create_list(client, second["id"], "B")["position"] == 0


def test_create_list_on_missing_board_is_404(client):
    response = client.post("/api/lists", json={"board_id": 999, "name": "A"})
    assert response.status_code == 404
    assert response.json() == {"detail": "Board 999 not found"}


def test_rename_list_keeps_position(client):
    board, ids, _ = board_with_lists(client, {"A": [], "B": []})
    response = client.patch(f"/api/lists/{ids['B']}", json={"name": "Renamed"})
    assert response.status_code == 200
    assert response.json()["position"] == 1
    assert list(layout(client, board["id"])) == ["A", "Renamed"]


@pytest.mark.parametrize(
    ("moved", "index", "expected"),
    [
        ("A", 2, ["B", "C", "A"]),
        ("C", 0, ["C", "A", "B"]),
        ("B", 1, ["A", "B", "C"]),
        ("A", 99, ["B", "C", "A"]),  # past the end means last
    ],
)
def test_reorder_list(client, moved, index, expected):
    board, ids, _ = board_with_lists(client, {"A": [], "B": [], "C": []})
    response = client.patch(f"/api/lists/{ids[moved]}", json={"position": index})
    assert response.status_code == 200
    assert response.json()["position"] == expected.index(moved)
    assert list(layout(client, board["id"])) == expected


def test_reorder_and_rename_together(client):
    board, ids, _ = board_with_lists(client, {"A": [], "B": []})
    response = client.patch(f"/api/lists/{ids['A']}", json={"name": "Z", "position": 1})
    assert response.json()["name"] == "Z"
    assert list(layout(client, board["id"])) == ["B", "Z"]


@pytest.mark.parametrize(
    "body", [{}, {"position": -1}, {"name": "  "}, {"board_id": 2}, {"position": "first"}]
)
def test_bad_list_patch_is_rejected(client, body):
    _, ids, _ = board_with_lists(client, {"A": []})
    assert client.patch(f"/api/lists/{ids['A']}", json=body).status_code == 422


def test_delete_list_closes_gap_and_removes_its_cards(client, engine):
    board, ids, _ = board_with_lists(client, {"A": ["a1"], "B": ["b1", "b2"], "C": ["c1"]})
    assert client.delete(f"/api/lists/{ids['B']}").status_code == 204
    assert layout(client, board["id"]) == {"A": ["a1"], "C": ["c1"]}  # also checks density
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM cards")).scalar() == 2


@pytest.mark.parametrize(("method", "body"), [("patch", {"name": "x"}), ("delete", None)])
def test_missing_list_is_404(client, method, body):
    response = client.request(method, "/api/lists/999", json=body)
    assert response.status_code == 404
    assert response.json() == {"detail": "List 999 not found"}
