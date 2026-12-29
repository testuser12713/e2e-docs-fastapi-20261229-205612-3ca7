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


def create_numbered(client: TestClient, count: int, tags: list[str] | None = None) -> list[str]:
    titles = [f"note {number}" for number in range(count)]
    for title in titles:
        create(client, title, tags)
    return titles


def page_titles(client: TestClient, **params: str | int) -> list[str]:
    response = client.get("/notes", params=params)
    assert response.status_code == 200
    return [note["titel"] for note in response.json()]


def test_default_page_holds_the_first_twenty_notes(client: TestClient) -> None:
    titles = create_numbered(client, 25)

    assert page_titles(client) == titles[:20]
    assert page_titles(client, offset=20) == titles[20:]


def test_limit_and_offset_select_slices_in_stable_order(client: TestClient) -> None:
    titles = create_numbered(client, 7)

    pages = [page_titles(client, limit=3, offset=offset) for offset in (0, 3, 6)]

    assert pages == [titles[:3], titles[3:6], titles[6:]]
    assert page_titles(client, limit=3, offset=3) == titles[3:6]
    assert page_titles(client, limit=1) == titles[:1]
    assert page_titles(client, limit=100) == titles


def test_limit_and_offset_apply_after_the_tag_filter(client: TestClient) -> None:
    for number in range(4):
        create(client, f"work {number}", ["work"])
        create(client, f"home {number}", ["home"])

    assert page_titles(client, tag="work", limit=2, offset=1) == ["work 1", "work 2"]


@pytest.mark.parametrize(
    ("name", "value"),
    [("limit", 0), ("limit", 101), ("offset", -1), ("offset", -(10**30))],
)
def test_out_of_range_page_parameters_are_rejected(
    client: TestClient, name: str, value: int
) -> None:
    response = client.get("/notes", params={name: value})

    assert response.status_code == 422
    errors = response.json()["detail"]
    assert [error["loc"] for error in errors] == [["query", name]]
    assert set(errors[0]) == {"type", "loc", "msg"}


@pytest.mark.parametrize("offset", [25, 2**63 - 1, 2**63, 10**30])
def test_offset_beyond_the_data_gives_an_empty_list(client: TestClient, offset: int) -> None:
    create(client, "only")

    assert page_titles(client, offset=offset) == []
