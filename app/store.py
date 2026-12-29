"""Thread-safe in-memory storage for notes."""

import builtins
import threading
from datetime import UTC, datetime

from fastapi import Request

from app.models import Note, NoteCreate


class NoteStore:
    """Keeps notes in memory; everything is lost when the process ends.

    Callers always receive copies, so changing a returned note leaves the stored one as it is.
    """

    def __init__(self) -> None:
        self._notes: dict[int, Note] = {}
        self._next_id = 1
        self._lock = threading.Lock()

    def add(self, data: NoteCreate) -> Note:
        """Store a new note under the next free id. Ids are never reused."""
        with self._lock:
            note = Note(
                id=self._next_id,
                titel=data.titel,
                inhalt=data.inhalt,
                tags=list(data.tags),
                erstellt_am=datetime.now(UTC),
            )
            self._notes[note.id] = note
            self._next_id += 1
            return note.model_copy(deep=True)

    # The method name hides the built-in `list` inside this class, hence `builtins.list`.
    def list(self, tag: str | None = None) -> builtins.list[Note]:
        """Return the notes in creation order, optionally only those carrying `tag`."""
        with self._lock:
            return [
                note.model_copy(deep=True)
                for note in self._notes.values()
                if tag is None or tag in note.tags
            ]

    def get(self, note_id: int) -> Note | None:
        """Return the note with this id, or None if there is none."""
        with self._lock:
            note = self._notes.get(note_id)
            return None if note is None else note.model_copy(deep=True)

    def delete(self, note_id: int) -> bool:
        """Remove the note with this id. Return False if there is none."""
        with self._lock:
            return self._notes.pop(note_id, None) is not None


def get_store(request: Request) -> NoteStore:
    """FastAPI dependency: the store of the application serving this request."""
    return request.app.state.store
