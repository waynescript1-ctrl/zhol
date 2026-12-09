"""Граничные входы маршрутов сайта, тренажёра и кабинета: никогда не 500, а понятный 4xx.

NaN, 1e309 и одиночные половинки эмодзи («\\ud800») в JSON-теле раньше роняли ответ 422
(FastAPI повторяет присланное значение, а его нельзя записать в JSON) и отчёт класса.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.server import app

client = TestClient(app, raise_server_exceptions=False)
JSON = {"content-type": "application/json"}
LONE = b'"\\ud800x\\udfff"'  # одиночные половинки суррогатной пары


def post(path: str, body: bytes, ctype: str = "application/json"):
    return client.post(path, content=body, headers={"content-type": ctype})


@pytest.mark.parametrize("path", ["/demo/check", "/demo/tutor", "/courses/electricity/answer",
                                  "/courses/electricity/report"])
@pytest.mark.parametrize("body", [b'{"a": NaN}', b'{"a": 1e309}', b'{"a": -Infinity}',
                                  b'{"id": 1e309, "student_answer": "5"}'])
def test_non_finite_numbers_give_422_not_500(path, body):
    r = post(path, body)
    assert r.status_code == 422
    assert r.json()["detail"]


@pytest.mark.parametrize("path, body", [
    ("/courses/electricity/answer", b'{"id": "70001", "student_answer": ' + LONE + b'}'),
    ("/courses/electricity/report", b'{"student": "a", "attempts": [{"id": "70001", "student_answer": '
     + LONE + b'}]}'),
])
def test_lone_surrogates_give_422_not_500(path, body):
    r = post(path, body)
    assert r.status_code == 422


def test_validation_error_keeps_input_when_it_is_serializable():
    r = client.post("/demo/check", json={"sample_id": 2, "student_answer": "90"})
    assert r.status_code == 422
    assert r.json()["detail"][0]["input"] == 2
