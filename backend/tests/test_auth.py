"""Signup, login, logout, sessions, and that users only ever see their own boards."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from tests.helpers import board_with_lists, create_board

PASSWORD = "correct horse battery"


def signup(client, email="new@example.com", password=PASSWORD):
    return client.post("/api/auth/signup", json={"email": email, "password": password})


def login(client, email="new@example.com", password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_signup_logs_in_and_normalises_the_email(anon_client):
    response = signup(anon_client, email="  New@Example.COM ")
    assert response.status_code == 201
    assert response.json() == {"id": 2, "email": "new@example.com"}  # user 1 is the fixture's
    assert anon_client.get("/api/auth/me").json() == {"id": 2, "email": "new@example.com"}


def test_session_cookie_is_httponly_and_samesite_strict(anon_client):
    cookie = signup(anon_client).headers["set-cookie"].lower()
    assert cookie.startswith("session=")
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "max-age=2592000" in cookie  # 30 days
    assert "secure" not in cookie  # plain-http development


@pytest.mark.parametrize(("forwarded_proto", "secure"), [("https", True), (None, False)])
def test_secure_flag_follows_the_proxy_scheme(new_client, forwarded_proto, secure):
    """On Vercel, the uvicorn that runs the app has proxy headers on and trusts the
    platform, so X-Forwarded-Proto: https becomes the request scheme (modelled here
    with uvicorn's middleware). The logout cookie must carry the same attributes, or
    browsers keep the old one."""
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    from app.main import app

    proxied = new_client(ProxyHeadersMiddleware(app, trusted_hosts="*"))
    headers = {"X-Forwarded-Proto": forwarded_proto} if forwarded_proto else {}
    body = {"email": "new@example.com", "password": PASSWORD}
    issued = proxied.post("/api/auth/signup", json=body, headers=headers).headers["set-cookie"]
    cleared = proxied.post("/api/auth/logout", headers=headers).headers["set-cookie"].lower()
    assert ("secure" in issued.lower()) is secure
    assert ("secure" in cleared) is secure
    assert "max-age=0" in cleared and "httponly" in cleared and "samesite=strict" in cleared


def test_password_is_stored_as_argon2id_hash_only(anon_client, engine):
    signup(anon_client)
    with engine.connect() as conn:
        stored = conn.execute(
            text("SELECT password_hash FROM users WHERE email = 'new@example.com'")
        ).scalar()
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


def test_signup_with_taken_email_is_409_whatever_the_case(anon_client, new_client):
    assert signup(anon_client, email="dup@example.com").status_code == 201
    response = signup(new_client(), email="DUP@example.com")
    assert response.status_code == 409
    assert response.json() == {"detail": "An account with this email already exists"}


@pytest.mark.parametrize(
    "body",
    [
        {"email": "not-an-email", "password": PASSWORD},
        {"email": "a@b", "password": PASSWORD},
        {"email": "a@example.com", "password": "short"},
        {"email": "a@example.com", "password": "x" * 129},
        {"email": "a@example.com"},
        {"email": "a@example.com", "password": PASSWORD, "admin": True},
    ],
)
def test_bad_signup_input_is_422(anon_client, body):
    assert anon_client.post("/api/auth/signup", json=body).status_code == 422


def test_validation_errors_never_echo_the_password(anon_client):
    response = anon_client.post(
        "/api/auth/signup", json={"email": "a@example.com", "password": "hunter2"}
    )
    assert response.status_code == 422
    assert "hunter2" not in response.text
    assert set(response.json()["detail"][0]) == {"loc", "msg", "type"}


def test_login_with_right_password(anon_client, new_client):
    signup(anon_client)
    fresh = new_client()
    response = login(fresh, email="NEW@example.com")
    assert response.status_code == 200
    assert response.json()["email"] == "new@example.com"
    assert fresh.get("/api/auth/me").status_code == 200


@pytest.mark.parametrize(
    ("email", "password"), [("new@example.com", "wrong password"), ("nobody@example.com", PASSWORD)]
)
def test_wrong_password_and_unknown_email_get_the_same_answer(
    anon_client, new_client, email, password
):
    signup(anon_client)
    fresh = new_client()
    response = login(fresh, email=email, password=password)
    assert response.status_code == 401
    assert response.json() == {"detail": "Wrong email or password"}
    assert "set-cookie" not in response.headers


def test_logout_revokes_the_session_on_the_server(anon_client, new_client):
    signup(anon_client)
    token = anon_client.cookies.get("session")
    response = anon_client.post("/api/auth/logout")
    assert response.status_code == 204
    assert 'session=""' in response.headers["set-cookie"]  # cookie cleared
    replay = new_client()
    replay.cookies.set("session", token)  # a stolen copy of the old cookie
    assert replay.get("/api/auth/me").status_code == 401


def test_logout_without_a_session_is_harmless(anon_client):
    assert anon_client.post("/api/auth/logout").status_code == 204


def test_expired_session_is_rejected(client, engine):
    with engine.begin() as conn:
        conn.execute(text("UPDATE sessions SET expires_at = now() - interval '1 second'"))
    assert client.get("/api/auth/me").json() == {"detail": "Not logged in"}


@pytest.mark.parametrize("cookie", ["", "garbage", "x" * 5000])
def test_made_up_session_cookies_are_rejected(anon_client, cookie):
    anon_client.cookies.set("session", cookie)
    assert anon_client.get("/api/boards").status_code == 401


PROTECTED = [
    ("get", "/api/auth/me", None),
    ("get", "/api/boards", None),
    ("post", "/api/boards", {"name": "x"}),
    ("get", "/api/boards/1", None),
    ("patch", "/api/boards/1", {"name": "x"}),
    ("delete", "/api/boards/1", None),
    ("post", "/api/lists", {"board_id": 1, "name": "x"}),
    ("patch", "/api/lists/1", {"name": "x"}),
    ("delete", "/api/lists/1", None),
    ("post", "/api/cards", {"list_id": 1, "title": "x"}),
    ("patch", "/api/cards/1", {"title": "x"}),
    ("delete", "/api/cards/1", None),
]


@pytest.mark.parametrize(("method", "url", "body"), PROTECTED)
def test_every_board_route_requires_login(client, anon_client, method, url, body):
    board_with_lists(client, {"A": ["a"]})  # ids 1 exist, so 401 is not a 404 in disguise
    response = anon_client.request(method, url, json=body)
    assert response.status_code == 401
    assert response.json() == {"detail": "Not logged in"}


def test_users_only_see_their_own_boards(client, other_client):
    create_board(client, "Mine")
    create_board(other_client, "Theirs")
    assert [b["name"] for b in client.get("/api/boards").json()] == ["Mine"]
    assert [b["name"] for b in other_client.get("/api/boards").json()] == ["Theirs"]


@pytest.mark.parametrize(
    ("method", "url", "body", "kind"),
    [
        ("get", "/api/boards/{board}", None, "Board"),
        ("patch", "/api/boards/{board}", {"name": "pwned"}, "Board"),
        ("delete", "/api/boards/{board}", None, "Board"),
        ("post", "/api/lists", {"board_id": "{board}", "name": "x"}, "Board"),
        ("patch", "/api/lists/{list}", {"name": "pwned"}, "List"),
        ("patch", "/api/lists/{list}", {"position": 0}, "List"),
        ("delete", "/api/lists/{list}", None, "List"),
        ("post", "/api/cards", {"list_id": "{list}", "title": "x"}, "List"),
        ("patch", "/api/cards/{card}", {"title": "pwned"}, "Card"),
        ("patch", "/api/cards/{card}", {"position": 0}, "Card"),
        ("delete", "/api/cards/{card}", None, "Card"),
    ],
)
def test_other_users_data_looks_like_it_does_not_exist(
    client, other_client, method, url, body, kind
):
    board, lists, cards = board_with_lists(client, {"Todo": ["a", "b"]})
    ids = {"board": board["id"], "list": lists["Todo"], "card": cards["a"]}
    url = url.format(**ids)
    if body:
        body = {k: int(v.format(**ids)) if k.endswith("_id") else v for k, v in body.items()}
    response = other_client.request(method, url, json=body)
    assert response.status_code == 404
    assert response.json()["detail"].startswith(f"{kind} ")
    # and nothing changed for the owner
    after = client.get(f"/api/boards/{board['id']}").json()
    assert after["name"] == "Board"
    assert [c["title"] for c in after["lists"][0]["cards"]] == ["a", "b"]


def test_cannot_move_own_card_into_someone_elses_list(client, other_client):
    _, their_lists, _ = board_with_lists(other_client, {"Theirs": []})
    board, _, cards = board_with_lists(client, {"Mine": ["a"]})
    response = client.patch(f"/api/cards/{cards['a']}", json={"list_id": their_lists["Theirs"]})
    assert response.status_code == 404
    assert response.json() == {"detail": f"List {their_lists['Theirs']} not found"}
    assert other_client.get("/api/boards/1").json()["lists"][0]["cards"] == []


def test_login_is_rate_limited_per_client(anon_client):
    statuses = [login(anon_client, password="wrong password").status_code for _ in range(11)]
    assert statuses == [401] * 10 + [429]
    assert login(anon_client).json() == {
        "detail": "Too many attempts. Wait a minute and try again."
    }


def test_rate_limit_uses_the_last_forwarded_address(anon_client):
    """Vercel sends only the client's address; behind a proxy that appends instead, a
    client can put anything in front of it. Changing an earlier entry must not reset
    the limit."""
    for i in range(10):
        headers = {"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.7"}
        anon_client.post(
            "/api/auth/login", json={"email": "a@b.co", "password": "x"}, headers=headers
        )
    spoofed = {"X-Forwarded-For": "10.9.9.9, 203.0.113.7"}
    other_ip = {"X-Forwarded-For": "10.9.9.9, 198.51.100.4"}
    body = {"email": "a@b.co", "password": "x"}
    assert anon_client.post("/api/auth/login", json=body, headers=spoofed).status_code == 429
    assert anon_client.post("/api/auth/login", json=body, headers=other_ip).status_code == 401


def test_unknown_email_still_costs_one_password_check(anon_client, monkeypatch):
    """Response time must not reveal whether an email has an account."""
    from app import auth

    checked = []
    real = auth._password_matches
    monkeypatch.setattr(auth, "_password_matches", lambda h, p: checked.append(h) or real(h, p))
    assert login(anon_client, email="nobody@example.com").status_code == 401
    assert checked == [auth._DUMMY_HASH]


def test_signup_is_rate_limited_per_client(anon_client):
    statuses = [signup(anon_client, email=f"u{i}@example.com").status_code for i in range(6)]
    assert statuses == [201] * 5 + [429]


def test_rate_limited_answer_says_when_to_retry(anon_client):
    for _ in range(10):
        login(anon_client, password="wrong password")
    response = login(anon_client)
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"


def test_the_limit_lifts_after_the_minute_it_promises(anon_client, limiter_clock):
    for _ in range(10):
        login(anon_client, password="wrong password")
    limiter_clock(59)
    assert login(anon_client).status_code == 429
    limiter_clock(1)
    assert login(anon_client).status_code == 401


def test_simultaneous_logins_are_counted_exactly(anon_client):
    """The count lives in one database row that every instance updates atomically, so
    twenty logins at once from one address get exactly ten tries, not ten each."""
    with ThreadPoolExecutor(max_workers=20) as pool:
        statuses = list(pool.map(lambda _: login(anon_client, password="x").status_code, range(20)))
    assert Counter(statuses) == {401: 10, 429: 10}


def test_old_windows_are_tidied_away(anon_client, engine, limiter_clock):
    from app import ratelimit

    now = ratelimit._now()
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO rate_limits VALUES ('login:old', :t, 3), ('login:recent', :r, 3)"),
            {"t": now - 3601, "r": now - 30},
        )
    login(anon_client)
    with engine.connect() as conn:
        left = set(conn.execute(text("SELECT bucket FROM rate_limits")).scalars())
    assert left == {"login:recent", "login:testclient"}


def test_overlong_login_password_is_rejected_before_any_hashing(anon_client, monkeypatch):
    from app import auth

    monkeypatch.setattr(auth, "_password_matches", lambda *a: pytest.fail("hashed it"))
    assert login(anon_client, password="x" * 129).status_code == 422


def test_logging_out_one_browser_keeps_the_others(anon_client, new_client):
    signup(anon_client)
    laptop, phone = new_client(), new_client()
    assert login(laptop).status_code == 200
    assert login(phone).status_code == 200
    assert laptop.post("/api/auth/logout").status_code == 204
    assert laptop.get("/api/auth/me").status_code == 401
    assert phone.get("/api/auth/me").status_code == 200
    assert anon_client.get("/api/auth/me").status_code == 200  # the signup session too


def test_busy_password_hashing_answers_503_instead_of_queueing(anon_client, monkeypatch):
    """Requests waiting for a hashing slot would hold worker threads that every other
    route needs; with no slot free they give up quickly instead."""
    import threading

    from app import auth

    monkeypatch.setattr(auth, "_hashing_slots", threading.BoundedSemaphore(1))
    monkeypatch.setattr(auth, "HASH_WAIT_SECONDS", 0.05)
    auth._hashing_slots.acquire()  # someone else is hashing
    try:
        response = login(anon_client)
    finally:
        auth._hashing_slots.release()
    assert response.status_code == 503
    assert response.json() == {"detail": "Too many sign-ins at once. Try again shortly."}


def test_login_and_session_failures_are_distinguishable(anon_client):
    """The SPA must not treat a failed login like an expired session (both are 401)."""
    assert anon_client.get("/api/auth/me").json() == {"detail": "Not logged in"}
    assert login(anon_client).json() == {"detail": "Wrong email or password"}
