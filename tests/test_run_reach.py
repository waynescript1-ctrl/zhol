"""«Разобрать» досягаема на большом экране, Enter в поле ответа = «Разобрать».

Статическая часть — по коду web/app.js. Браузерная (Playwright, если установлен; иначе пропуск):
1280×720 и 1164×654 (это 1280×720 при масштабе 110 %) — после выбора длинной задачи (Fe₂O₃) кнопка
«Разобрать» видна в левой колонке без прокрутки; Enter в пустом поле ответа даёт «Сначала впиши ответ.»
и к /demo/tutor не обращается; Enter с числом запускает разбор; Enter в условии своей задачи
(textarea) — перенос строки."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")


def _block(head: str) -> str:
    body = APP[APP.index(head):]
    return body[: body.index("\n  });\n")]


def test_enter_in_answer_clicks_run():
    h = _block('$("studentAnswer").addEventListener("keydown"')
    assert 'e.key !== "Enter"' in h and "e.isComposing" in h
    assert "e.preventDefault()" in h and '$("runBtn").click()' in h


def test_enter_handler_only_on_answer_field():
    # условие своей задачи — textarea: там Enter остаётся переносом строки
    assert '$("cTask").addEventListener("keydown"' not in APP


def test_reveal_after_pick():
    change = _block('$("sampleSelect").addEventListener("change"')
    assert "revealRun()" in change
    fn = APP[APP.index("function revealRun()"):]
    fn = fn[: fn.index("\n  }\n")]
    assert "isPhone()" in fn  # телефон не трогаем: там кнопка прилипает к низу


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


@pytest.fixture(scope="module")
def browser():
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:  # браузер Playwright не установлен
            pytest.skip(f"chromium: {e}")
        yield br
        br.close()


def _open(browser, base_url, w, h, path="/"):
    pg = browser.new_page(viewport={"width": w, "height": h})
    errors, tutor = [], []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("request", lambda r: "/demo/tutor" in r.url and tutor.append(r.url))
    pg.goto(base_url + path)
    pg.click("#onboarding [data-lang=ru]")
    pg.fill("#obName", "Айгерим")
    pg.click("#obSubmit")
    return pg, errors, tutor


def _fe(pg):
    return pg.evaluate(
        "() => { const o = [...document.querySelectorAll('#sampleSelect option')]"
        ".find((o) => o.textContent.includes('Fe₂O₃')); return o ? o.value : null; }")


RUN_IN_VIEW = """() => {
  const s = document.querySelector('.side').getBoundingClientRect();
  const b = document.getElementById('runBtn').getBoundingClientRect();
  const a = document.getElementById('studentAnswer').getBoundingClientRect();
  const fade = parseFloat(getComputedStyle(document.querySelector('.side')).paddingBottom) || 0;
  return { run: b.top >= s.top && b.bottom <= Math.min(s.bottom - fade, innerHeight),
           answer: a.top >= s.top && a.bottom <= s.bottom };
}"""


@pytest.mark.parametrize("w,h", [(1280, 720), (1366, 768), (1280, 800), (1164, 654)])
def test_run_visible_after_picking_long_task(base_url, browser, w, h):
    pg, errors, _ = _open(browser, base_url, w, h)
    fe = _fe(pg)
    if not fe:
        pg.close()
        pytest.skip("нет задачи Fe₂O₃ в списке")
    pg.select_option("#sampleSelect", fe)
    pg.wait_for_timeout(1200)  # плавная прокрутка + ответ /demo/check («Подставить пример ошибки»)
    got = pg.evaluate(RUN_IN_VIEW)
    pg.close()
    assert got == {"run": True, "answer": True}
    assert not errors


def test_enter_in_answer(base_url, browser):
    pg, errors, tutor = _open(browser, base_url, 1280, 720)
    fe = _fe(pg)
    if fe:
        pg.select_option("#sampleSelect", fe)
    pg.focus("#studentAnswer")
    pg.keyboard.press("Enter")
    pg.wait_for_timeout(300)
    assert pg.text_content("#formError") == "Сначала впиши ответ."
    assert not tutor
    pg.fill("#studentAnswer", "35")
    pg.keyboard.press("Enter")
    pg.locator(".tail.retry-entry input").wait_for(timeout=20000)
    assert len(tutor) == 1
    pg.close()
    assert not errors


def test_enter_in_custom_task_is_newline(base_url, browser):
    pg, errors, tutor = _open(browser, base_url, 1280, 720, "/?teacher=1")  # вкладка учителя
    pg.click("#srcCustom")
    pg.click("#cTask")
    pg.keyboard.type("a")
    pg.keyboard.press("Enter")
    pg.keyboard.type("b")
    assert pg.input_value("#cTask") == "a\nb"
    assert not tutor and pg.text_content("#formError") == ""
    pg.close()
    assert not errors
