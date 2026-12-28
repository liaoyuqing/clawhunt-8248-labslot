import os

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql://labslot:demo@db:5432/labslot",
)

import pytest
from fastapi.testclient import TestClient

from app import bootstrap
from app.db import close_pool
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def fresh_database():
    bootstrap.reset_database()
    close_pool()
    yield
    close_pool()


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, username: str) -> dict:
    response = client.post("/api/auth/login", json={"username": username, "password": "labslot-demo"})
    assert response.status_code == 200, response.text
    return response.json()["user"]
