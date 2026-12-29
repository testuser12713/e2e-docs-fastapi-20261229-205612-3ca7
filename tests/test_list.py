"""GET /notes: listing notes, creation order and the tag filter."""

from typing import Any

import pytest
from fastapi.testclient import TestClient


def create(client: TestClient, titel: str, tags: list[str] | None = None) -> dict[str, Any]:
    response = client.post("/notes", json={"titel": titel, "tags": tags or []})
    assert response.status_code == 201
    return response.json()


def listed_titles(client: TestClient, tag: str) -> list[str]:
    response = client.get("/notes", params={"tag": tag})
    assert response.status_code == 200
    return [note["titel"] for note in response.json()]


def test_list_is_empty_without_notes(client: TestClient) -> None:
    response = client.get("/notes")

    assert response.status_code == 200
    assert response.json() == []


def test_list_returns_all_notes_in_creation_order(client: TestClient) -> None:
    created = [create(client, "c", ["x"]), create(client, "a"), create(client, "b", ["y"])]

    response = client.get("/notes")

    assert response.status_code == 200
    assert response.json() == created


@pytest.mark.parametrize(
    ("tag", "titles"),
    [
        ("work", ["first", "fourth"]),
        ("Work", ["second"]),
        ("workshop", ["third"]),
    ],
)
def test_tag_filter_matches_the_whole_tag_case_sensitively(
    client: TestClient, tag: str, titles: list[str]
) -> None:
    create(client, "first", ["work"])
    create(client, "second", ["Work"])
    create(client, "third", ["workshop"])
    create(client, "fourth", ["home", "work"])

    assert listed_titles(client, tag) == titles


@pytest.mark.parametrize("tag", ["missing", "wor", " work", ""])
def test_tag_without_matches_gives_an_empty_list(client: TestClient, tag: str) -> None:
    create(client, "first", ["work"])
    create(client, "untagged")

    assert listed_titles(client, tag) == []
