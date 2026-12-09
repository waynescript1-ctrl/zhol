"""/courses/*: тренажёр по учебным пакетам на rule-бэкенде (без модели).

Верный ответ не уходит в браузер ни в списке задач, ни в разборе, ни в CSV-отчёте; имя пакета
не даёт выйти из courses/; CSV «Отчёт для учителя» принимает POST /class/check кабинета учителя:
верный ответ он берёт на сервере по колонкам course и id.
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
    assert c["topics_kk"] == META["topics_kk"]


@pytest.mark.parametrize("pack", sorted(p.name for p in (ROOT / "courses").iterdir() if (p / "tasks.csv").is_file()))
def test_every_topic_has_kazakh_name(client, pack):
    """Казахская страница не показывает тему по-русски: перевод есть у каждой темы пакета."""
    meta = json.loads((ROOT / "courses" / pack / "course.json").read_text(encoding="utf-8"))
    with open(ROOT / "courses" / pack / "tasks.csv", encoding="utf-8-sig", newline="") as fh:
        used = {r["topic"] for r in csv.DictReader(fh)}
    assert used <= set(meta["topics_kk"]), used - set(meta["topics_kk"])
    for ru, kk in meta["topics_kk"].items():
        assert kk.strip() and kk != ru, (ru, kk)
    tasks = client.get(f"/courses/{pack}/tasks", params={"lang": "kk"}).json()
    assert tasks and all(t["topic_kk"] == meta["topics_kk"][t["topic"]] for t in tasks)


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_tasks_without_answer(client, lang):
    r = client.get(f"/courses/{COURSE}/tasks", params={"lang": lang})
    assert r.status_code == 200
    tasks = r.json()
    assert len(tasks) == sum(row["language"] == lang for row in ROWS)
    for t in tasks:
        assert t["language"] == lang
        assert set(t) == {"id", "subject", "level", "topic", "topic_kk", "language", "task"}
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


def volt_row(lang: str) -> dict:
    """Задача, ответ которой условие просит в вольтах («в вольтах», «вольтпен»)."""
    word = "в вольтах" if lang == "ru" else "вольтпен"
    return next(r for r in ROWS if r["language"] == lang and word in r["task"])


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_answer_in_other_units(client, lang):
    """«2000 мВ» при ответе «2» в вольтах — верно: перевод единиц из app/leak.py."""
    from fractions import Fraction
    row = volt_row(lang)
    volts = Fraction(row["correct_answer"].replace(",", "."))
    mv = volts * 1000
    mv_text = (str(mv.numerator) if mv.denominator == 1 else str(float(mv))).replace(".", ",")
    assert answer(client, row["id"], mv_text + " мВ").json()["correct"] is True
    assert answer(client, row["id"], mv_text + " милливольт").json()["correct"] is True
    kv = str(float(volts / 1000)).replace(".", ",")
    assert answer(client, row["id"], kv + " кВ").json()["correct"] is True
    # другая величина — неверно; число без единицы сравнивается как есть
    assert answer(client, row["id"], mv_text + " мА").json()["correct"] is False
    assert answer(client, row["id"], mv_text).json()["correct"] is False


def test_unit_equal_rules():
    from app.courses_api import unit_equal
    task = "Найдите напряжение на резисторе. Ответ округлите до сотых, в вольтах."
    assert unit_equal("2000 мВ", "2", task)
    assert unit_equal("7468 мВ", "7,47", task)       # точнее округлённого ответа
    assert not unit_equal("7400 мВ", "7,47", task)
    assert not unit_equal("2400 мВ", "2", task)      # целый ответ — только точно
    assert not unit_equal("2000", "2", task)         # без единицы — не сюда
    assert not unit_equal("2000 мВ", "2", "Найдите напряжение.")  # условие не называет единицу
    assert unit_equal("36 км/ч", "10 м/с", "")      # единица в самом верном ответе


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
    # колонки примера класса web/teacher.demo.csv (в нём тоже нет correct_answer), но с course
    # вместо source
    demo_head = (ROOT / "web" / "teacher.demo.csv").read_text(encoding="utf-8-sig").splitlines()[0]
    head = text.splitlines()[0].split(",")
    assert head == ["course"] + [c for c in demo_head.split(",") if c not in ("correct_answer", "source")]
    assert len(rows) == 7
    assert {x["student"] for x in rows} == {"Айгерим"}
    assert {x["course"] for x in rows} == {COURSE}
    assert all(x["id"] in BY_ID for x in rows)


def test_report_has_no_correct_answer(client):
    """Любые id с неверными ответами: в файле нет ни колонки, ни значения верного ответа."""
    rows = [r for r in ROWS if r["is_correct"] == "false"][:40]
    attempts = [{"id": r["id"], "student_answer": "0"} for r in rows
                if r["correct_answer"].strip() not in ("0", "")]
    r = client.post(f"/courses/{COURSE}/report", json={"student": "x", "attempts": attempts})
    assert r.status_code == 200
    text = r.content.decode("utf-8-sig")
    assert "correct_answer" not in text
    for rec in csv.DictReader(io.StringIO(text)):
        cells = [v for k, v in rec.items() if k != "task"]
        assert BY_ID[rec["id"]]["correct_answer"] not in cells, rec["id"]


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


def test_report_other_units_count_in_class_check(client):
    """«… мВ», засчитанный тренажёром, кабинет учителя тоже считает верным."""
    from fractions import Fraction
    row = volt_row("ru")
    mv = Fraction(row["correct_answer"].replace(",", ".")) * 1000
    value = (str(mv.numerator) if mv.denominator == 1 else str(float(mv))).replace(".", ",") + " мВ"
    csv_bytes = client.post(f"/courses/{COURSE}/report", json={
        "attempts": [{"id": row["id"], "student_answer": value}]}).content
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
