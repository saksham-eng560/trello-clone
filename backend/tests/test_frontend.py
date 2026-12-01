"""The React build is served by FastAPI without ever shadowing the API."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import api, serve_frontend

PAGE = {"Accept": "text/html,application/xhtml+xml"}  # what a browser sends for a page
FETCH = {"Accept": "*/*"}  # what fetch() sends by default

INDEX = "<!doctype html><title>Lanes</title>"


@pytest.fixture
def site(tmp_path):
    (tmp_path / "index.html").write_text(INDEX)
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('lanes')")
    app = FastAPI()
    app.include_router(api)
    serve_frontend(app, tmp_path)
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize("path", ["/", "/boards/7", "/login"])
def test_page_loads_get_the_app(site, path):
    response = site.get(path, headers=PAGE)
    assert response.status_code == 200
    assert response.text == INDEX


def test_built_files_are_served(site):
    response = site.get("/assets/app.js")
    assert response.status_code == 200
    assert "lanes" in response.text


def test_api_routes_win_even_for_a_page_load(site):
    assert site.get("/api/health", headers=PAGE).json() == {"status": "ok"}
    response = site.get("/api/boards", headers=PAGE)
    assert response.status_code == 401
    assert response.json() == {"detail": "Not logged in"}


def test_unknown_api_path_is_a_json_404_for_fetch(site):
    response = site.get("/api/no-such-thing", headers=FETCH)
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_writes_never_fall_back_to_the_app(site):
    response = site.post("/boards/7", headers=PAGE)
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/json"


def test_no_build_means_no_frontend_routes(tmp_path):
    app = FastAPI()
    app.include_router(api)
    serve_frontend(app, tmp_path / "missing")
    with TestClient(app) as client:
        assert client.get("/", headers=PAGE).status_code == 404
        assert client.get("/api/health").json() == {"status": "ok"}
