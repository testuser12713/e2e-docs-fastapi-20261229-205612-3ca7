"""Notes persisted in SQLite: restarts, deletion, hostile input and database failures."""

import logging
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import NoteCreate
from app.store import NoteStore
from tests.conftest import AUTH_HEADERS

HUGE = 10**30
SERVER_ERROR = {"detail": "Internal server error"}


def database_bytes(path: Path) -> bytes:
    """Everything in the database file and the files SQLite keeps beside it."""
    return b"".join(file.read_bytes() for file in path.parent.glob(f"{path.name}*"))


def test_database_path_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NOTES_DATABASE_PATH")
    assert Settings().database_path == "notes.db"

    monkeypatch.setenv("NOTES_DATABASE_PATH", "elsewhere.db")
    assert Settings().database_path == "elsewhere.db"


def test_app_uses_the_configured_file(database_path: Path) -> None:
    assert not database_path.exists()

    create_app()

    assert database_path.exists()


def test_note_survives_a_restart(database_path: Path) -> None:
    body = {"titel": "Einkauf", "inhalt": "Milch\nund Brot ü", "tags": ["b", "a"]}
    with TestClient(create_app(), headers=AUTH_HEADERS) as client:
        created = client.post("/notes", json=body).json()

    with TestClient(create_app(), headers=AUTH_HEADERS) as client:
        assert client.get(f"/notes/{created['id']}").json() == created
        assert client.get("/notes").json() == [created]


def test_newest_id_is_not_reused_after_a_restart() -> None:
    with TestClient(create_app(), headers=AUTH_HEADERS) as client:
        client.post("/notes", json={"titel": "bleibt"})
        newest = client.post("/notes", json={"titel": "weg"}).json()["id"]
        assert client.delete(f"/notes/{newest}").status_code == 204

    with TestClient(create_app(), headers=AUTH_HEADERS) as client:
        assert client.post("/notes", json={"titel": "neu"}).json()["id"] > newest


def test_creation_time_is_utc_and_unchanged_after_reopening(database_path: Path) -> None:
    added = NoteStore(str(database_path)).add(NoteCreate(titel="a"))

    loaded = NoteStore(str(database_path)).get(added.id)

    assert loaded is not None
    assert loaded.erstellt_am == added.erstellt_am
    assert loaded.erstellt_am.utcoffset() == timedelta(0)


@pytest.mark.parametrize("length", [100, 10_000])
def test_delete_removes_the_content_from_the_file(database_path: Path, length: int) -> None:
    marker = "Zyxomarker"
    with TestClient(create_app(), headers=AUTH_HEADERS) as client:
        body = {"titel": marker, "inhalt": (marker * length)[:length], "tags": [marker]}
        note_id = client.post("/notes", json=body).json()["id"]
        assert marker.encode() in database_bytes(database_path)

        client.delete(f"/notes/{note_id}")

    assert marker.encode() not in database_bytes(database_path)


def test_update_replaces_the_fields_and_keeps_id_and_time(database_path: Path) -> None:
    store = NoteStore(str(database_path))
    old = store.add(NoteCreate(titel="Zyxomarker", inhalt="Zyxomarker " * 900, tags=["x"]))

    updated = store.update(old.id, NoteCreate(titel="neu"))
    store.close()

    assert updated is not None
    assert (updated.id, updated.erstellt_am) == (old.id, old.erstellt_am)
    assert (updated.titel, updated.inhalt, updated.tags) == ("neu", "", [])
    assert NoteStore(str(database_path)).get(old.id) == updated
    assert b"Zyxomarker" not in database_bytes(database_path)


def test_update_of_unknown_or_deleted_id_returns_none(database_path: Path) -> None:
    store = NoteStore(str(database_path))
    note = store.add(NoteCreate(titel="a"))
    store.delete(note.id)

    for note_id in (note.id, 99, HUGE, -HUGE):
        assert store.update(note_id, NoteCreate(titel="b")) is None
    assert store.list() == []


def test_list_applies_offset_and_limit_after_the_tag_filter(database_path: Path) -> None:
    store = NoteStore(str(database_path))
    for number in range(6):
        store.add(NoteCreate(titel=str(number), tags=["even" if number % 2 == 0 else "odd"]))

    def titles(**arguments: object) -> list[str]:
        return [note.titel for note in store.list(**arguments)]

    assert titles() == ["0", "1", "2", "3", "4", "5"]
    assert titles(limit=2) == ["0", "1"]
    assert titles(offset=4) == ["4", "5"]
    assert titles(tag="even", limit=1, offset=1) == ["2"]
    assert titles(limit=HUGE) == titles()
    assert titles(offset=HUGE) == []
    assert titles(offset=2**63 - 1) == []


def test_tag_filter_compares_whole_tags_with_special_characters(database_path: Path) -> None:
    tags = ['say "hi"', "back\\slash", "Ärger", "a,b", "%", "nul\x00end"]
    store = NoteStore(str(database_path))
    store.add(NoteCreate(titel="special", tags=tags[:5]))
    store.add(NoteCreate(titel="nul", tags=tags[5:]))

    for tag in tags:
        assert len(store.list(tag)) == 1, tag
    for tag in ("a", "nul", "_", "ärger"):
        assert store.list(tag) == [], tag


def test_sql_metacharacters_are_stored_verbatim() -> None:
    hostile = "'; DROP TABLE notes;--"
    with TestClient(create_app(), headers=AUTH_HEADERS) as client:
        kept = client.post("/notes", json={"titel": "bleibt"}).json()
        body = {"titel": hostile, "inhalt": hostile, "tags": [hostile]}
        created = client.post("/notes", json=body).json()

        assert {key: created[key] for key in body} == body
        assert client.get("/notes").json() == [kept, created]
        assert client.get("/notes", params={"tag": hostile}).json() == [created]


@pytest.mark.parametrize("method", ["GET", "DELETE"])
@pytest.mark.parametrize("note_id", [HUGE, -HUGE, 2**63])
def test_huge_ids_are_not_found(client: TestClient, method: str, note_id: int) -> None:
    response = client.request(method, f"/notes/{note_id}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Note not found"}


@pytest.mark.parametrize("damage", ["table dropped", "file overwritten"])
@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/notes"), ("GET", "/notes"), ("GET", "/notes/1"), ("DELETE", "/notes/1")],
)
def test_database_failure_leaks_nothing(
    database_path: Path, caplog: pytest.LogCaptureFixture, damage: str, method: str, path: str
) -> None:
    app = create_app()
    app.state.store.close()
    if damage == "table dropped":
        connection = sqlite3.connect(database_path)
        connection.execute("DROP TABLE notes")
        connection.close()
    else:
        database_path.write_bytes(b"not a database " * 100)
    body = {"titel": "Erika Beispiel"} if method == "POST" else None

    with caplog.at_level(logging.DEBUG), TestClient(app, headers=AUTH_HEADERS) as client:
        response = client.request(method, path, json=body)

    assert response.status_code == 500
    assert response.json() == SERVER_ERROR
    for secret in ("Erika", "SELECT", "INSERT", "DELETE FROM", "no such table", str(database_path)):
        assert secret not in caplog.text
