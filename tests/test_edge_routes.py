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


# ---------------------------------------------------------------- общий прогон граничных входов

BIG = "я" * 100_000
WEIRD = [None, "", " ", 0, -1, 1.5, True, [], {}, "1e309", "NaN", "-0", "1,5", "1.5", "  5  ",
         "😀", "مرحبا", "‮RTL", BIG]
ROUTES = [("/demo/check", lambda v: {"student_answer": v, "sample_id": "2"}),
          ("/demo/check", lambda v: {"student_answer": "1", "correct_answer": v}),
          ("/demo/check", lambda v: {"student_answer": "90", "sample_id": v}),
          ("/demo/tutor", lambda v: {"student_answer": v, "sample_id": "2"}),
          ("/courses/electricity/answer", lambda v: {"id": v, "student_answer": "5"}),
          ("/courses/electricity/answer", lambda v: {"id": "70001", "student_answer": v, "extra": v}),
          ("/courses/electricity/report", lambda v: {"student": v, "attempts": [{"id": "70001",
                                                                                 "student_answer": "5"}]}),
          ("/courses/electricity/report", lambda v: {"attempts": v}),
          ("/class/check", lambda v: [{"task": v, "correct_answer": v, "student_answer": v,
                                       "student": v, "id": v, "topic": v}]),
          ("/class/check?format=csv", lambda v: [{"task": "2+2", "correct_answer": "4",
                                                  "student_answer": v, "student": v, "id": v}]),
          ("/class/check", lambda v: {"rows": v})]


@pytest.mark.parametrize("path, make", ROUTES)
def test_weird_values_never_500(path, make):
    for v in WEIRD:
        r = client.post(path, json=make(v))
        assert r.status_code < 500, (path, repr(v)[:40], r.status_code)
        if r.status_code >= 400:
            assert r.json().get("detail") or r.json().get("message"), (path, repr(v)[:40])


@pytest.mark.parametrize("path", ["/demo/check", "/demo/tutor", "/courses/electricity/answer",
                                  "/courses/electricity/report", "/class/check"])
@pytest.mark.parametrize("body", [b"", b"not json", b"[1,2", b"null", b"123", b'"s"', b"{}",
                                  b"\xff\xfe\x00", BIG.encode()],
                         ids=["empty", "not-json", "broken-array", "null", "number", "string", "empty-object",
                              "bad-utf8", "big"])
def test_broken_bodies_give_4xx_with_message(path, body):
    r = post(path, body)
    if path == "/class/check" and body in (b"{}", b"null", b"123", b'"s"'):
        assert r.status_code in (200, 400)  # одна пустая запись: «не проверено», не ошибка
    else:
        assert 400 <= r.status_code < 500, r.status_code
        data = r.json()
        assert data.get("detail") or data.get("message")


@pytest.mark.parametrize("name", ["nope", "..", "-1", "%2e%2e", "ELECTRICITY", "a" * 65, "😀"])
def test_unknown_course_is_404(name):
    assert client.get(f"/courses/{name}/tasks").status_code == 404
    assert client.post(f"/courses/{name}/answer", json={"id": 1, "student_answer": "1"}).status_code == 404


@pytest.mark.parametrize("task_id", [-1, 0, "999999", " ", "70001x"])
def test_unknown_task_is_404(task_id):
    r = client.post("/courses/electricity/answer", json={"id": task_id, "student_answer": "1"})
    assert r.status_code == 404 and r.json()["detail"] == "unknown task"


def test_practice_report_skips_repeats_and_unknown_ids():
    r = client.post("/courses/electricity/report", json={"student": "A", "attempts": [
        {"id": "70001", "student_answer": "1"}, {"id": " 70001 ", "student_answer": "2"},
        {"id": -5, "student_answer": "3"}]})
    assert r.status_code == 200
    lines = r.content.decode("utf-8-sig").strip().splitlines()
    assert len(lines) == 2  # заголовок + одна попытка


FORMULAS = ["=1+1", "+cmd", "-2+3", "@SUM(A1)", "\t=x", " =1", "=HYPERLINK(\"http://x\")"]


def test_class_report_csv_escapes_formulas():
    import csv
    import io
    rows = [{"task": f, "correct_answer": "4", "student_answer": f, "student": f, "topic": f,
             "error_type": f} for f in FORMULAS + ["-5", "Әлия"]]
    r = client.post("/class/check?format=csv", json=rows)
    assert r.status_code == 200
    cells = [c for row in csv.reader(io.StringIO(r.content.decode("utf-8-sig"))) for c in row]
    assert not [c for c in cells if c[:1] in ("=", "@", "\t", "\r")
                or (c[:1] in ("+", "-") and not c.lstrip("+-").replace(",", "").replace(".", "").isdigit())]
    assert "'=1+1" in cells and "-5" in cells and "Әлия" in cells


def test_practice_report_csv_escapes_formulas():
    import csv
    import io
    r = client.post("/courses/electricity/report", json={"student": "=cmd|' /C calc'!A0", "attempts": [
        {"id": "70001", "student_answer": "=1+1"}, {"id": "70002", "student_answer": "@x"},
        {"id": "70003", "student_answer": "+7"}]})
    assert r.status_code == 200
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))[1:]
    assert {row[2] for row in rows} == {"'=cmd|' /C calc'!A0"}
    assert [row[7] for row in rows] == ["'=1+1", "'@x", "+7"]


@pytest.mark.parametrize("ctype, make", [
    ("application/json", lambda n: __import__("json").dumps(
        [{"task": "2+2", "correct_answer": "4", "student_answer": "5", "student": "s"}] * n).encode()),
    ("text/csv", lambda n: ("task,correct_answer,student_answer\n" + "2+2,4,5\n" * n).encode()),
])
def test_ten_thousand_records_rejected_fast(ctype, make):
    import time
    body = make(10_000)
    t = time.perf_counter()
    r = post("/class/check", body, ctype)
    took = time.perf_counter() - t
    assert r.status_code == 413
    assert "200" in r.json()["message"]
    assert took < 2.0, took


@pytest.mark.parametrize("field", ["student", "topic", "error_type"])
@pytest.mark.parametrize("bad", [["a"], {"a": 1}])
def test_class_check_non_text_field_skips_row_with_reason(field, bad):
    rows = [{"task": "2+2", "correct_answer": "4", "student_answer": "4", field: bad},
            {"task": "2+2", "correct_answer": "4", "student_answer": "4", "student": "Аян"}]
    r = client.post("/class/check", json=rows)
    assert r.status_code == 200
    got = r.json()["rows"]
    assert got[0]["status"] == "skipped" and got[0]["reason"] == "not_text" and got[0]["reason_text"]
    assert got[1]["status"] == "checked" and got[1]["student"] == "Аян"


def test_csv_round_trip_keeps_formula_like_name():
    import csv
    import io
    name = "=cmd|' /C calc'!A0"
    rep = client.post("/courses/electricity/report", json={"student": name, "attempts": [
        {"id": "70001", "student_answer": "5"}]})
    assert rep.status_code == 200
    assert "'" + name in rep.content.decode("utf-8-sig")
    r = client.post("/class/check", content=rep.content, headers={"content-type": "text/csv"})
    assert r.status_code == 200
    assert r.json()["rows"][0]["student"] == name
    again = client.post("/class/check?format=csv", content=rep.content,
                        headers={"content-type": "text/csv"})
    cells = [c for row in csv.reader(io.StringIO(again.content.decode("utf-8-sig"))) for c in row]
    assert "'" + name in cells and name not in cells
