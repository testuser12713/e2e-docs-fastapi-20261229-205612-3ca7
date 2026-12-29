"""Notes stored in an SQLite database through SQLAlchemy."""

import builtins
import json
import threading
from datetime import UTC, datetime
from typing import Any, ClassVar

from fastapi import Request
from sqlalchemy import (
    JSON,
    URL,
    create_engine,
    delete,
    event,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.models import Note, NoteCreate

# SQLite holds integers in 64 bits; binding a larger one raises OverflowError.
_MIN_INTEGER = -(2**63)
_MAX_INTEGER = 2**63 - 1


class _Base(DeclarativeBase):
    pass


class _NoteRow(_Base):
    __tablename__ = "notes"
    # AUTOINCREMENT keeps the id of a deleted note retired, also after a restart.
    __table_args__: ClassVar = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    titel: Mapped[str]
    inhalt: Mapped[str]
    tags: Mapped[list[str]] = mapped_column(JSON)
    # SQLite has no time zones: the column holds UTC without an offset.
    erstellt_am: Mapped[datetime]


def _to_note(row: _NoteRow) -> Note:
    return Note(
        id=row.id,
        titel=row.titel,
        inhalt=row.inhalt,
        tags=row.tags,
        erstellt_am=row.erstellt_am.replace(tzinfo=UTC),
    )


def _is_possible_id(note_id: int) -> bool:
    return _MIN_INTEGER <= note_id <= _MAX_INTEGER


def _has_tag(tags_json: str, tag: str) -> bool:
    return tag in json.loads(tags_json)


def _contains_ignoring_case(text: str, part: str) -> bool:
    return part.casefold() in text.casefold()


def _prepare_connection(dbapi_connection: Any, connection_record: object) -> None:
    # SQLite's own JSON functions cut a text off at a NUL character, so tags are compared here.
    dbapi_connection.create_function("has_tag", 2, _has_tag, deterministic=True)
    # SQLite's LIKE and lower() fold ASCII only, so the search folds case here.
    dbapi_connection.create_function(
        "contains_ignoring_case", 2, _contains_ignoring_case, deterministic=True
    )
    # Overwrite deleted and replaced content with zeros instead of leaving it in the file.
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA secure_delete=ON")
    cursor.close()


class NoteStore:
    """Keeps notes in the SQLite file at `database_path`.

    Missing tables are created on construction; existing data stays.
    """

    def __init__(self, database_path: str) -> None:
        # Parameters hold note content, so they must not show up in logs or error messages.
        self._engine = create_engine(
            URL.create("sqlite", database=database_path), echo=False, hide_parameters=True
        )
        event.listen(self._engine, "connect", _prepare_connection)
        self._session = sessionmaker(self._engine)
        # SQLite admits one writer at a time and gives up on a waiting one after a few
        # seconds, so the writers of this process queue here instead.
        self._write_lock = threading.Lock()
        _Base.metadata.create_all(self._engine)

    def close(self) -> None:
        """Close the pooled database connections."""
        self._engine.dispose()

    def add(self, data: NoteCreate) -> Note:
        """Store a new note under the next free id. Ids are never reused."""
        row = _NoteRow(
            titel=data.titel,
            inhalt=data.inhalt,
            tags=list(data.tags),
            erstellt_am=datetime.now(UTC).replace(tzinfo=None),
        )
        with self._write_lock, self._session.begin() as session:
            session.add(row)
            session.flush()
            return _to_note(row)

    # The method name hides the built-in `list` inside this class, hence `builtins.list`.
    def list(
        self,
        tag: str | None = None,
        limit: int | None = None,
        offset: int = 0,
        q: str | None = None,
    ) -> builtins.list[Note]:
        """Return the notes ordered by id, optionally only those carrying `tag`.

        `q` keeps the notes whose title or content contains it, ignoring case; every
        character stands for itself, and an empty `q` filters nothing.
        `offset` and `limit` apply after both filters; no `limit` returns all of them.
        """
        if offset > _MAX_INTEGER:
            return []
        query = select(_NoteRow).order_by(_NoteRow.id).offset(max(offset, 0))
        if tag is not None:
            query = query.where(func.has_tag(_NoteRow.tags, tag))
        if q:
            query = query.where(
                or_(
                    func.contains_ignoring_case(_NoteRow.titel, q),
                    func.contains_ignoring_case(_NoteRow.inhalt, q),
                )
            )
        if limit is not None:
            query = query.limit(min(max(limit, 0), _MAX_INTEGER))
        with self._session() as session:
            return [_to_note(row) for row in session.scalars(query)]

    def get(self, note_id: int) -> Note | None:
        """Return the note with this id, or None if there is none."""
        if not _is_possible_id(note_id):
            return None
        with self._session() as session:
            row = session.get(_NoteRow, note_id)
            return None if row is None else _to_note(row)

    def update(self, note_id: int, data: NoteCreate) -> Note | None:
        """Replace title, content and tags; id and creation time stay.

        Return None if there is no note with this id.
        """
        if not _is_possible_id(note_id):
            return None
        statement = (
            update(_NoteRow)
            .where(_NoteRow.id == note_id)
            .values(titel=data.titel, inhalt=data.inhalt, tags=list(data.tags))
            .returning(_NoteRow)
        )
        with self._write_lock, self._session.begin() as session:
            row = session.scalars(statement).one_or_none()
            return None if row is None else _to_note(row)

    def delete(self, note_id: int) -> bool:
        """Remove the note with this id. Return False if there is none."""
        if not _is_possible_id(note_id):
            return False
        statement = delete(_NoteRow).where(_NoteRow.id == note_id).returning(_NoteRow.id)
        with self._write_lock, self._session.begin() as session:
            return session.scalars(statement).one_or_none() is not None


def get_store(request: Request) -> NoteStore:
    """FastAPI dependency: the store of the application serving this request."""
    return request.app.state.store
