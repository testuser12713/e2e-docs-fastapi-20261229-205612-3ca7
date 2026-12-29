"""GET /notes: list notes."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.models import Note
from app.store import NoteStore, get_store

router = APIRouter()


@router.get("/notes")
def list_notes(
    store: Annotated[NoteStore, Depends(get_store)], tag: str | None = None
) -> list[Note]:
    """List the notes in creation order, optionally filtered by one tag."""
    raise HTTPException(status_code=501, detail="Listing notes is not implemented yet")
