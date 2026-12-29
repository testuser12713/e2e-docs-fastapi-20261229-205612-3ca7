"""Request bodies above the limit are answered with 413."""

import asyncio
import json
from collections.abc import Iterable

import pytest
from fastapi.testclient import TestClient
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.body_limit import BodySizeLimitMiddleware
from app.models import MAX_BODY_BYTES
from tests.conftest import API_KEY

LIMIT = 10
JSON_HEADERS = {"content-type": "application/json"}


class Recorder:
    """A minimal application that keeps the body it receives and answers 200."""

    def __init__(self) -> None:
        self.called = False
        self.body = b""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        self.called = True
        more_body = True
        while more_body:
            message = await receive()
            self.body += message.get("body", b"")
            more_body = message.get("more_body", False)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})


def post(
    app: ASGIApp,
    chunks: Iterable[bytes],
    content_length: int | None = None,
    method: str = "POST",
    path: str = "/notes",
) -> tuple[int, int]:
    """Send a request, POST /notes unless told otherwise, chunk by chunk. Return the status and how many chunks were read.

    Driven through ASGI directly, because TestClient hands over a body in one piece.
    """
    headers = [(b"content-type", b"application/json"), (b"x-api-key", API_KEY.encode())]
    if content_length is not None:
        headers.append((b"content-length", str(content_length).encode()))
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
        "headers": headers,
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }
    pending = list(chunks)
    total = len(pending)
    sent: list[Message] = []

    async def receive() -> Message:
        if not pending:
            return {"type": "http.disconnect"}
        chunk = pending.pop(0)
        return {"type": "http.request", "body": chunk, "more_body": bool(pending)}

    async def send(message: Message) -> None:
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    status = next((m["status"] for m in sent if m["type"] == "http.response.start"), 0)
    return status, total - len(pending)


def oversized_note() -> bytes:
    """A note that would be valid, padded with JSON whitespace beyond the limit."""
    return json.dumps({"titel": "Einkauf"}).encode() + b" " * MAX_BODY_BYTES


def test_declared_length_above_limit_is_rejected_without_reading() -> None:
    inner = Recorder()
    app = BodySizeLimitMiddleware(inner, max_bytes=LIMIT)

    status, chunks_read = post(app, [b"x" * 11], content_length=11)

    assert status == 413
    assert chunks_read == 0
    assert not inner.called


def test_chunked_body_is_rejected_as_soon_as_it_passes_the_limit() -> None:
    inner = Recorder()
    app = BodySizeLimitMiddleware(inner, max_bytes=LIMIT)

    status, chunks_read = post(app, [b"x" * 4] * 100)

    assert status == 413
    assert chunks_read == 3
    assert not inner.called


def test_body_exactly_at_the_limit_reaches_the_application() -> None:
    for content_length in (LIMIT, None):
        inner = Recorder()
        app = BodySizeLimitMiddleware(inner, max_bytes=LIMIT)

        status, _ = post(app, [b"abcde", b"fghij"], content_length=content_length)

        assert status == 200
        assert inner.body == b"abcdefghij"


def test_one_byte_above_the_limit_is_rejected() -> None:
    app = BodySizeLimitMiddleware(Recorder(), max_bytes=LIMIT)

    status, _ = post(app, [b"abcde", b"fghijk"])

    assert status == 413


def test_disconnect_during_the_body_does_not_call_the_application() -> None:
    inner = Recorder()
    app = BodySizeLimitMiddleware(inner, max_bytes=LIMIT)

    async def receive() -> Message:
        return {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        raise AssertionError("nothing can be sent to a client that is gone")

    asyncio.run(app({"type": "http", "headers": []}, receive, send))

    assert not inner.called


def test_post_notes_with_content_length_answers_413_and_stores_nothing(
    client: TestClient,
) -> None:
    response = client.post("/notes", content=oversized_note(), headers=JSON_HEADERS)

    assert response.status_code == 413
    assert response.json() == {"detail": "Request body too large"}
    assert client.app.state.store.list() == []


def test_post_notes_chunked_answers_413_and_stores_nothing(client: TestClient) -> None:
    body = oversized_note()
    chunks = [body[start : start + 65_536] for start in range(0, len(body), 65_536)]

    status, _ = post(client.app, chunks)

    assert status == 413
    assert client.app.state.store.list() == []


def test_post_notes_exactly_at_the_limit_is_not_rejected(client: TestClient) -> None:
    body = oversized_note()[:MAX_BODY_BYTES]

    response = client.post("/notes", content=body, headers=JSON_HEADERS)

    assert response.status_code != 413


@pytest.mark.parametrize("chunked", [False, True])
def test_put_note_above_the_limit_answers_413_and_keeps_the_note(
    client: TestClient, chunked: bool
) -> None:
    created = client.post("/notes", json={"titel": "bleibt"}).json()
    path = f"/notes/{created['id']}"
    body = oversized_note()

    if chunked:
        chunks = [body[start : start + 65_536] for start in range(0, len(body), 65_536)]
        status, _ = post(client.app, chunks, method="PUT", path=path)
    else:
        response = client.put(path, content=body, headers=JSON_HEADERS)
        status = response.status_code
        assert response.json() == {"detail": "Request body too large"}

    assert status == 413
    assert client.get(path).json() == created
