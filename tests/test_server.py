"""HTTP-эндпоинты через TestClient на rule-бэкенде."""

from __future__ import annotations

import jsonschema
import pytest
from fastapi.testclient import TestClient

from _data import CHECK, is_kazakh
from app.leak import is_same_answer, leaks_answer
from app.tutor import ANSWER_SCHEMA


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


def payload(row: dict) -> dict:
    return {k: row[k] for k in ("id", "subject", "language", "task", "correct_answer", "student_answer")}


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_tutor_all_check_rows(client):
    for row in CHECK:
        r = client.post("/tutor", json=payload(row))
        assert r.status_code == 200, row["id"]
        data = r.json()
        jsonschema.validate(data, ANSWER_SCHEMA)
        assert set(data) == {"diagnosis", "hint_steps", "check_question"}
        text = " ".join([data["diagnosis"], *data["hint_steps"], data["check_question"]])
        assert is_kazakh(text) == (row["language"] == "kk"), row["id"]
        if not is_same_answer(row["student_answer"], row["correct_answer"]):
            assert not leaks_answer(text, row["correct_answer"], row["task"]), row["id"]


def test_tutor_id_optional(client):
    row = payload(CHECK[0])
    row.pop("id")
    assert client.post("/tutor", json=row).status_code == 200


@pytest.mark.parametrize("missing", ["subject", "language", "task", "correct_answer", "student_answer"])
def test_tutor_missing_field_still_200(client, missing):
    row = payload(CHECK[0])
    row.pop(missing)
    r = client.post("/tutor", json=row)
    assert r.status_code == 200
    jsonschema.validate(r.json(), ANSWER_SCHEMA)


def test_demo_info(client):
    data = client.get("/demo/info").json()
    assert data["backend"] == "rule" and data["samples"] == 10


def test_demo_samples_hide_correct_answer(client):
    samples = client.get("/demo/samples").json()
    assert len(samples) == 10
    for s in samples:
        assert "correct_answer" not in s
        assert {"id", "task", "language", "student_answer"} <= set(s)


def test_demo_samples_match_check_csv():
    from app.demo import SAMPLES
    by_id = {r["id"]: r for r in CHECK}
    for s in SAMPLES:
        src = by_id[s["id"]]
        for k in ("task", "correct_answer", "student_answer", "language", "subject"):
            assert s[k] == src[k], (s["id"], k)


def test_demo_tutor(client):
    for s in client.get("/demo/samples").json():
        r = client.post("/demo/tutor", json={"sample_id": s["id"], "student_answer": "1"})
        assert r.status_code == 200
        jsonschema.validate(r.json(), ANSWER_SCHEMA)


def test_demo_tutor_unknown_404(client):
    assert client.post("/demo/tutor", json={"sample_id": "nope", "student_answer": "1"}).status_code == 404


@pytest.mark.parametrize("body, expected", [
    ({"sample_id": "2", "student_answer": "90"}, True),
    ({"sample_id": "2", "student_answer": " 90.0 "}, True),
    ({"sample_id": "2", "student_answer": "18"}, False),
    ({"sample_id": "2", "student_answer": "   "}, False),
    ({"correct_answer": "7/12", "student_answer": "14/24"}, True),
    ({"correct_answer": "0,61", "student_answer": "0.61"}, True),
])
def test_demo_check(client, body, expected):
    r = client.post("/demo/check", json=body)
    assert r.status_code == 200 and r.json() == {"correct": expected}


def test_demo_check_errors(client):
    assert client.post("/demo/check", json={"student_answer": "1"}).status_code == 422
    assert client.post("/demo/check", json={"sample_id": "nope", "student_answer": "1"}).status_code == 404
