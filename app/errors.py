"""Error responses that never repeat what the client sent."""

import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Answer 422 in FastAPI's shape, without the `input` and `ctx` entries.

    Both can carry the rejected value, which may be personal data.
    """
    detail = [
        {"type": error["type"], "loc": list(error["loc"]), "msg": error["msg"]}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": detail})


async def database_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    """Answer 500 without SQL, database path or the database's own message.

    Only the kind of error is logged, because the message can carry any of those.
    """
    logger.error("Database access failed: %s", type(exc).__name__)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})
