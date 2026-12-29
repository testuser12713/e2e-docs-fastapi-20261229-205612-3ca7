"""GET and DELETE /notes/{note_id}."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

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
