"""POST /notes: create a note."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.models import Note, NoteCreate
from app.store import NoteStore, get_store

router = APIRouter()


@router.post(
    "/notes",
    status_code=201,
    responses={413: {"description": "Request body too large"}},
)
def create_note(data: NoteCreate, store: Annotated[NoteStore, Depends(get_store)]) -> Note:
    """Create a note from the request body."""
    raise HTTPException(status_code=501, detail="Creating notes is not implemented yet")
