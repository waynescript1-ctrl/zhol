"""Фикстуры ловушек: TestClient и подмена бэкенда фейковой моделью."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from _traps import Fake


@pytest.fixture(scope="session")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


@pytest.fixture
def ask(client, monkeypatch):
    """ask(raw, row) -> ответ POST /tutor, где модель вернула raw (строку или исключение)."""
    from app import server

    def call(raw, row):
        monkeypatch.setattr(server.tutor, "backend", Fake(raw))
        return client.post("/tutor", json=row)
    return call
