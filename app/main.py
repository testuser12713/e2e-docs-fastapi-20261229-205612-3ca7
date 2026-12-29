"""Application factory and the module-level `app` that uvicorn starts."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.auth import ApiKeyMiddleware
from app.body_limit import BodySizeLimitMiddleware
from app.config import Settings
from app.errors import database_error_handler, validation_error_handler
from app.models import MAX_BODY_BYTES
from app.routes import create, list_notes, note_by_id
from app.store import NoteStore


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build an application on the note database named in the settings."""
    if settings is None:
        settings = Settings()

    store = NoteStore(settings.database_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        store.close()

    # The interactive documentation pages load scripts from third-party hosts, so they
    # stay off; /openapi.json describes the API. A trailing slash is a different path.
    app = FastAPI(
        title=settings.app_name,
        docs_url=None,
        redoc_url=None,
        redirect_slashes=False,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.store = store
    app.exception_handler(RequestValidationError)(validation_error_handler)
    app.exception_handler(SQLAlchemyError)(database_error_handler)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=MAX_BODY_BYTES)
    # Added last, so it runs first: without the key no body is read, whatever its size.
    app.add_middleware(
        ApiKeyMiddleware,
        api_key=settings.api_key,
        routes=[*create.router.routes, *note_by_id.router.routes],
    )

    app.include_router(create.router)
    app.include_router(list_notes.router)
    app.include_router(note_by_id.router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
