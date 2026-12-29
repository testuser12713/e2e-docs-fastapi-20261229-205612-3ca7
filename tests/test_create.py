"""POST /notes: creating notes, the field limits and rejected requests."""

from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.models import MAX_CONTENT_LENGTH, MAX_TAG_LENGTH, MAX_TAGS, MAX_TITLE_LENGTH
from app.store import NoteStore

# Invented marker that must not show up in any error response.
MARKER = "Erika Beispiel"


def stored(client: TestClient) -> NoteStore:
    return client.app.state.store


def filled(length: int) -> str:
    """A text of exactly `length` characters that starts with the marker."""
    return (MARKER * (length // len(MARKER) + 1))[:length]


def test_create_returns_the_stored_note(client: TestClient) -> None:
    body = {"titel": "  Einkauf  ", "inhalt": "Milch und Brot", "tags": ["privat", "heute"]}

    response = client.post("/notes", json=body)

    assert response.status_code == 201
    note = response.json()
    assert set(note) == {"id", "titel", "inhalt", "tags", "erstellt_am"}
    assert (note["id"], note["titel"]) == (1, "Einkauf")
    assert (note["inhalt"], note["tags"]) == ("Milch und Brot", ["privat", "heute"])
    assert datetime.fromisoformat(note["erstellt_am"]).utcoffset() == timedelta(0)
    [saved] = stored(client).list()
    assert saved.model_dump(mode="json") == note


def test_create_with_only_a_title_uses_defaults_and_counts_ids(client: TestClient) -> None:
    first = client.post("/notes", json={"titel": "erste"})
    second = client.post("/notes", json={"titel": "zweite"})

    assert (first.status_code, second.status_code) == (201, 201)
    assert (first.json()["inhalt"], first.json()["tags"]) == ("", [])
    assert (first.json()["id"], second.json()["id"]) == (1, 2)


@pytest.mark.parametrize(
    "body",
    [
        {"titel": "a"},
        {"titel": "a" * MAX_TITLE_LENGTH},
        {"titel": "a", "inhalt": ""},
        {"titel": "a", "inhalt": "b" * MAX_CONTENT_LENGTH},
        {"titel": "a", "tags": []},
        {"titel": "a", "tags": ["c"] * MAX_TAGS},
        {"titel": "a", "tags": [""]},
        {"titel": "a", "tags": ["c" * MAX_TAG_LENGTH]},
    ],
)
def test_create_accepts_values_within_the_limits(client: TestClient, body: dict[str, Any]) -> None:
    response = client.post("/notes", json=body)

    assert response.status_code == 201
    note = response.json()
    assert {key: note[key] for key in body} == body
    assert len(stored(client).list()) == 1


@pytest.mark.parametrize(
    ("body", "location"),
    [
        ({"inhalt": MARKER}, ["body", "titel"]),
        ({"titel": "", "inhalt": MARKER}, ["body", "titel"]),
        ({"titel": "   ", "inhalt": MARKER}, ["body", "titel"]),
        ({"titel": None, "inhalt": MARKER}, ["body", "titel"]),
        ({"titel": filled(MAX_TITLE_LENGTH + 1)}, ["body", "titel"]),
        ({"titel": "a", "inhalt": filled(MAX_CONTENT_LENGTH + 1)}, ["body", "inhalt"]),
        ({"titel": "a", "tags": [MARKER] * (MAX_TAGS + 1)}, ["body", "tags"]),
        ({"titel": "a", "tags": ["ok", filled(MAX_TAG_LENGTH + 1)]}, ["body", "tags", 1]),
    ],
)
def test_create_rejects_invalid_values_without_storing_or_echoing_them(
    client: TestClient, body: dict[str, Any], location: list[str | int]
) -> None:
    response = client.post("/notes", json=body)

    assert response.status_code == 422
    assert MARKER not in response.text
    [error] = response.json()["detail"]
    assert set(error) == {"type", "loc", "msg"}
    assert error["loc"] == location
    assert stored(client).list() == []


def test_rejected_request_uses_up_no_id(client: TestClient) -> None:
    assert client.post("/notes", json={"titel": ""}).status_code == 422

    assert client.post("/notes", json={"titel": "a"}).json()["id"] == 1
