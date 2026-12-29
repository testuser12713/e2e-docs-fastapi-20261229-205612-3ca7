"""GET and DELETE /notes/{note_id}: read or delete a single note."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from app.models import Note
from app.store import NoteStore, get_store

router = APIRouter()

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Note not found"}}


@router.get("/notes/{note_id}", responses=NOT_FOUND)
def read_note(note_id: int, store: Annotated[NoteStore, Depends(get_store)]) -> Note:
    """Return one note."""
    note = store.get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found")
    return note


@router.delete("/notes/{note_id}", status_code=204, responses=NOT_FOUND)
def delete_note(note_id: int, store: Annotated[NoteStore, Depends(get_store)]) -> None:
    """Delete one note."""
    if not store.delete(note_id):
        raise HTTPException(status_code=404, detail="Note not found")
