from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.db import Base, engine
from app.routers import auth, boards, cards, lists


@asynccontextmanager
async def lifespan(app: FastAPI):
    # v1 has no migrations: create missing tables at startup (never alters existing ones).
    Base.metadata.create_all(engine)
    yield
    engine.dispose()


# Everything the server answers lives under /api, so the React app (Day 2) can own
# every other path without route collisions.
app = FastAPI(
    title="Trello Clone API",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)


@app.exception_handler(RequestValidationError)
async def validation_failed(request: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI's usual 422 body minus the echoed input, which may be a password."""
    errors = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


api = APIRouter(prefix="/api")
api.include_router(auth.router)
api.include_router(boards.router)
api.include_router(lists.router)
api.include_router(cards.router)


@api.get("/health", tags=["meta"])
def health():
    """Liveness only. Deliberately does not touch the database, so uptime pings
    do not keep Neon's free compute awake."""
    return {"status": "ok"}


app.include_router(api)


FRONTEND_DIST = Path(__file__).resolve().parents[1] / "dist"  # built by frontend/


def serve_frontend(app: FastAPI, directory: Path) -> None:
    """Serve the React build (``npm run build`` in frontend/) as low-priority routes:
    every API route matches first. A browser page load of an unknown path gets
    index.html, so client routes like /boards/3 survive a reload; a fetch() to an
    unknown /api path still gets a JSON 404. Skipped when there is no build (the
    test suite and API-only development), so the API never depends on Node."""
    if directory.is_dir():
        app.frontend("/", directory=directory)


serve_frontend(app, FRONTEND_DIST)
