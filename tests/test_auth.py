"""The API key protects the write endpoints and nothing else."""

import asyncio
import logging
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.types import Message, Scope

from app.config import Settings
from app.main import create_app
from app.models import MAX_BODY_BYTES
from tests.conftest import API_KEY

UNAUTHORIZED = {"detail": "Invalid or missing API key"}
VALID = {"X-API-Key": API_KEY}
NOTE = {"titel": "neu"}

WRITES = [("POST", "/notes"), ("PUT", "/notes/1"), ("DELETE", "/notes/1")]

REFUSED: list[dict[str, str | bytes]] = [
    {},
    {"X-API-Key": ""},
    {"X-API-Key": "wrong"},
    {"X-API-Key": API_KEY[:-1]},
    {"X-API-Key": f"{API_KEY}x"},
    {"X-API-Key": API_KEY.upper()},
    {"X-API-Key": "schlüssel".encode()},
    {"X-API-Key": "schlüssel".encode("latin-1")},
    {"X-API-Key": b"\xff\xfe"},
]


@pytest.fixture
def anonymous() -> Iterator[TestClient]:
    """A client without a key, on an application that holds one note with the id 1."""
    with TestClient(create_app()) as client:
        assert client.post("/notes", json={"titel": "bleibt"}, headers=VALID).status_code == 201
        yield client


def stored(client: TestClient) -> list[dict[str, Any]]:
    return client.get("/notes").json()


@pytest.mark.parametrize("headers", REFUSED)
@pytest.mark.parametrize(("method", "path"), WRITES)
def test_write_without_the_right_key_is_refused_and_changes_nothing(
    anonymous: TestClient, method: str, path: str, headers: dict[str, str]
) -> None:
    before = stored(anonymous)
    body = None if method == "DELETE" else NOTE

    response = anonymous.request(method, path, json=body, headers=headers)

    assert response.status_code == 401
    assert response.json() == UNAUTHORIZED
    assert stored(anonymous) == before


def test_write_with_the_key_works(anonymous: TestClient) -> None:
    created = anonymous.post("/notes", json=NOTE, headers=VALID)
    assert created.status_code == 201
    path = f"/notes/{created.json()['id']}"

    replaced = anonymous.put(path, json={"titel": "anders"}, headers=VALID)
    assert replaced.status_code == 200
    assert replaced.json()["titel"] == "anders"

    assert anonymous.delete(path, headers=VALID).status_code == 204
    assert [note["titel"] for note in stored(anonymous)] == ["bleibt"]


@pytest.mark.parametrize(
    "content",
    [b'{"titel": ', b"{}", b"\xff", b"", b" " * (MAX_BODY_BYTES + 1)],
    ids=["malformed", "missing title", "not utf-8", "empty", "oversized"],
)
@pytest.mark.parametrize(("method", "path"), WRITES[:2])
def test_key_is_checked_before_the_body(
    anonymous: TestClient, method: str, path: str, content: bytes
) -> None:
    before = stored(anonymous)

    response = anonymous.request(
        method, path, content=content, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 401
    assert response.json() == UNAUTHORIZED
    assert stored(anonymous) == before


@pytest.mark.parametrize("note_id", ["99", "abc"])
@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_key_is_checked_before_the_id(anonymous: TestClient, method: str, note_id: str) -> None:
    response = anonymous.request(method, f"/notes/{note_id}", json=NOTE)

    assert response.status_code == 401
    assert response.json() == UNAUTHORIZED


@pytest.mark.parametrize(("method", "path"), WRITES)
def test_key_is_checked_behind_a_root_path(method: str, path: str) -> None:
    with TestClient(create_app(), root_path="/api") as client:
        response = client.request(method, f"/api{path}", json=NOTE)

        assert response.status_code == 401
        assert stored(client) == []


@pytest.mark.parametrize(("method", "path"), WRITES)
def test_refused_request_is_answered_without_reading_the_body(method: str, path: str) -> None:
    app = create_app()
    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }
    sent: list[Message] = []

    async def receive() -> Message:
        raise AssertionError("the body of a refused request must not be read")

    async def send(message: Message) -> None:
        sent.append(message)

    asyncio.run(app(scope, receive, send))

    assert sent[0]["status"] == 401


@pytest.mark.parametrize("path", ["/notes", "/notes/1", "/health", "/openapi.json"])
def test_reading_needs_no_key(anonymous: TestClient, path: str) -> None:
    assert anonymous.get(path).status_code == 200


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [("POST", "/health", 405), ("PATCH", "/notes", 405), ("POST", "/notes/", 404)],
)
def test_requests_that_are_no_write_route_answer_as_before(
    anonymous: TestClient, method: str, path: str, status: int
) -> None:
    assert anonymous.request(method, path).status_code == status


def test_key_is_not_shown_or_logged(caplog: pytest.LogCaptureFixture) -> None:
    assert API_KEY not in repr(Settings())
    assert API_KEY not in str(Settings().model_dump())

    with caplog.at_level(logging.DEBUG, logger="app"), TestClient(create_app()) as client:
        client.post("/notes", json=NOTE, headers={"X-API-Key": "Erika Beispiel"})

    assert "Erika" not in caplog.text


@pytest.mark.parametrize("value", [None, ""])
def test_settings_require_the_key(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv("API_KEY")
    else:
        monkeypatch.setenv("API_KEY", value)

    with pytest.raises(ValidationError, match="API_KEY"):
        create_app()


@pytest.mark.parametrize("value", [None, ""])
def test_application_does_not_start_without_the_key(tmp_path: Path, value: str | None) -> None:
    environment = {name: text for name, text in os.environ.items() if name != "API_KEY"}
    environment["NOTES_DATABASE_PATH"] = str(tmp_path / "start.db")
    if value is not None:
        environment["API_KEY"] = value

    result = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=Path(__file__).parent.parent,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode != 0
    assert "API_KEY" in result.stderr
