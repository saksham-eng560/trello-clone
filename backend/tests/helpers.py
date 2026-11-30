def create_board(client, name="Board"):
    response = client.post("/api/boards", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def create_list(client, board_id, name):
    response = client.post("/api/lists", json={"board_id": board_id, "name": name})
    assert response.status_code == 201, response.text
    return response.json()


def create_card(client, list_id, title):
    response = client.post("/api/cards", json={"list_id": list_id, "title": title})
    assert response.status_code == 201, response.text
    return response.json()


def get_board(client, board_id):
    response = client.get(f"/api/boards/{board_id}")
    assert response.status_code == 200, response.text
    board = response.json()
    assert_dense(board)
    return board


def layout(client, board_id):
    """{list name: [card titles]} in display order. Also checks positions are dense."""
    return {
        lst["name"]: [card["title"] for card in lst["cards"]]
        for lst in get_board(client, board_id)["lists"]
    }


def assert_dense(board):
    """Lists and cards are numbered 0..n-1, in order, and point at their parent."""
    assert [lst["position"] for lst in board["lists"]] == list(range(len(board["lists"])))
    for lst in board["lists"]:
        assert lst["board_id"] == board["id"]
        assert [card["position"] for card in lst["cards"]] == list(range(len(lst["cards"])))
        assert all(card["list_id"] == lst["id"] for card in lst["cards"])


def board_with_lists(client, spec):
    """spec = {"Todo": ["a"], "Done": []} -> (board, {list name: id}, {card title: id})."""
    board = create_board(client)
    list_ids, card_ids = {}, {}
    for list_name, titles in spec.items():
        list_ids[list_name] = create_list(client, board["id"], list_name)["id"]
        for title in titles:
            card_ids[title] = create_card(client, list_ids[list_name], title)["id"]
    return board, list_ids, card_ids
