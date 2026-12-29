"""Application factory and the module-level `app` that uvicorn starts."""

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from app.body_limit import BodySizeLimitMiddleware
from app.config import Settings
from app.errors import validation_error_handler
from app.models import MAX_BODY_BYTES
from app.routes import create, list_notes, note_by_id
from app.store import NoteStore


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build an application with its own, empty note store."""
    if settings is None:
        settings = Settings()

    # The interactive documentation pages load scripts from third-party hosts, so they
    # stay off; /openapi.json describes the API. A trailing slash is a different path.
    app = FastAPI(title=settings.app_name, docs_url=None, redoc_url=None, redirect_slashes=False)
    app.state.settings = settings
    app.state.store = NoteStore()
    app.exception_handler(RequestValidationError)(validation_error_handler)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=MAX_BODY_BYTES)

    app.include_router(create.router)
    app.include_router(list_notes.router)
    app.include_router(note_by_id.router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
