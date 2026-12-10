"""«Задача учителя»: верный ответ учителя живёт только в памяти страницы.

Статическая часть — по коду web/app.js. Браузерная часть (Playwright, если установлен) проходит
сценарий: условие, ответ учителя 4242, неверный ответ ученика → разбор → перезагрузка посреди
задачи → задача прервана, форма просит ответ заново; ни в sessionStorage, ни в localStorage,
ни в DOM ответа учителя нет."""
from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
SECRET = "4242"


def test_task_record_has_no_correct_field():
    start = APP[APP.index("function startTask(req)"):]
    start = start[: start.index("\n  }\n")]
    assert not re.search(r"\bcorrect\s*:", start), "верный ответ не кладём в запись задачи (она идёт в sessionStorage)"
    assert "customCorrect.set(" in start


def test_request_takes_correct_from_memory():
    assert "correct: correctOf(x)" in APP
    assert "const customCorrect = new WeakMap()" in APP
    # запись старого вида (с полем correct) чистится при чтении
    assert 'delete x.correct' in APP


def test_reload_marks_teacher_task_interrupted():
    restore = APP[APP.index("function restoreSheet()"):]
    restore = restore[: restore.index("\n  }\n")]
    assert "if (!correctOf(x))" in restore and 'x.status = "interrupted"' in restore
    assert 't("errReCorrect")' in restore


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def base_url():
    pytest.importorskip("playwright.sync_api")
    port = _free_port()
    env = dict(os.environ, TUTOR_BACKEND="rule")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.server:app", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        else:
            pytest.skip("сервер не поднялся")
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)


DUMP = """() => {
  const s = [];
  for (const a of [sessionStorage, localStorage]) for (let i = 0; i < a.length; i++) s.push(a.key(i) + '=' + a.getItem(a.key(i)));
  const vals = [...document.querySelectorAll('input, textarea')].map((e) => e.value).join(' ');
  return { store: s.join('\\n'), dom: document.documentElement.outerHTML + ' ' + vals };
}"""


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_teacher_answer_not_stored(base_url, lang):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:  # браузер Playwright не установлен
            pytest.skip(f"chromium: {e}")
        ctx = br.new_context(viewport={"width": 390, "height": 844})
        ctx.add_init_script(
            "try{if(!sessionStorage.getItem('__i')){sessionStorage.setItem('__i','1');"
            f"localStorage.setItem('tutor.ui',JSON.stringify('{lang}'))}}}}catch(e){{}}"
        )
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(base_url + "/?teacher=1")  # «Задача учителя» — только в режиме учителя
        pg.fill("#obName", "Айгерим")
        pg.click("#obSubmit")
        pg.click("#srcCustom")
        pg.select_option("#cSubject", index=1)
        pg.fill("#cTask", "4000 + 242 = ?")
        pg.fill("#cCorrect", SECRET)
        pg.fill("#studentAnswer", "4300")
        pg.click("#runBtn")
        pg.locator(".tail.retry-entry input").wait_for(timeout=20000)
        d = pg.evaluate(DUMP)
        assert SECRET not in d["store"]
        assert SECRET not in d["dom"]

        pg.reload()
        pg.wait_for_function("document.getElementById('formError').textContent.length > 0", timeout=10000)
        d = pg.evaluate(DUMP)
        assert SECRET not in d["store"] and SECRET not in d["dom"]
        statuses = pg.evaluate("JSON.parse(sessionStorage.getItem('tutor.lesson')).tasks.map((x) => x.status)")
        assert statuses == ["interrupted"]
        assert pg.input_value("#cTask") == "4000 + 242 = ?"
        assert not errors
        br.close()
