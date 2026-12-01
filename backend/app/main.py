from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.db import Base, engine
from app.routers import ai, auth, boards, cards, lists


@asynccontextmanager
async def lifespan(app: FastAPI):
    # No migrations yet: create any missing tables on startup.
    Base.metadata.create_all(engine)
    yield
    engine.dispose()


# All API routes live under /api; every other path belongs to the React app.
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
api.include_router(ai.router)


@api.get("/health", tags=["meta"])
def health():
    """Doesn't touch the database, so health checks don't keep Neon awake."""
    return {"status": "ok"}


app.include_router(api)


FRONTEND_DIST = Path(__file__).resolve().parents[1] / "dist"  # `npm run build` output


def serve_frontend(app: FastAPI, directory: Path) -> None:
    """Serve the React build. API routes always match first; any other page loads
    index.html, so /boards/3 works after a refresh. Skipped if there is no build."""
    if directory.is_dir():
        app.frontend("/", directory=directory)


serve_frontend(app, FRONTEND_DIST)
