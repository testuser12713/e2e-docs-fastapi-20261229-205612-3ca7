"""Application factory and the module-level `app` that uvicorn starts."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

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


def _without_query(value: Any) -> Any:
    """Remove the query string from a request target or an ASGI scope."""
    if isinstance(value, str) and value.startswith("/"):
        return value.partition("?")[0]
    if isinstance(value, dict) and "query_string" in value:
        return {**value, "query_string": b""}
    return value


def _hide_query(record: logging.LogRecord) -> bool:
    if isinstance(record.args, tuple):
        record.args = tuple(_without_query(value) for value in record.args)
    return True


def _drop_debug(record: logging.LogRecord) -> bool:
    return record.levelno > logging.DEBUG


# A query string can hold personal data such as the search text. uvicorn writes it to the
# access log, to the line about a WebSocket request and, at trace level, with the whole
# scope. Filters stay in place when uvicorn or a --log-config file sets up logging again.
for _name in ("uvicorn.access", "uvicorn.error", "uvicorn.asgi"):
    logging.getLogger(_name).addFilter(_hide_query)
# At debug level SQLAlchemy logs every row it reads, with title and content.
logging.getLogger("sqlalchemy.engine.Engine").addFilter(_drop_debug)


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
