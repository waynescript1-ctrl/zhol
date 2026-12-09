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


@pytest.mark.parametrize("fmt", ["json", "csv"])
def test_class_check_lone_surrogates_in_names_and_topics(fmt):
    body = (b'[{"task": "2+2", "correct_answer": "4", "student_answer": "5", "student": ' + LONE
            + b', "topic": ' + LONE + b', "error_type": ' + LONE + b'}]')
    r = post(f"/class/check?format={fmt}", body)
    assert r.status_code == 200
    if fmt == "json":
        row = r.json()["rows"][0]
        assert row["student"] == row["topic"] == row["error_type"] == "x"


@pytest.mark.parametrize("raw_id", [b"NaN", b"1e309", b"-Infinity"])
@pytest.mark.parametrize("fmt", ["json", "csv"])
def test_class_check_non_finite_id_falls_back_to_row_number(raw_id, fmt):
    body = b'[{"task": "2+2", "correct_answer": NaN, "student_answer": 5, "id": ' + raw_id + b'}]'
    r = post(f"/class/check?format={fmt}", body)
    assert r.status_code == 200
    if fmt == "json":
        assert r.json()["rows"][0]["id"] == 1


def test_practice_report_lone_surrogate_in_student_name():
    r = post("/courses/electricity/report", b'{"student": ' + LONE + b', "attempts": [{"id": "70001", '
             b'"student_answer": "5"}]}')
    assert r.status_code == 200
    assert ",x," in r.content.decode("utf-8-sig").splitlines()[1]
