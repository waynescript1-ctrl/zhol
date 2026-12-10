"""Главная без сервера: список задач не пришёл — на его месте «Сервер не ответил» и «Повторить».

Статическая часть — по web/index.html и web/app.js; браузерная (Playwright, если установлен; иначе
пропуск): /demo/info и /demo/samples обрываются, сообщение видно на языке интерфейса (ru и kk),
после «Повторить» с поднятым сервером список заполнен, сообщение скрыто."""
from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_run_reach import base_url, browser  # noqa: F401  (фикстуры)

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")


def test_static_markup_and_handler():
    box = HTML[HTML.index('id="samplesError"') - 60:]
    box = box[: box.index("</div>")]
    assert "hidden" in box and 'data-i18n="errNet"' in box
    assert 'id="samplesRetry"' in box and 'data-i18n="retryNet"' in box
    # сообщение стоит сразу под списком задач
    assert HTML.index('id="sampleSelect"') < HTML.index('id="samplesError"') < HTML.index('id="randomBtn"')
    h = APP[APP.index('$("samplesRetry").addEventListener("click"'):]
    h = h[: h.index("\n  });\n")]
    assert "loadSamples()" in h
    init = APP[APP.index("async function init()"):] if "async function init()" in APP else APP
    assert '$("samplesError").hidden = false' in init


STATE = """() => ({ box: !document.getElementById('samplesError').hidden,
  text: document.querySelector('#samplesError p').textContent,
  btn: document.getElementById('samplesRetry').textContent,
  btnH: document.getElementById('samplesRetry').getBoundingClientRect().height,
  opts: document.querySelectorAll('#sampleSelect option').length })"""


@pytest.mark.parametrize("lang,text,btn", [
    ("ru", "Сервер не ответил. Попробуй ещё раз.", "Повторить"),
    ("kk", "Сервер жауап бермеді. Қайталап көр.", "Қайталау"),
])
def test_retry_when_server_was_down(base_url, browser, lang, text, btn):  # noqa: F811
    pg = browser.new_page(viewport={"width": 390, "height": 844})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    for path in ("**/demo/samples", "**/demo/info"):
        pg.route(path, lambda r: r.abort())
    pg.goto(base_url + "/")
    pg.click(f"#onboarding [data-lang={lang}]")
    pg.fill("#obName", "Айгерим")
    pg.click("#obSubmit")
    pg.wait_for_timeout(300)
    got = pg.evaluate(STATE)
    assert got["box"] and got["opts"] == 0
    assert got["text"] == text and got["btn"] == btn and got["btnH"] >= 44
    pg.unroute("**/demo/samples")
    pg.unroute("**/demo/info")
    pg.click("#samplesRetry")
    pg.wait_for_function("document.querySelectorAll('#sampleSelect option').length > 0")
    got = pg.evaluate(STATE)
    pg.close()
    assert not got["box"]
    assert not errors
