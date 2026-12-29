"""Shared fixtures."""

import os
import secrets
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# A new key for every test run, sent by every client that is meant to be allowed to write.
API_KEY = secrets.token_hex(16)
AUTH_HEADERS = {"X-API-Key": API_KEY}

# Importing `app.main` builds an application at module level. This runs before any test
# module is imported, so that application never touches the configured database.
_IMPORT_DIRECTORY = tempfile.TemporaryDirectory()
os.environ["NOTES_DATABASE_PATH"] = str(Path(_IMPORT_DIRECTORY.name) / "import.db")
os.environ["API_KEY"] = API_KEY


@pytest.fixture(autouse=True)
def api_key(monkeypatch: pytest.MonkeyPatch) -> str:
    """Configure the key for every test."""
    monkeypatch.setenv("API_KEY", API_KEY)
    return API_KEY


@pytest.fixture(autouse=True)
def database_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Give every test its own, initially missing database file."""
    path = tmp_path / "notes.db"
    monkeypatch.setenv("NOTES_DATABASE_PATH", str(path))
    return path


@pytest.fixture
def client() -> Iterator[TestClient]:
    """A client for a fresh application with an empty database."""
    from app.main import create_app

    with TestClient(create_app(), headers=AUTH_HEADERS) as test_client:
        yield test_client
