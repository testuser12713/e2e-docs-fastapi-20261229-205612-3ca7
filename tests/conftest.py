"""Shared fixtures."""

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Importing `app.main` builds an application at module level. This runs before any test
# module is imported, so that application never touches the configured database.
_IMPORT_DIRECTORY = tempfile.TemporaryDirectory()
os.environ["NOTES_DATABASE_PATH"] = str(Path(_IMPORT_DIRECTORY.name) / "import.db")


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

    with TestClient(create_app()) as test_client:
        yield test_client
