"""Ключ ответов к листку для печати: POST /courses/answer-key (app/courses_api.py) и кнопка в кабинете.

Верные ответы отдаются только к названным задачам (не больше KEY_MAX) и только запросом с компьютера,
где запущен сервер: адрес клиента 127.x/::1 или адрес страницы localhost. С телефона ученика по адресу
школьной сети — 403. Список задач GET /courses/{name}/tasks ответов по-прежнему не содержит."""
from __future__ import annotations

import csv
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.courses_api import KEY_MAX
from app.server import app

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
JS = (WEB / "teacher.js").read_text(encoding="utf-8")
HTML = (WEB / "teacher.html").read_text(encoding="utf-8")
CSS = (WEB / "teacher.css").read_text(encoding="utf-8")
URL = "/courses/answer-key"


@pytest.fixture(scope="module")
def local():
    with TestClient(app, base_url="http://localhost") as c:
        yield c


@pytest.fixture(scope="module")
def remote():
    with TestClient(app, base_url="http://192.168.1.20:8000") as c:
        yield c


def answers(course: str) -> dict[str, str]:
    with open(ROOT / "courses" / course / "tasks.csv", encoding="utf-8-sig", newline="") as fh:
        return {r["id"]: r["correct_answer"].strip() for r in csv.DictReader(fh) if (r.get("task") or "").strip()}


def test_only_named_tasks(local):
    course = local.get("/courses").json()[0]["name"]
    tasks = local.get(f"/courses/{course}/tasks", params={"lang": "ru"}).json()[:3]
    r = local.post(URL, json={"tasks": [{"course": course, "id": x["id"]} for x in tasks]})
    assert r.status_code == 200
    got = r.json()
    assert [k["id"] for k in got] == [x["id"] for x in tasks]
    truth = answers(course)
    assert all(k["correct_answer"] == truth[k["id"]] and k["course"] == course for k in got)
    assert all(set(k) == {"course", "id", "correct_answer"} for k in got)


def test_unknown_and_duplicate_skipped(local):
    course = local.get("/courses").json()[0]["name"]
    tid = local.get(f"/courses/{course}/tasks").json()[0]["id"]
    r = local.post(URL, json={"tasks": [{"course": course, "id": tid}, {"course": course, "id": tid},
                                        {"course": course, "id": "no-such-id"},
                                        {"course": "../data", "id": "1"}, {"course": "nope", "id": tid}]})
    assert r.status_code == 200 and [k["id"] for k in r.json()] == [tid]


def test_limit(local):
    course = local.get("/courses").json()[0]["name"]
    r = local.post(URL, json={"tasks": [{"course": course, "id": str(i)} for i in range(KEY_MAX + 1)]})
    assert r.status_code == 422
    assert local.post(URL, json={"tasks": []}).json() == []


@pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1:8000", "[::1]:8000", "LOCALHOST"])
def test_local_host_header_allowed(host):
    with TestClient(app) as c:  # клиент TestClient — не 127.0.0.1: решает адрес страницы
        assert c.post(URL, json={"tasks": []}, headers={"host": host}).status_code == 200


def test_school_network_refused(remote):
    course = remote.get("/courses").json()[0]["name"]
    tid = remote.get(f"/courses/{course}/tasks").json()[0]["id"]
    r = remote.post(URL, json={"tasks": [{"course": course, "id": tid}]})
    assert r.status_code == 403 and "correct_answer" not in r.text
    assert answers(course)[tid] not in r.text


def test_tasks_list_still_without_answers(local):
    for course in local.get("/courses").json():
        for task in local.get(f"/courses/{course['name']}/tasks").json():
            assert not any("answer" in k for k in task)


def test_key_only_in_teacher_cabinet():
    """Ключ запрашивает только кабинет учителя — по кнопке; страницы ученика его не знают."""
    for name in ("app.js", "practice.js", "class.js", "index.html", "practice.html"):
        assert "answer-key" not in (WEB / name).read_text(encoding="utf-8"), name
    assert JS.count("'/courses/answer-key'") == 1
    fn = JS[JS.index("async function toggleSheetKey()"):JS.index("function printSheetKey()")]
    assert "fetch('/courses/answer-key'" in fn
    assert "$('sheet-key-open').addEventListener('click', toggleSheetKey)" in JS
    assert re.search(r'<button[^>]*id="sheet-key-open"[^>]*data-i18n="key_open"', HTML)
    assert re.search(r'<section[^>]*id="sheet-key-box"[^>]*hidden', HTML)


def test_key_printed_on_its_own_page_and_not_with_sheet():
    tail = CSS[CSS.index("/* ---------- Ключ ответов к листку"):]
    assert "#sheet .sheet-key-box {\n    display: none !important;" in tail
    assert "body.print-key #sheet .sheet-page {\n    display: none !important;" in tail
    assert "body.print-key #sheet .sheet-key-box:not([hidden])" in tail
    # обычная «Печать» листка снимает режим ключа; ключ закрывается вместе с листком
    assert "document.body.classList.remove('print-key'); log('log_print'); window.print();" in JS
    close = JS[JS.index("function closeSheet()"):]
    assert "resetSheetKey();" in close[:close.index("\n  }\n")]


def test_key_texts_ru_kk():
    from tests.test_teacher_page import dictionaries
    d = dictionaries()
    keys = {"key_open", "key_title", "key_print", "key_loading", "key_err", "key_local", "key_none", "log_print_key"}
    assert keys <= d["ru"] & d["kk"]
    assert "key_open: 'Ключ ответов (только учителю)'" in JS
    assert "key_open: 'Жауаптар кілті (тек мұғалімге)'" in JS
