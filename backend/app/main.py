from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from app.db import Base, engine
from app.ratelimit import limiter, too_many_requests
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
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, too_many_requests)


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
