"""GET /notes?q=: search in title and content, and what the server logs about it."""

import asyncio
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
import uvicorn
from fastapi.testclient import TestClient
from uvicorn.protocols.http.h11_impl import H11Protocol
from uvicorn.server import ServerState

from app.main import create_app
from tests.conftest import AUTH_HEADERS


def _add(client: TestClient, titel: str, inhalt: str = "", tags: list[str] | None = None) -> None:
    response = client.post("/notes", json={"titel": titel, "inhalt": inhalt, "tags": tags or []})
    assert response.status_code == 201


def _titles(client: TestClient, **params: Any) -> list[str]:
    response = client.get("/notes", params=params)
    assert response.status_code == 200
    return [note["titel"] for note in response.json()]


@pytest.mark.parametrize("q", ["äpfel", "ÄPFEL", "Äpfel"])
def test_search_ignores_case_of_umlauts(client: TestClient, q: str) -> None:
    _add(client, "Markt", "drei äpfel")
    _add(client, "ÄPFEL")
    _add(client, "Apfel", "ohne Umlaut")

    assert _titles(client, q=q) == ["Markt", "ÄPFEL"]


def test_search_folds_sharp_s(client: TestClient) -> None:
    _add(client, "Straße")

    assert _titles(client, q="STRASSE") == ["Straße"]


def test_search_does_not_join_title_and_content(client: TestClient) -> None:
    _add(client, "Ein", "kauf")

    assert _titles(client, q="Einkauf") == []


def test_search_reads_past_a_nul_character(client: TestClient) -> None:
    _add(client, "Nul", "vor\u0000nach")

    assert _titles(client, q="NACH") == ["Nul"]


def test_search_combines_with_tag_limit_and_offset(client: TestClient) -> None:
    _add(client, "eins Brot", tags=["privat"])
    _add(client, "zwei", tags=["privat"])
    _add(client, "drei", "Brot", tags=["arbeit"])
    _add(client, "vier", "brot", tags=["privat"])
    _add(client, "fünf BROT", tags=["privat"])

    assert _titles(client, q="brot", tag="privat") == ["eins Brot", "vier", "fünf BROT"]
    assert _titles(client, q="brot", tag="privat", limit=1, offset=1) == ["vier"]
    assert _titles(client, q="brot", limit=2, offset=2) == ["vier", "fünf BROT"]
    assert _titles(client, q="brot", offset=4) == []


@pytest.mark.parametrize(("q", "expected"), [("%", ["100% sicher"]), ("_", ["a_b"])])
def test_wildcards_are_literal(client: TestClient, q: str, expected: list[str]) -> None:
    _add(client, "100% sicher")
    _add(client, "a_b")
    _add(client, "axb")

    assert _titles(client, q=q) == expected


def test_empty_q_filters_nothing(client: TestClient) -> None:
    _add(client, "eins")
    _add(client, "zwei")

    assert _titles(client, q="") == ["eins", "zwei"]


@pytest.mark.parametrize("q", ["' OR 1=1 --", '"; DROP TABLE notes; --'])
def test_sql_fragments_are_plain_text(client: TestClient, q: str) -> None:
    _add(client, "harmlos")

    assert _titles(client, q=q) == []
    _add(client, "Zitat", f"davor {q} danach")
    assert _titles(client, q=q) == ["Zitat"]
    assert _titles(client) == ["harmlos", "Zitat"]


def test_overlong_q_is_rejected_before_the_database(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert client.get("/notes", params={"q": "ä" * 200}).status_code == 200
    calls: list[object] = []
    monkeypatch.setattr(client.app.state.store, "list", lambda *a, **k: calls.append(a))

    response = client.get("/notes", params={"q": "ä" * 201})

    assert response.status_code == 422
    assert "ä" not in response.text
    assert calls == []


@pytest.fixture
def restore_logging() -> Iterator[None]:
    """Undo what uvicorn and the tests change on the global loggers."""
    names = ("", "uvicorn", "uvicorn.access", "uvicorn.error", "uvicorn.asgi", "sqlalchemy")
    loggers = [logging.getLogger(name) for name in names]
    before = [(lg, lg.level, lg.handlers[:], lg.propagate) for lg in loggers]
    yield
    for logger, level, handlers, propagate in before:
        logger.setLevel(level)
        logger.handlers = handlers
        logger.propagate = propagate


class _Transport(asyncio.Transport):
    """Takes the answer of the server instead of a socket."""

    def __init__(self) -> None:
        super().__init__()
        self.sent = bytearray()

    def write(self, data: Any) -> None:
        self.sent += data

    def is_closing(self) -> bool:
        return False

    def close(self) -> None:
        pass


async def _serve(config: uvicorn.Config, request: bytes) -> bytes:
    """Pass one request through uvicorn's HTTP protocol, without a port."""
    state = ServerState()
    protocol = H11Protocol(config, state, app_state={})
    transport = _Transport()
    protocol.connection_made(transport)
    protocol.data_received(request)
    await asyncio.gather(*state.tasks)
    protocol.connection_lost(None)
    return bytes(transport.sent)


def _request(method: str, target: str, body: str = "") -> bytes:
    head = [f"{method} {target} HTTP/1.1", "Host: test", f"Content-Length: {len(body.encode())}"]
    head += [f"{name}: {value}" for name, value in AUTH_HEADERS.items()]
    head += ["Content-Type: application/json", "", body]
    return "\r\n".join(head).encode()


@pytest.mark.parametrize("log_level", ["info", "trace"])
def test_server_log_holds_no_search_text_or_note(
    log_level: str,
    restore_logging: None,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    database_path: Path,
) -> None:
    caplog.set_level(logging.DEBUG)
    # Sets up logging as the `uvicorn` command does, with the access log on.
    config = uvicorn.Config(create_app(), http="h11", log_level=log_level, lifespan="off")
    config.load()
    note = '{"titel": "Geheimtitel", "inhalt": "Geheiminhalt"}'
    changed = '{"titel": "Neutitel", "inhalt": "Neuinhalt"}'
    requests = [
        _request("POST", "/notes", note),
        _request("PUT", "/notes/1", changed),
        _request("GET", f"/notes?q={quote('Neuinhalt Suchwort')}"),
        _request("GET", "/notes?q=Neutitel"),
    ]

    answers = [asyncio.run(_serve(config, request)) for request in requests]

    assert [answer.split()[1] for answer in answers] == [b"201", b"200", b"200", b"200"]
    captured = capsys.readouterr()
    log = captured.out + captured.err + caplog.text
    assert "GET /notes HTTP/1.1" in log
    for secret in ("Geheim", "Neutitel", "Neuinhalt", "Suchwort"):
        assert secret not in log


def test_sqlalchemy_debug_log_holds_no_note(caplog: pytest.LogCaptureFixture) -> None:
    # SQLAlchemy keeps its own logger at WARNING, so the root level alone shows nothing.
    caplog.set_level(logging.DEBUG, logger="sqlalchemy.engine")

    with TestClient(create_app(), headers=AUTH_HEADERS) as client:
        _add(client, "Geheimtitel", "Geheiminhalt")
        assert _titles(client, q="Geheim") == ["Geheimtitel"]

    assert "SELECT" in caplog.text
    assert "Geheim" not in caplog.text


def test_websocket_log_line_holds_no_search_text(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="uvicorn.error")

    # The line uvicorn writes for a WebSocket request when a WebSocket library is installed.
    logging.getLogger("uvicorn.error").info(
        '%s - "WebSocket %s" 403', "127.0.0.1:50000", "/notes?q=Suchwort"
    )

    assert '"WebSocket /notes" 403' in caplog.text
    assert "Suchwort" not in caplog.text
