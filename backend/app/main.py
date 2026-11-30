from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.db import Base, engine
from app.routers import boards, cards, lists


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

api = APIRouter(prefix="/api")
api.include_router(boards.router)
api.include_router(lists.router)
api.include_router(cards.router)


@api.get("/health", tags=["meta"])
def health():
    """Liveness only. Deliberately does not touch the database, so uptime pings
    do not keep Neon's free compute awake."""
    return {"status": "ok"}


app.include_router(api)
