"""Пример класса без верных ответов в браузере и kk-отчёт класса (POST /class/check?format=csv)."""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.classroom import DEMO_ANSWERS, LABELS, REPORT_NAME, topic_names_kk

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DEMO = WEB / "teacher.demo.csv"


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


def demo_rows() -> list[dict]:
    return list(csv.DictReader(io.StringIO(DEMO.read_text(encoding="utf-8"))))


def post(client, body: bytes, **params):
    return client.post("/class/check", content=body, params=params,
                       headers={"Content-Type": "text/csv"})


def test_static_demo_has_no_correct_answer_column(client):
    r = client.get("/web/teacher.demo.csv")
    assert r.status_code == 200
    head = r.text.splitlines()[0].split(",")
    assert "correct_answer" not in head and {"source", "id"} <= set(head)


def test_demo_checked_like_with_answers(client):
    """Сервер подставляет ответ по source=check и id: итог тот же, что с колонкой correct_answer."""
    rows = demo_rows()
    with_answers = [dict(r, correct_answer=DEMO_ANSWERS[r["id"]]) for r in rows]
    a = post(client, DEMO.read_bytes()).json()
    b = client.post("/class/check", json=with_answers).json()
    assert a["summary"]["checked"] == len(rows) == b["summary"]["checked"]
    assert [x["correct"] for x in a["rows"]] == [x["correct"] for x in b["rows"]]
    assert any(x["correct"] for x in a["rows"]) and not all(x["correct"] for x in a["rows"])


def test_demo_response_has_no_correct_answer(client):
    data = post(client, DEMO.read_bytes()).json()
    for item in data["rows"]:
        assert "correct_answer" not in item


@pytest.mark.parametrize("rec", [
    {"source": "check", "id": "999999", "task": "x", "student_answer": "1"},
    {"source": "other", "id": "2", "task": "x", "student_answer": "1"},
    {"id": "2", "task": "x", "student_answer": "1"},
])
def test_unknown_source_or_id_is_skipped(client, rec):
    item = client.post("/class/check", json=[rec]).json()["rows"][0]
    assert item["status"] == "skipped" and item["reason"] == "empty"


def test_given_correct_answer_wins_over_source(client):
    rec = {"source": "check", "id": "2", "task": "x", "correct_answer": "42", "student_answer": "42"}
    assert client.post("/class/check", json=[rec]).json()["rows"][0]["correct"] is True


def test_kk_labels():
    kk = LABELS["kk"]
    assert kk["task"] == "Есеп"
    assert kk["reason_empty"] == "есеп немесе дұрыс жауап бос"
    assert not any("тапсырма" in str(v).lower() for v in kk.values())


def test_topic_names_from_cabinet_dictionary():
    """Словарь тем — тот же, что у кабинета (web/phrases.js) плюс topics_kk пакетов: все пары."""
    js = (WEB / "phrases.js").read_text(encoding="utf-8")
    block = js[js.index("window.TOPIC_KK = {"):js.index("\n};", js.index("window.TOPIC_KK = {"))]
    pairs = re.findall(r'^\s*"([^"]+)":\s*"([^"]+)"', block, re.M)
    names = topic_names_kk()
    assert pairs and all(names[ru] == kk for ru, kk in pairs if ru not in course_topics())
    assert course_topics().items() <= names.items()
    # у каждой темы примера класса есть казахское название
    assert {r["topic"] for r in demo_rows()} <= set(names)


def course_topics() -> dict:
    import json
    out = {}
    for p in sorted((ROOT / "courses").glob("*/course.json")):
        out.update(json.loads(p.read_text(encoding="utf-8")).get("topics_kk") or {})
    return out


@pytest.mark.parametrize("ui", ["ru", "kk"])
def test_report_file_name(client, ui):
    r = post(client, DEMO.read_bytes(), format="csv", sep="semicolon", ui_lang=ui)
    assert r.status_code == 200
    assert f'filename="{REPORT_NAME[ui]}"' in r.headers["content-disposition"]
    assert REPORT_NAME["kk"] == "synyp-qorytyndysy.csv"


def test_cabinet_saves_kk_report_under_same_name():
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    assert "'synyp-qorytyndysy'" in js and "synyp-esebi" not in js


def test_kk_report_topics_in_kazakh(client):
    rows = demo_rows()
    r = post(client, DEMO.read_bytes(), format="csv", sep="semicolon", ui_lang="kk")
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
    head = table[0]
    assert "Есеп" in head and "Тапсырма" not in head
    col = head.index("Тақырып")
    names = topic_names_kk()
    assert [line[col] for line in table[1:1 + len(rows)]] == [names[x["topic"]] for x in rows]
    # сводка по темам — тоже по-казахски
    start = next(i for i, line in enumerate(table) if line and line[0] == "Тақырыптар бойынша")
    block = []
    for line in table[start + 2:]:
        if not line or not line[0]:
            break
        block.append(line[0])
    assert block and set(block) <= {names[x["topic"]] for x in rows}
    cells = {c for line in table for c in line}
    assert not cells & {x["topic"] for x in rows}


def test_ru_report_topics_unchanged(client):
    rows = demo_rows()
    r = post(client, DEMO.read_bytes(), format="csv", ui_lang="ru")
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    col = table[0].index("Тема")
    assert [line[col] for line in table[1:1 + len(rows)]] == [x["topic"] for x in rows]


def test_kk_report_unknown_topic_kept(client):
    rec = {"task": "2+2", "correct_answer": "4", "student_answer": "5", "topic": "своя тема"}
    r = client.post("/class/check?format=csv&ui_lang=kk", json=[rec])
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert table[1][table[0].index("Тақырып")] == "своя тема"
