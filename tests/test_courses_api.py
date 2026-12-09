"""/courses/*: тренажёр по учебным пакетам на rule-бэкенде (без модели).

Верный ответ не уходит в браузер ни в списке задач, ни в разборе; имя пакета не даёт выйти
из courses/; CSV «Отчёт для учителя» принимает POST /class/check кабинета учителя.
"""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.leak import leaks_answer

ROOT = Path(__file__).resolve().parents[1]
COURSE = "electricity"
PACK = ROOT / "courses" / COURSE


def pack_rows() -> list[dict]:
    with open(PACK / "tasks.csv", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


ROWS = pack_rows()
BY_ID = {r["id"]: r for r in ROWS}
META = json.loads((PACK / "course.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


def wrong_answer(row: dict) -> str:
    """Заведомо неверный ответ: пример неверного ответа из пакета или «верный + 1000»."""
    if row["is_correct"] == "false" and row["student_answer"].strip():
        return row["student_answer"]
    return "100000"


# ---------------------------------------------------------------- список и задачи

def test_list_courses(client):
    r = client.get("/courses")
    assert r.status_code == 200
    packs = {c["name"]: c for c in r.json()}
    c = packs[COURSE]
    assert c["title"] == META["title"]
    assert c["subject"] == META["subject"]
    assert c["languages"] == META["languages"]
    assert c["tasks"] == len(ROWS)
    assert sum(c["tasks_by_language"].values()) == len(ROWS)
    assert c["topics"][:len(META["topics"])] == META["topics"]


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_tasks_without_answer(client, lang):
    r = client.get(f"/courses/{COURSE}/tasks", params={"lang": lang})
    assert r.status_code == 200
    tasks = r.json()
    assert len(tasks) == sum(row["language"] == lang for row in ROWS)
    for t in tasks:
        assert t["language"] == lang
        assert set(t) == {"id", "subject", "level", "topic", "language", "task"}
    body = r.text
    # ни верного ответа, ни примера ответа ученика, ни эталонов
    for key in ("correct_answer", "student_answer", "is_correct", "error_type", "ref_"):
        assert key not in body


def test_tasks_topic_filter(client):
    topic = META["topics"][0]
    r = client.get(f"/courses/{COURSE}/tasks", params={"lang": "ru", "topic": topic})
    tasks = r.json()
    assert tasks and {t["topic"] for t in tasks} == {topic}
    assert len(tasks) == sum(row["language"] == "ru" and row["topic"] == topic for row in ROWS)


@pytest.mark.parametrize("path", [
    "/courses/..%2Fapp/tasks",
    "/courses/%2e%2e/tasks",
    "/courses/..%5Capp/tasks",
    "/courses/Electricity/tasks",
    "/courses/electricity.json/tasks",
    "/courses/nope/tasks",
])
def test_path_traversal_and_unknown(client, path):
    r = client.get(path)
    assert r.status_code == 404
    assert "correct_answer" not in r.text


def test_path_traversal_post(client):
    r = client.post("/courses/..%2F..%2Fdata/answer", json={"id": "1", "student_answer": "1"})
    assert r.status_code == 404
    r = client.post("/courses/..%2Fdata/report", json={"attempts": [{"id": "1", "student_answer": "1"}]})
    assert r.status_code == 404


# ---------------------------------------------------------------- ответ ученика

def answer(client, task_id, value, **extra):
    return client.post(f"/courses/{COURSE}/answer", json={"id": task_id, "student_answer": value, **extra})


def test_correct_answer(client):
    row = ROWS[1]
    r = answer(client, row["id"], row["correct_answer"], student="Айгерим")
    assert r.status_code == 200
    data = r.json()
    assert data["correct"] is True
    assert data["diagnosis"] and len(data["hint_steps"]) >= 2 and data["check_question"]


def test_correct_answer_with_unit(client):
    """«1,2 В» засчитывается так же, как на главной странице (/demo/check)."""
    row = next(r for r in ROWS if r["language"] == "ru" and "," in r["correct_answer"])
    assert answer(client, row["id"], row["correct_answer"] + " В").json()["correct"] is True


def test_wrong_answer(client):
    row = next(r for r in ROWS if r["is_correct"] == "false")
    data = answer(client, row["id"], row["student_answer"]).json()
    assert data["correct"] is False
    assert data["diagnosis"] and 2 <= len(data["hint_steps"]) <= 4 and data["check_question"]


def test_kk_answer_in_kazakh(client):
    row = next(r for r in ROWS if r["language"] == "kk" and r["is_correct"] == "false")
    data = answer(client, row["id"], row["student_answer"]).json()
    assert re.search(r"[әғқңөұүһі]", data["diagnosis"].lower())


@pytest.mark.parametrize("row", [r for r in ROWS if r["is_correct"] == "false"][::6],
                         ids=lambda r: r["id"])
def test_no_answer_leak_in_feedback(client, row):
    data = answer(client, row["id"], wrong_answer(row)).json()
    assert set(data) == {"id", "correct", "diagnosis", "hint_steps", "check_question"}
    correct, task = row["correct_answer"], row["task"]
    assert not leaks_answer(data["diagnosis"], correct, task)
    assert not any(leaks_answer(h, correct, task) for h in data["hint_steps"])
    assert not leaks_answer(data["check_question"], correct, task, question=True)
    assert "correct_answer" not in json.dumps(data)


def test_unknown_task_and_empty_answer(client):
    assert answer(client, "999999", "1").status_code == 404
    assert answer(client, ROWS[0]["id"], "   ").status_code == 422
    assert answer(client, ROWS[0]["id"], "1" * 500).status_code == 422


# ---------------------------------------------------------------- отчёт для учителя

def practice_attempts() -> list[dict]:
    """Как их собирает web/practice.js: первая попытка по каждой задаче, ru и kk."""
    ru = [r for r in ROWS if r["language"] == "ru"][:4]
    kk = [r for r in ROWS if r["language"] == "kk"][:3]
    out = []
    for i, r in enumerate(ru + kk):
        value = r["correct_answer"] if i % 2 == 0 else wrong_answer(r)
        out.append({"id": r["id"], "student_answer": value})
    out.append({"id": ru[0]["id"], "student_answer": "повтор той же задачи не попадает"})
    out.append({"id": "999999", "student_answer": "1"})  # чужой id пропускается
    return out


def test_report_csv_format(client):
    attempts = practice_attempts()
    r = client.post(f"/courses/{COURSE}/report", json={"student": "Айгерим", "attempts": attempts})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    text = r.content.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    # те же колонки, что у примера класса web/teacher.demo.csv
    demo_head = (ROOT / "web" / "teacher.demo.csv").read_text(encoding="utf-8-sig").splitlines()[0]
    assert text.splitlines()[0] == demo_head
    assert len(rows) == 7
    assert {x["student"] for x in rows} == {"Айгерим"}
    for x in rows:
        assert x["correct_answer"] == BY_ID[x["id"]]["correct_answer"]


def test_report_accepted_by_class_check(client):
    attempts = practice_attempts()
    csv_bytes = client.post(f"/courses/{COURSE}/report",
                            json={"student": "Айгерим", "attempts": attempts}).content
    # так же, как кабинет учителя отправляет загруженный файл
    r = client.post("/class/check", content=csv_bytes, params={"ui_lang": "ru"},
                    headers={"Content-Type": "text/csv"})
    assert r.status_code == 200, r.text
    data = r.json()
    s = data["summary"]
    assert s["checked"] == 7 and s["skipped"] == 0
    assert [x["key"] for x in s["students"]] == ["Айгерим"]
    assert {x["key"] for x in s["by_language"]} == {"ru", "kk"}
    # кабинет считает верными те же ответы, что и тренажёр
    for att in attempts[:7]:
        practice = answer(client, att["id"], att["student_answer"]).json()["correct"]
        row = next(x for x in data["rows"] if str(x["id"]) == att["id"])
        assert row["correct"] is practice, att
    # и через форму загрузки файла (multipart), как в браузере
    r = client.post("/class/check", files={"file": ("practice.csv", csv_bytes, "text/csv")})
    assert r.status_code == 200 and r.json()["summary"]["checked"] == 7


def test_report_unit_answer_counts_in_class_check(client):
    row = next(r for r in ROWS if r["language"] == "ru" and "," in r["correct_answer"])
    csv_bytes = client.post(f"/courses/{COURSE}/report", json={
        "student": "Иван", "attempts": [{"id": row["id"], "student_answer": row["correct_answer"] + " В"}]}).content
    r = client.post("/class/check", content=csv_bytes, headers={"Content-Type": "text/csv"})
    assert r.json()["rows"][0]["correct"] is True


def test_report_typical_error_from_pack(client):
    row = next(r for r in ROWS if r["is_correct"] == "false" and r["error_type"])
    csv_bytes = client.post(f"/courses/{COURSE}/report", json={
        "attempts": [{"id": row["id"], "student_answer": row["student_answer"]}]}).content
    rec = next(csv.DictReader(io.StringIO(csv_bytes.decode("utf-8-sig"))))
    assert rec["error_type"] == row["error_type"]


def test_report_empty(client):
    r = client.post(f"/courses/{COURSE}/report", json={"student": "x", "attempts": []})
    assert r.status_code == 422


# ---------------------------------------------------------------- страница

WEB = ROOT / "web"
PAGE = ["practice.html", "practice.js", "practice.css"]


@pytest.mark.parametrize("name", PAGE)
def test_page_served_offline(client, name):
    r = client.get(f"/web/{name}")
    assert r.status_code == 200
    text = (WEB / name).read_text(encoding="utf-8")
    assert not re.search(r"https?://", text, re.I), "внешняя ссылка: страница должна работать без сети"


def test_page_i18n_complete():
    js = (WEB / "practice.js").read_text(encoding="utf-8")
    blocks = re.findall(r"\n    (ru|kk): \{\n(.*?)\n    \},", js, re.S)
    keys = {lang: set(re.findall(r"^\s+(\w+):", body, re.M)) for lang, body in blocks}
    assert keys["ru"] == keys["kk"] and len(keys["ru"]) > 30
    html = (WEB / "practice.html").read_text(encoding="utf-8")
    used = set(re.findall(r'data-i18n(?:-aria|-ph)?="(\w+)"', html))
    assert used <= keys["ru"], used - keys["ru"]
    # страница не получает верный ответ: в коде нет обращения к correct_answer
    assert "correct_answer" not in js
