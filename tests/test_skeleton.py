"""Settings, models, store, error handling, wiring and health."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.body_limit import BodySizeLimitMiddleware
from app.config import Settings
from app.main import create_app
from app.models import (
    MAX_BODY_BYTES,
    MAX_CONTENT_LENGTH,
    MAX_TAG_LENGTH,
    MAX_TAGS,
    MAX_TITLE_LENGTH,
    Note,
    NoteCreate,
)
from app.store import NoteStore
from tests.conftest import AUTH_HEADERS


def test_settings_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NOTES_APP_NAME", raising=False)

    assert Settings().app_name == "Notes API"
    assert create_app().openapi()["info"]["title"] == "Notes API"


def test_settings_override_changes_title(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOTES_APP_NAME", "Team Notes")

    assert Settings().app_name == "Team Notes"
    with TestClient(create_app(), headers=AUTH_HEADERS) as client:
        assert client.get("/openapi.json").json()["info"]["title"] == "Team Notes"


def test_empty_app_name_variable_uses_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOTES_APP_NAME", "")

    assert create_app().title == "Notes API"


def test_explicit_settings_are_used() -> None:
    assert create_app(Settings(app_name="Given")).title == "Given"


def test_limits_match_the_interface() -> None:
    assert (MAX_TITLE_LENGTH, MAX_CONTENT_LENGTH) == (100, 10_000)
    assert (MAX_TAGS, MAX_TAG_LENGTH, MAX_BODY_BYTES) == (5, 50, 262_144)


def test_note_create_defaults() -> None:
    data = NoteCreate(titel="Shopping")

    assert data.inhalt == ""
    assert data.tags == []


def test_note_create_strips_title_before_checking_length() -> None:
    assert NoteCreate(titel="  a  ").titel == "a"
    assert len(NoteCreate(titel=f" {'a' * MAX_TITLE_LENGTH} ").titel) == MAX_TITLE_LENGTH


def test_note_create_accepts_values_at_the_limits() -> None:
    data = NoteCreate(
        titel="a" * MAX_TITLE_LENGTH,
        inhalt="b" * MAX_CONTENT_LENGTH,
        tags=["c" * MAX_TAG_LENGTH] * MAX_TAGS,
    )

    assert len(data.inhalt) == MAX_CONTENT_LENGTH
    assert len(data.tags) == MAX_TAGS


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"titel": ""},
        {"titel": "   "},
        {"titel": "a" * (MAX_TITLE_LENGTH + 1)},
        {"titel": "a", "inhalt": "b" * (MAX_CONTENT_LENGTH + 1)},
        {"titel": "a", "tags": ["c"] * (MAX_TAGS + 1)},
        {"titel": "a", "tags": ["c" * (MAX_TAG_LENGTH + 1)]},
    ],
)
def test_note_create_rejects_values_beyond_the_limits(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        NoteCreate.model_validate(fields)


def test_model_error_message_does_not_quote_the_value() -> None:
    value = "Erika Beispiel " * 10

    with pytest.raises(ValidationError) as error:
        NoteCreate(titel=value)

    assert "Erika" not in str(error.value)


def test_note_requires_timezone() -> None:
    with pytest.raises(ValidationError):
        Note(id=1, titel="a", inhalt="", tags=[], erstellt_am=datetime(2026, 1, 1))


def test_store_add_assigns_ids_and_utc_time(database_path: Path) -> None:
    store = NoteStore(str(database_path))
    before = datetime.now(UTC)

    first = store.add(NoteCreate(titel="first", inhalt="text", tags=["x"]))
    second = store.add(NoteCreate(titel="second"))

    assert (first.id, second.id) == (1, 2)
    assert (first.titel, first.inhalt, first.tags) == ("first", "text", ["x"])
    assert first.erstellt_am.utcoffset() == timedelta(0)
    assert before <= first.erstellt_am <= datetime.now(UTC)


def test_store_lists_in_creation_order_and_filters_by_exact_tag(database_path: Path) -> None:
    store = NoteStore(str(database_path))
    store.add(NoteCreate(titel="one", tags=["work"]))
    store.add(NoteCreate(titel="two", tags=["Work"]))
    store.add(NoteCreate(titel="three", tags=["home", "work"]))

    assert [note.titel for note in store.list()] == ["one", "two", "three"]
    assert [note.titel for note in store.list("work")] == ["one", "three"]
    assert store.list("wor") == []
    assert store.list("") == []


def test_store_get_and_delete(database_path: Path) -> None:
    store = NoteStore(str(database_path))
    note = store.add(NoteCreate(titel="gone soon"))

    assert store.get(note.id) == note
    assert store.delete(note.id) is True
    assert store.get(note.id) is None
    assert store.list() == []
    assert store.delete(note.id) is False
    assert store.get(99) is None


def test_store_never_reuses_ids(database_path: Path) -> None:
    store = NoteStore(str(database_path))
    store.delete(store.add(NoteCreate(titel="a")).id)

    assert store.add(NoteCreate(titel="b")).id == 2


def test_store_hands_out_copies(database_path: Path) -> None:
    store = NoteStore(str(database_path))
    data = NoteCreate(titel="a", tags=["x"])
    added = store.add(data)
    data.tags.append("from input")
    added.tags.append("from add")
    store.list()[0].tags.append("from list")
    fetched = store.get(added.id)
    assert fetched is not None
    fetched.tags.append("from get")

    stored = store.get(added.id)
    assert stored is not None
    assert stored.tags == ["x"]


def test_store_gives_unique_ids_to_concurrent_writers(database_path: Path) -> None:
    store = NoteStore(str(database_path))

    with ThreadPoolExecutor(max_workers=8) as pool:
        notes = list(pool.map(lambda _: store.add(NoteCreate(titel="n")), range(200)))

    assert sorted(note.id for note in notes) == list(range(1, 201))
    assert [note.id for note in store.list()] == list(range(1, 201))


def test_health(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_openapi_lists_all_note_routes(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]

    assert set(paths) == {"/health", "/notes", "/notes/{note_id}"}
    assert set(paths["/notes"]) >= {"get", "post"}
    assert set(paths["/notes/{note_id}"]) >= {"get", "delete"}
    assert "201" in paths["/notes"]["post"]["responses"]
    assert "204" in paths["/notes/{note_id}"]["delete"]["responses"]
    assert "tag" in [p["name"] for p in paths["/notes"]["get"]["parameters"]]


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/notes/", "/health/"])
def test_undeclared_paths_are_not_served(client: TestClient, path: str) -> None:
    assert client.get(path, follow_redirects=False).status_code == 404


def test_each_app_has_its_own_store() -> None:
    first, second = create_app(), create_app()

    assert isinstance(first.state.store, NoteStore)
    assert first.state.store is not second.state.store


def test_body_limit_middleware_is_added() -> None:
    middleware = [m for m in create_app().user_middleware if m.cls is BodySizeLimitMiddleware]

    assert [m.kwargs for m in middleware] == [{"max_bytes": MAX_BODY_BYTES}]


@pytest.mark.parametrize(
    "body",
    [
        {"titel": "Erika Beispiel " * 10},
        {"titel": "a", "inhalt": {"name": "Erika Beispiel"}},
        {"titel": "a", "tags": "Erika Beispiel"},
        {"titel": "a", "tags": ["Erika Beispiel " * 10]},
        ["Erika Beispiel"],
        "Erika Beispiel",
    ],
)
def test_validation_error_does_not_repeat_the_request(client: TestClient, body: Any) -> None:
    response = client.post("/notes", json=body)

    assert response.status_code == 422
    assert "Erika" not in response.text
    for error in response.json()["detail"]:
        assert set(error) == {"type", "loc", "msg"}


@pytest.mark.parametrize(
    "content",
    [b'{"titel": "Erika Beispiel"', b'{"titel": "Erika \\ud800"}'],
)
def test_unreadable_input_is_rejected_without_quoting_it(
    client: TestClient, content: bytes
) -> None:
    response = client.post("/notes", content=content, headers={"Content-Type": "application/json"})

    assert response.status_code == 422
    assert "Erika" not in response.text


def test_invalid_note_id_is_not_quoted(client: TestClient) -> None:
    response = client.get("/notes/erika")

    assert response.status_code == 422
    assert "erika" not in response.text
