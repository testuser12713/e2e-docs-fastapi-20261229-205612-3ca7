"""GET /notes: list notes."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.models import Note
from app.store import NoteStore, get_store

router = APIRouter()


@router.get("/notes")
def list_notes(
    store: Annotated[NoteStore, Depends(get_store)],
    tag: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> list[Note]:
    """List one page of the notes in creation order, optionally filtered.

    `tag` keeps the notes carrying this tag, `q` those whose title or content contains it.
    """
    return store.list(tag, limit=limit, offset=offset, q=q)
