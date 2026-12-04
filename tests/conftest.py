import pytest
from fastapi.testclient import TestClient

from backend.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DB_PATH", str(db_path))
    with TestClient(app) as test_client:
        yield test_client


def token(actor="alice"):
    return {"X-Actor-Token": "alice-east-token" if actor == "alice" else "bob-west-token"}


@pytest.fixture()
def actor_headers():
    return token
