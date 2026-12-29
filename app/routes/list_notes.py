"""GET /notes: list notes."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.models import Note
from app.store import NoteStore, get_store

router = APIRouter()


@router.get("/notes")
def list_notes(
    store: Annotated[NoteStore, Depends(get_store)], tag: str | None = None
) -> list[Note]:
    """List the notes in creation order, optionally filtered by one tag."""
    return store.list(tag)
