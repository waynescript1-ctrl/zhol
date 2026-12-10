"""POST /class/check: проверка всего класса через тот же tutor.answer, на rule-бэкенде."""

from __future__ import annotations

import csv
import io
import json

import jsonschema
import pytest
from fastapi.testclient import TestClient

from _data import CHECK, is_kazakh
from app.classroom import MAX_BYTES, MAX_ROWS
from app.tutor import ANSWER_SCHEMA, student_is_right

FIELDS = ("id", "subject", "topic", "language", "task", "correct_answer", "student_answer", "error_type")


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


def to_csv(rows: list[dict], fields=FIELDS + ("student",), delimiter=",") -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(fields), delimiter=delimiter, extrasaction="ignore",
                       lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def class_rows(n: int = 12) -> list[dict]:
    """Строки check.csv с учениками: у каждого по нескольку задач, ru и kk вперемешку."""
    names = ["Айгерим", "Иван", "Нурлан"]
    return [dict(r, student=names[i % len(names)]) for i, r in enumerate(CHECK[:n])]


def post_csv(client, body: bytes, **params):
    return client.post("/class/check", content=body, params=params,
                       headers={"Content-Type": "text/csv"})


def test_csv_ru_kk_rows_and_summary(client):
    rows = class_rows(12)
    assert {r["language"] for r in rows} == {"ru", "kk"}
    r = post_csv(client, to_csv(rows))
    assert r.status_code == 200
    data = r.json()
    assert len(data["rows"]) == len(rows)
    for src, item in zip(rows, data["rows"]):
        assert item["status"] == "checked"
        assert item["correct"] == student_is_right(src)
        assert item["student"] == src["student"]
        jsonschema.validate(item["answer"], ANSWER_SCHEMA)
        text = " ".join([item["answer"]["diagnosis"], *item["answer"]["hint_steps"]])
        assert is_kazakh(text) == (src["language"] == "kk"), src["id"]
    s = data["summary"]
    right = sum(student_is_right(x) for x in rows)
    assert (s["total"], s["checked"], s["skipped"], s["correct"]) == (12, 12, 0, right)
    assert {g["key"] for g in s["by_language"]} == {"ru", "kk"}
    assert sum(g["total"] for g in s["by_subject"]) == 12
    assert s["by_topic"]
    assert s["top_errors"]["by"] == "error_type" and len(s["top_errors"]["items"]) <= 3
    assert {x["key"] for x in s["students"]} == {"Айгерим", "Иван", "Нурлан"}
    assert s["needs_help"] == [x["key"] for x in s["students"] if x["share"] < 0.6]


def test_same_answer_as_tutor_endpoint(client):
    rows = class_rows(4)
    data = post_csv(client, to_csv(rows)).json()
    for src, item in zip(rows, data["rows"]):
        one = client.post("/tutor", json={k: src[k] for k in FIELDS if k != "topic"}).json()
        assert item["answer"] == one


def test_json_list_and_without_optional_columns(client):
    rows = [{k: r[k] for k in ("task", "correct_answer", "student_answer", "subject", "language")}
            for r in CHECK[:5]]
    data = client.post("/class/check", json=rows).json()
    assert data["summary"]["checked"] == 5
    assert data["summary"]["students"] == [] and data["summary"]["needs_help"] == []
    assert data["summary"]["top_errors"]["by"] == "subject"


def test_semicolon_cp1251_csv_from_excel(client):
    rows = [r for r in class_rows(20) if r["language"] == "ru"][:3]
    body = to_csv(rows, delimiter=";").decode("utf-8").encode("cp1251", errors="replace")
    data = post_csv(client, body).json()
    assert data["summary"]["checked"] == 3
    assert data["rows"][0]["task"] == rows[0]["task"].encode("cp1251", "replace").decode("cp1251")


def test_multipart_upload(client):
    body = to_csv(class_rows(3))
    r = client.post("/class/check", files={"file": ("class.csv", body, "text/csv")})
    assert r.status_code == 200 and r.json()["summary"]["checked"] == 3


@pytest.mark.parametrize("body", [b"", b"   \n", "﻿".encode("utf-8"), b"[]",
                                  b"task,correct_answer,student_answer\n"])
def test_empty_input(client, body):
    r = post_csv(client, body)
    assert r.status_code == 400 and r.json()["error"] == "empty"


def test_missing_columns_named(client):
    r = post_csv(client, "task,student_answer\nx,1\n".encode(), ui_lang="kk")
    assert r.status_code == 400
    assert r.json()["error"] == "columns" and "correct_answer" in r.json()["message"]
    assert is_kazakh(r.json()["message"])


@pytest.mark.parametrize("ui,human", [
    ("ru", "В файле нет нужных колонок: верный ответ (correct_answer)."),
    ("kk", "Кестеде мына бағандар жоқ: дұрыс жауап (correct_answer)."),
])
def test_missing_columns_human_names(client, ui, human):
    r = post_csv(client, "task,student_answer\nx,1\n".encode(), ui_lang=ui)
    assert r.json()["message"] == human


@pytest.mark.parametrize("ui,start,hint", [
    ("ru", "В файле нет нужных колонок: верный ответ (correct_answer).",
     "Похоже, это скачанный отчёт. Загрузите ответы класса в CSV."),
    ("kk", "Кестеде мына бағандар жоқ: дұрыс жауап (correct_answer).",
     "Бұл жүктеп алынған нәтиже сияқты. Сыныптың жауаптарын CSV түрінде жүктеңіз."),
])
def test_downloaded_report_uploaded_back(client, ui, start, hint):
    """Отчёт кабинета («Скачать отчёт CSV») загружен обратно: сообщение на языке интерфейса и подсказка.
    Колонки «Задача» и «Ответ ученика» отчёта узнаются по названию (HEADER_SYNONYMS), а верного ответа
    в отчёте нет — его и называет сообщение."""
    body = "task,correct_answer,student_answer\n2+2,4,5\n".encode()
    report = client.post(f"/class/check?format=csv&sep=semicolon&ui_lang={ui}", content=body,
                         headers={"Content-Type": "text/csv"}).content
    for back in ("ru", "kk"):  # отчёт на другом языке тоже узнаётся
        r = post_csv(client, report, ui_lang=ui)
        assert r.status_code == 400 and r.json()["error"] == "columns"
        assert r.json()["message"] == start + " " + hint
        ui_report = client.post(f"/class/check?format=csv&ui_lang={back}", content=body,
                                headers={"Content-Type": "text/csv"}).content
        assert post_csv(client, ui_report, ui_lang=ui).json()["message"].endswith(hint)


def test_broken_rows_skipped_not_fatal(client):
    good = CHECK[0]
    header = "task,correct_answer,student_answer,language,subject,student\n"
    body = (header
            + f'"{good["task"]}",{good["correct_answer"]},{good["student_answer"]},ru,math,Аня\n'
            + ",5,5,ru,math,Боря\n"          # нет условия
            + '"Задача без ответа",,3\n'      # нет верного ответа, короткая строка
            + "\n"                            # пустая строка
            + '"Лишние ячейки",7,7,ru,math,Вика,x,y,z\n').encode()
    data = post_csv(client, body).json()
    status = [r["status"] for r in data["rows"]]
    assert status == ["checked", "skipped", "skipped", "checked"]
    assert data["rows"][1]["reason"] == "empty" and data["rows"][1]["reason_text"]
    assert data["summary"]["skipped"] == 2 and data["summary"]["checked"] == 2


def test_json_non_object_rows_skipped(client):
    rows = [CHECK[0], "строка", 5, None]
    data = client.post("/class/check", json=rows).json()
    assert [r["status"] for r in data["rows"]] == ["checked", "skipped", "skipped", "skipped"]


def test_broken_json(client):
    r = client.post("/class/check", content=b'[{"task": ', headers={"Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["error"] == "unreadable"


def test_row_limit(client):
    rows = [{"task": "2+2", "correct_answer": "4", "student_answer": "4"}] * (MAX_ROWS + 1)
    r = client.post("/class/check", json=rows)
    assert r.status_code == 413 and r.json()["error"] == "too_many"


def test_row_limit_exact_ok(client):
    rows = [{"task": "2+2", "correct_answer": "4", "student_answer": str(i % 5)} for i in range(MAX_ROWS)]
    r = client.post("/class/check", json=rows)
    assert r.status_code == 200 and r.json()["summary"]["checked"] == MAX_ROWS


def test_size_limit(client):
    body = b"task,correct_answer,student_answer\n" + b"x" * MAX_BYTES
    r = post_csv(client, body, ui_lang="kk")
    assert r.status_code == 413 and r.json()["error"] == "too_big"


@pytest.mark.parametrize("ui, header", [("ru", "Ученик"), ("kk", "Оқушы")])
def test_csv_report_opens_with_csv_reader(client, ui, header):
    rows = class_rows(9)
    r = post_csv(client, to_csv(rows), format="csv", ui_lang=ui)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.content.startswith(b"\xef\xbb\xbf")
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert header in table[0]
    body = table[1:1 + len(rows)]
    assert [line[2] for line in body] == [x["student"] for x in rows]
    yes, no = ("да", "нет") if ui == "ru" else ("иә", "жоқ")
    assert [line[8] for line in body] == [yes if student_is_right(x) else no for x in rows]
    flat = [c for line in table for c in line]
    assert ("Нужна поддержка" if ui == "ru" else "Қолдау керек") in flat
    assert ("Разбор репетитора" if ui == "ru" else "Репетитор талдауы") in table[0]


def test_csv_report_semicolon(client):
    r = post_csv(client, to_csv(class_rows(3)), format="csv", sep="semicolon")
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
    assert table[0][0] == "№" and len(table[0]) == 12


def test_csv_report_no_formulas(client):
    rows = [{"task": "2+2", "correct_answer": "4", "student_answer": "=1+3", "student": "@bob"},
            {"task": "1-6", "correct_answer": "-5", "student_answer": "-5", "student": "Ann"}]
    r = post_csv(client, to_csv(rows, fields=("task", "correct_answer", "student_answer", "student")),
                 format="csv")
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert table[1][7] == "'=1+3" and table[1][2] == "'@bob"
    assert table[2][7] == "-5"


def test_tutor_contract_unchanged(client):
    row = {k: CHECK[0][k] for k in ("id", "subject", "language", "task", "correct_answer", "student_answer")}
    data = client.post("/tutor", json=row).json()
    assert set(data) == {"diagnosis", "hint_steps", "check_question"}
    jsonschema.validate(data, ANSWER_SCHEMA)
    assert json.dumps(data, ensure_ascii=False)


# ---------------------------------------------------------------- отчёт тренажёра: course + id

def pack_task(course: str = "electricity", lang: str = "ru") -> dict:
    from app.courses_api import COURSES_DIR, load_tasks
    return next(r for r in load_tasks(COURSES_DIR / course) if r["language"] == lang)


def test_course_and_id_give_correct_answer_on_server(client):
    """Без колонки correct_answer, но с course и id: верный ответ подставляет сервер."""
    row = pack_task()
    rows = [{"course": "electricity", "id": row["id"], "task": row["task"], "language": "ru",
             "subject": "physics", "student": "Аня", "student_answer": row["correct_answer"]},
            {"course": "electricity", "id": row["id"], "task": row["task"], "language": "ru",
             "subject": "physics", "student": "Ваня", "student_answer": "100000"}]
    fields = ("course", "id", "student", "subject", "language", "task", "student_answer")
    data = post_csv(client, to_csv(rows, fields=fields)).json()
    assert [x["status"] for x in data["rows"]] == ["checked", "checked"]
    assert [x["correct"] for x in data["rows"]] == [True, False]
    # ответ JSON так же
    r = client.post("/class/check", json=rows)
    assert [x["correct"] for x in r.json()["rows"]] == [True, False]


def test_given_correct_answer_wins_over_course(client):
    row = pack_task()
    rec = {"course": "electricity", "id": row["id"], "task": row["task"], "correct_answer": "42",
           "student_answer": "42"}
    assert client.post("/class/check", json=[rec]).json()["rows"][0]["correct"] is True


@pytest.mark.parametrize("course", ["../data", "..", "electricity/../../app", "Electricity", "nope", ""])
def test_course_name_is_guarded(client, course):
    """Имя пакета проверяется как в /courses/*: выйти из courses/ нельзя, запись пропускается."""
    row = pack_task()
    rec = {"course": course, "id": row["id"], "task": row["task"], "student_answer": "1"}
    item = client.post("/class/check", json=[rec]).json()["rows"][0]
    assert item["status"] == "skipped" and item["reason"] == "empty"


def test_unknown_id_is_skipped(client):
    rec = {"course": "electricity", "id": "999999", "task": "x", "student_answer": "1"}
    assert client.post("/class/check", json=[rec]).json()["rows"][0]["status"] == "skipped"


def test_csv_without_correct_answer_still_needs_course_and_id(client):
    r = post_csv(client, b"id,task,student_answer\n1,2+2,4\n")
    assert r.status_code == 400 and r.json()["error"] == "columns"
    assert "correct_answer" in r.json()["message"]
