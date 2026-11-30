import pytest

from app.config import normalize_db_url


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("postgres://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql://u:p@h/db?sslmode=require", "postgresql+psycopg://u:p@h/db?sslmode=require"),
        ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
    ],
)
def test_database_urls_use_psycopg3(url, expected):
    assert normalize_db_url(url) == expected


def test_api_routes_are_published(client):
    paths = client.get("/api/openapi.json").json()["paths"]
    assert {
        "/api/boards",
        "/api/boards/{board_id}",
        "/api/lists",
        "/api/lists/{list_id}",
        "/api/cards",
        "/api/cards/{card_id}",
        "/api/auth/signup",
        "/api/auth/login",
        "/api/auth/logout",
        "/api/auth/me",
        "/api/health",
    } <= set(paths)
