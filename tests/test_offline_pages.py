"""Без сети после первого визита: все страницы из раздела README «Без интернета» открываются из кэша.

Браузерная проверка (Playwright, если установлен; иначе пропуск — как в test_offline_root.py).
Сеть выключается в браузере (context.set_offline), сервер при этом работает: так видно, что
страницы, стили и скрипты берутся из service worker, а не из сети. На каждой странице:
она под управлением service worker, ни один файл /web/ не упал и не пошёл в сеть, нет ошибок JS
(кроме сетевых — для запросов к API), стили применились, текст на нужном языке, нет
горизонтального переполнения, видны главные элементы. Где нужен сервер — понятное сообщение.
"""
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
PAGES = {  # адрес → элемент, который должен быть виден
    "/": "#runBtn",
    "/web/index.html": "#runBtn",
    "/web/practice.html": "#hero-title",
    "/web/teacher.html": "#demo",
    "/web/poll.html": "#pollForm",
    "/web/ready.html": "#ready-title",
}
API = ("/demo/", "/tutor", "/class/", "/courses", "/health")
NET_ERRORS = ("Failed to fetch", "ERR_INTERNET_DISCONNECTED", "Failed to load resource", "NetworkError")
PROFILE = ("if(!localStorage.getItem('tutor.profile')){localStorage.setItem('tutor.profile',"
           "JSON.stringify({name:'Айгерім',group:'10 А',goal:'',tone:'dos'}));"
           "localStorage.setItem('tutor.ui','\"%s\"');}")
MSG = {  # что видит пользователь там, где нужен сервер
    "ru": {"run": "Сервер не ответил", "practice": "Сервер репетитора недоступен",
           "teacher": "Сервер не ответил", "ready": "Сервер не отвечает на /health"},
    "kk": {"run": "Сервер жауап бермеді", "practice": "Репетитор сервері қолжетімсіз",
           "teacher": "Сервер жауап бермеді", "ready": "Сервер /health сұрауына жауап бермейді"},
}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def base():
    pytest.importorskip("playwright.sync_api")
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.server:app", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT, env=dict(os.environ, TUTOR_BACKEND="rule"),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/health", timeout=1)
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
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:  # браузер не установлен
            pytest.skip(f"chromium недоступен: {e}")
        yield br
        br.close()


def _wait_controlled(pg):
    # без регистрации navigator.serviceWorker.ready не завершается — ждём с пределом по времени
    pg.wait_for_function("!!navigator.serviceWorker.controller && navigator.serviceWorker.controller.state === 'activated'",
                         timeout=15000)


class _Watch:
    """Ошибки консоли и запросы одной загрузки страницы."""

    def __init__(self, pg, base):
        self.base, self.errors, self.failed, self.from_net = base, [], [], []
        pg.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        pg.on("pageerror", lambda e: self.errors.append(str(e)))
        pg.on("requestfailed", lambda r: self.failed.append(self._path(r.url)))
        pg.on("response", lambda r: r.from_service_worker or self.from_net.append(self._path(r.url)))

    def _path(self, url):
        return url[len(self.base):] if url.startswith(self.base) else url

    def clear(self):
        self.errors.clear(), self.failed.clear(), self.from_net.clear()

    def problems(self):
        static = lambda p: not p.startswith(API) and not p.startswith("data:")  # noqa: E731
        return {
            "errors": [e for e in self.errors if not any(n in e for n in NET_ERRORS)],
            "failed": [p for p in self.failed if static(p)],
            "not_from_cache": [p for p in self.from_net if static(p)],
        }


@pytest.mark.parametrize("lang", ["ru", "kk"])
@pytest.mark.parametrize("w,h", [(390, 844), (1366, 768)])
def test_pages_open_offline(base, browser, lang, w, h):
    ctx = browser.new_context(viewport={"width": w, "height": h})
    ctx.add_init_script(PROFILE % lang)
    pg = ctx.new_page()
    watch = _Watch(pg, base)
    try:
        pg.goto(base + "/")
        _wait_controlled(pg)
        ctx.set_offline(True)
        for url, key in PAGES.items():
            watch.clear()
            pg.goto(url=base + url)
            pg.wait_for_timeout(700)
            info = pg.evaluate("""() => ({
              ctrl: !!navigator.serviceWorker.controller,
              lang: document.documentElement.lang,
              text: document.body.innerText.trim().length,
              overflow: document.documentElement.scrollWidth - window.innerWidth,
              sheets: [...document.querySelectorAll('link[rel=stylesheet]')].filter((l) => !l.sheet).map((l) => l.href),
              imgs: [...document.images].filter((i) => !i.complete || !i.naturalWidth).map((i) => i.src),
            })""")
            assert info["ctrl"], url
            assert info["lang"] == lang, (url, info["lang"])
            assert info["text"] > 200, url  # не белый экран
            assert info["overflow"] <= 0, (url, info["overflow"])
            assert not info["sheets"] and not info["imgs"], (url, info)
            assert pg.locator(key).first.is_visible(), (url, key)
            assert watch.problems() == {"errors": [], "failed": [], "not_from_cache": []}, url
    finally:
        ctx.close()


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_offline_messages_are_clear(base, browser, lang):
    msg = MSG[lang]
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script(PROFILE % lang)
    pg = ctx.new_page()
    try:
        pg.goto(base + "/")
        _wait_controlled(pg)
        ctx.set_offline(True)

        pg.goto(base + "/")
        pg.fill("#studentAnswer", "35")
        pg.click("#runBtn")
        pg.wait_for_function(f"document.querySelector('#formError').innerText.includes({msg['run']!r})",
                             timeout=10000)
        assert not pg.is_disabled("#runBtn")  # кнопка снова доступна, а не вечная загрузка

        pg.goto(base + "/web/practice.html")
        pg.wait_for_function(f"document.querySelector('#status').innerText.includes({msg['practice']!r})",
                             timeout=10000)

        pg.goto(base + "/web/teacher.html")
        pg.click("#demo")  # демо-журнал — из кэша, проверка класса — запрос к серверу
        pg.wait_for_function(f"document.querySelector('#status').innerText.includes({msg['teacher']!r})",
                             timeout=10000)
        assert not pg.is_disabled("#demo")

        pg.goto(base + "/web/ready.html")
        pg.wait_for_function("document.querySelector('[data-check=server]').dataset.state === 'bad'", timeout=15000)
        assert msg["ready"] in pg.inner_text("[data-check=server]")
    finally:
        ctx.close()


@pytest.mark.parametrize("url", list(PAGES))
def test_first_visit_to_any_page_enables_offline(base, browser, url):
    # первый визит сразу на эту страницу (ссылка от учителя, закладка) — и она уже открывается без сети
    ctx = browser.new_context()
    pg = ctx.new_page()
    try:
        pg.goto(base + url)
        _wait_controlled(pg)
        ctx.set_offline(True)
        pg2 = ctx.new_page()  # с ?offline=1 мимо HTTP-кэша браузера: ответ только из service worker
        resp = pg2.goto(base + url + "?offline=1")
        assert resp is not None and resp.ok and resp.from_service_worker, url
        assert pg2.locator(PAGES[url]).first.is_visible(), url
    finally:
        ctx.close()
