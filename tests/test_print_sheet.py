"""Кабинет учителя: «Листок для печати» (web/teacher.*) — статические проверки.

Листок собирает задачи по темам с ошибками из GET /courses/{name}/tasks. Этот API не отдаёт
верных ответов, поэтому и на листке их нет: внизу строка «Ключ ответов у учителя». Сам ключ —
отдельно, по кнопке «Ключ ответов (только учителю)» и отдельной страницей (tests/test_answer_key.py).
"""
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.server import app

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
HTML = (WEB / "teacher.html").read_text(encoding="utf-8")
JS = (WEB / "teacher.js").read_text(encoding="utf-8")
CSS = (WEB / "teacher.css").read_text(encoding="utf-8")

KEYS = ("sheet_open", "sheet_title", "sheet_topics", "sheet_date", "sheet_name", "sheet_answer",
        "sheet_key", "sheet_loading", "sheet_src", "sheet_near", "sheet_no_weak", "sheet_no_tasks",
        "sheet_err", "log_sheet")


def _block(lang):
    start = JS.index("\n    " + lang + ": {")
    return JS[start:JS.index("\n    },", start)]


def test_button_and_sheet_in_html():
    assert re.search(r'<button[^>]*id="sheet-open"[^>]*data-i18n="sheet_open"', HTML)
    assert 'id="sheet"' in HTML and 'id="sheet-body"' in HTML
    assert 'id="sheet-print"' in HTML and 'id="sheet-close"' in HTML
    assert 'aria-labelledby="sheet-title"' in HTML and 'id="sheet-title"' in HTML


def test_strings_ru_kk():
    ru, kk = _block("ru"), _block("kk")
    for k in KEYS:
        assert re.search(r"\b" + k + r": '", ru), f"ru: нет {k}"
        assert re.search(r"\b" + k + r": '", kk), f"kk: нет {k}"
    assert "sheet_open: 'Листок для печати'" in ru
    assert "sheet_open: 'Басып шығаруға арналған парақ'" in kk
    assert "sheet_key: 'Ключ ответов у учителя.'" in ru
    assert "sheet_key: 'Жауаптар кілті мұғалімде.'" in kk


def test_print_css():
    m = re.search(r"@media print \{\s*@page \{[^}]*A4", CSS)
    assert m, "нет @page A4 в @media print"
    tail = CSS[m.start():]
    assert "body.sheet-open > *:not(#sheet)" in tail
    assert "color: #000" in tail and "background: #fff" in tail


def test_sheet_uses_tasks_api_and_print():
    assert "/courses/" in JS and "/tasks?lang=" in JS
    assert "window.print()" in JS
    assert "weakTopics(planInput())" in JS
    assert "sheet_no_weak" in JS and "sheet_no_tasks" in JS


def test_sheet_code_has_no_answers():
    start = JS.index("// ---------- Листок для печати ----------")
    code = JS[start:JS.index("function closeSheet", start)]
    for bad in ("correct_answer", "answer_key", ".answer", "student_answer"):
        assert bad not in code, bad
    # на листке только условие задачи и пустые строки
    assert "esc(x.task)" in code and "sheet-lines" in code


def test_tasks_api_has_no_answer():
    c = TestClient(app)
    courses = c.get("/courses").json()
    assert courses
    for course in courses:
        for lang in ("ru", "kk"):
            r = c.get(f"/courses/{course['name']}/tasks", params={"lang": lang})
            assert r.status_code == 200
            for task in r.json():
                assert not any("answer" in k for k in task), task.keys()
