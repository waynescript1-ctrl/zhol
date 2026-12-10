"""POST /courses/{name}/report: размер тела и длина имени ученика ограничены (app/courses_api.py).
Слишком большое тело — 413 с понятным текстом на ru/kk, тело дальше не читается."""
from __future__ import annotations

import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from app.classroom import MAX_NAME_CHARS
from app.courses_api import MAX_REPORT_BYTES, REPORT_TOO_BIG

COURSE = "electricity"


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


def _first_id(client) -> str:
    return str(client.get(f"/courses/{COURSE}/tasks").json()[0]["id"])


def _big_body(tid: str) -> bytes:
    pad = "x" * (MAX_REPORT_BYTES + 10)
    return json.dumps({"student": "a", "attempts": [{"id": tid, "student_answer": "1"}], "pad": pad}).encode()


@pytest.mark.parametrize("ui", ["ru", "kk"])
def test_too_big_body_413_with_message(client, ui):
    r = client.post(f"/courses/{COURSE}/report?ui_lang={ui}", content=_big_body(_first_id(client)),
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    j = r.json()
    assert j == {"error": "too_big", "message": REPORT_TOO_BIG[ui], "detail": REPORT_TOO_BIG[ui]}


def test_too_big_language_from_browser(client):
    r = client.post(f"/courses/{COURSE}/report", content=_big_body(_first_id(client)),
                    headers={"Content-Type": "application/json", "Accept-Language": "kk-KZ,ru;q=0.8"})
    assert r.status_code == 413 and r.json()["message"] == REPORT_TOO_BIG["kk"]
    r = client.post(f"/courses/{COURSE}/report", content=_big_body(_first_id(client)),
                    headers={"Content-Type": "application/json"})
    assert r.json()["message"] == REPORT_TOO_BIG["ru"]


def test_too_big_without_content_length(client):
    """Тело частями без Content-Length: чтение обрывается на превышении."""
    body = _big_body(_first_id(client))

    def chunks():
        for i in range(0, len(body), 64 * 1024):
            yield body[i:i + 64 * 1024]

    r = client.post(f"/courses/{COURSE}/report?ui_lang=kk", content=chunks(),
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["message"] == REPORT_TOO_BIG["kk"]


def test_messages_ru_kk():
    assert set(REPORT_TOO_BIG) == {"ru", "kk"}
    assert all("512 КБ" in m for m in REPORT_TOO_BIG.values())


def test_full_report_fits_in_limit():
    """200 попыток с ответами по 200 символов, все символы экранированы \\uXXXX, — меньше предела."""
    from app.classroom import MAX_ROWS
    from app.courses_api import MAX_ANSWER_CHARS
    body = json.dumps({"student": "Ә" * MAX_NAME_CHARS,
                       "attempts": [{"id": str(i), "student_answer": "Ә" * MAX_ANSWER_CHARS} for i in range(MAX_ROWS)]},
                      ensure_ascii=True).encode()
    assert len(body) < MAX_REPORT_BYTES


def test_student_name_max_length(client):
    tid = _first_id(client)
    ok = client.post(f"/courses/{COURSE}/report",
                     json={"student": "Ә" * MAX_NAME_CHARS, "attempts": [{"id": tid, "student_answer": "1"}]})
    assert ok.status_code == 200
    rows = list(csv.DictReader(io.StringIO(ok.content.decode("utf-8-sig"))))
    assert rows[0]["student"] == "Ә" * MAX_NAME_CHARS
    r = client.post(f"/courses/{COURSE}/report",
                    json={"student": "Ә" * (MAX_NAME_CHARS + 1), "attempts": [{"id": tid, "student_answer": "1"}]})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body", "student"]


def test_answer_student_name_max_length(client):
    tid = _first_id(client)
    r = client.post(f"/courses/{COURSE}/answer",
                    json={"id": tid, "student_answer": "1", "student": "a" * (MAX_NAME_CHARS + 1)})
    assert r.status_code == 422


def test_invalid_json_still_422(client):
    r = client.post(f"/courses/{COURSE}/report", content=b"{not json",
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    r = client.post(f"/courses/{COURSE}/report", json={"student": "x"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "attempts"]


def test_unknown_course_404_before_body(client):
    r = client.post("/courses/nope/report", content=_big_body("1"), headers={"Content-Type": "application/json"})
    assert r.status_code == 404
