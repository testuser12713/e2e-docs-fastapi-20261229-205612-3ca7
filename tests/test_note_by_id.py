"""GET, PUT and DELETE /notes/{note_id}."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import AUTH_HEADERS

NOT_FOUND = {"detail": "Note not found"}


def _create(client: TestClient, titel: str) -> dict[str, Any]:
    response = client.post("/notes", json={"titel": titel, "inhalt": "Text", "tags": ["a"]})
    assert response.status_code == 201
    return response.json()


def test_read_returns_the_created_note(client: TestClient) -> None:
    first = _create(client, "Erste")
    second = _create(client, "Zweite")

    for note in (first, second):
        response = client.get(f"/notes/{note['id']}")

        assert response.status_code == 200
        assert response.json() == note


@pytest.mark.parametrize("method", ["GET", "DELETE"])
def test_unknown_id_is_not_found(client: TestClient, method: str) -> None:
    _create(client, "Vorhanden")

    response = client.request(method, "/notes/999")

    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_delete_removes_only_that_note(client: TestClient) -> None:
    doomed = _create(client, "Weg")
    kept = _create(client, "Bleibt")

    response = client.delete(f"/notes/{doomed['id']}")

    assert response.status_code == 204
    assert response.content == b""
    for method in ("GET", "DELETE"):
        again = client.request(method, f"/notes/{doomed['id']}")
        assert again.status_code == 404
        assert again.json() == NOT_FOUND
    assert client.get(f"/notes/{kept['id']}").json() == kept


def test_deleted_id_is_not_reused(client: TestClient) -> None:
    deleted = _create(client, "Weg")
    assert client.delete(f"/notes/{deleted['id']}").status_code == 204

    created = _create(client, "Neu")

    assert created["id"] > deleted["id"]
    assert client.get(f"/notes/{deleted['id']}").status_code == 404


@pytest.mark.parametrize("method", ["GET", "DELETE"])
def test_invalid_id_is_rejected_without_quoting_it(client: TestClient, method: str) -> None:
    response = client.request(method, "/notes/keine-zahl")

    assert response.status_code == 422
    assert "keine-zahl" not in response.text


def test_put_replaces_the_note_and_survives_a_restart() -> None:
    body = {"titel": "Neu", "inhalt": "Anderer Text", "tags": ["b", "c"]}
    with TestClient(create_app(), headers=AUTH_HEADERS) as client:
        created = _create(client, "Alt")
        other = _create(client, "Andere")

        response = client.put(f"/notes/{created['id']}", json=body)

        expected = {**body, "id": created["id"], "erstellt_am": created["erstellt_am"]}
        assert response.status_code == 200
        assert response.json() == expected

    with TestClient(create_app(), headers=AUTH_HEADERS) as client:
        assert client.get(f"/notes/{created['id']}").json() == expected
        assert client.get("/notes").json() == [expected, other]


def test_put_resets_omitted_fields_to_their_defaults(client: TestClient) -> None:
    created = _create(client, "Alt")

    response = client.put(f"/notes/{created['id']}", json={"titel": "Nur Titel"})

    assert response.status_code == 200
    assert (response.json()["inhalt"], response.json()["tags"]) == ("", [])


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"{}",
        b'{"titel": "   "}',
        b'{"titel": "' + b"a" * 101 + b'"}',
        b'{"titel": "a", "inhalt": "' + b"b" * 10_001 + b'"}',
        b'{"titel": "a", "tags": ["1", "2", "3", "4", "5", "6"]}',
        b'{"titel": "a", "tags": ["' + b"c" * 51 + b'"]}',
        b'{"titel": "Erika Beispiel"',
        b'["Erika Beispiel"]',
    ],
)
def test_put_rejects_an_invalid_body_like_post(client: TestClient, content: bytes) -> None:
    created = _create(client, "Bleibt")
    headers = {"content-type": "application/json"}

    posted = client.post("/notes", content=content, headers=headers)
    response = client.put(f"/notes/{created['id']}", content=content, headers=headers)

    assert response.status_code == posted.status_code == 422
    assert response.json() == posted.json()
    assert client.get("/notes").json() == [created]


@pytest.mark.parametrize("note_id", [999, 10**30, -(10**30), 2**63])
def test_put_unknown_id_is_not_found(client: TestClient, note_id: int) -> None:
    created = _create(client, "Vorhanden")

    response = client.put(f"/notes/{note_id}", json={"titel": "Neu"})

    assert response.status_code == 404
    assert response.json() == NOT_FOUND
    assert client.get("/notes").json() == [created]


def test_put_deleted_id_is_not_found_and_does_not_revive_it(client: TestClient) -> None:
    deleted = _create(client, "Weg")
    assert client.delete(f"/notes/{deleted['id']}").status_code == 204

    response = client.put(f"/notes/{deleted['id']}", json={"titel": "Neu"})

    assert response.status_code == 404
    assert response.json() == NOT_FOUND
    assert client.get("/notes").json() == []


def test_put_stores_sql_metacharacters_verbatim(client: TestClient) -> None:
    hostile = "'; DROP TABLE notes;--"
    target = _create(client, "Ziel")
    other = _create(client, "Andere")
    body = {"titel": hostile, "inhalt": hostile, "tags": [hostile]}

    response = client.put(f"/notes/{target['id']}", json=body)

    assert response.status_code == 200
    assert {key: response.json()[key] for key in body} == body
    assert client.get("/notes").json() == [response.json(), other]


@pytest.mark.parametrize("length", [100, 10_000])
def test_put_removes_the_old_content_from_the_files(database_path: Path, length: int) -> None:
    marker = "Zyxomarker"

    def stored_bytes() -> bytes:
        files = database_path.parent.glob(f"{database_path.name}*")
        return b"".join(file.read_bytes() for file in files)

    with TestClient(create_app(), headers=AUTH_HEADERS) as client:
        body = {"titel": marker, "inhalt": (marker * length)[:length], "tags": [marker]}
        note_id = client.post("/notes", json=body).json()["id"]
        _create(client, "Nachbar")
        assert marker.encode() in stored_bytes()

        assert client.put(f"/notes/{note_id}", json={"titel": "neu"}).status_code == 200

    assert marker.encode() not in stored_bytes()
