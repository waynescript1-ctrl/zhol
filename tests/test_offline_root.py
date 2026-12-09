"""Главная `/` и страницы /web/ открываются без сервера после первого визита.

Один service worker на весь сайт: /sw.js (область «/», app/demo.py), регистрация в web/pwa.js;
прежняя регистрация с областью /web/ снимается после активации новой.
Статическая часть — по коду; браузерная (Playwright, если установлен; иначе пропуск):
сервер останавливается, все пять адресов открываются из кэша без ошибок JS, «Разобрать»
говорит про сервер; сервер снова на том же порту — разбор идёт в сеть, не из кэша."""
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
WEB = ROOT / "web"
PAGES = ["/", "/web/index.html", "/web/practice.html", "/web/teacher.html", "/web/ready.html"]
NET_ERRORS = ("Failed to fetch", "ERR_CONNECTION_REFUSED", "Failed to load resource", "NetworkError")


def test_index_registers_sw():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert '<script src="/web/pwa.js" defer></script>' in html


def test_run_without_samples_says_server_not_answer():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    run = app[app.index('$("runBtn").addEventListener("click"'):]
    run = run[: run.index("const req = buildRequest();")]
    # задач нет (страница из кэша без сервера): повторная загрузка, при неудаче — errNet
    assert '!state.samples.length' in run and "await loadSamples()" in run and 't("errNet")' in run


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Server:
    def __init__(self):
        self.port = _free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.proc = None

    def up(self):
        env = dict(os.environ, TUTOR_BACKEND="rule")
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.server:app", "--port", str(self.port), "--log-level", "warning"],
            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(self.url + "/health", timeout=1)
                return
            except OSError:
                time.sleep(0.2)
        self.down()
        pytest.skip("сервер не поднялся")

    def down(self):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(timeout=10)
            self.proc = None


@pytest.fixture()
def server():
    pytest.importorskip("playwright.sync_api")
    s = _Server()
    s.up()
    try:
        yield s
    finally:
        s.down()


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


PROFILE = ("if(!localStorage.getItem('tutor.profile')){localStorage.setItem('tutor.profile',"
           "JSON.stringify({name:'Айгерім',group:'10 А',goal:'',tone:'dos'}));"
           "localStorage.setItem('tutor.ui','\"%s\"');}")
# web/pwa.js прежней версии: регистрация /web/sw.js с областью /web/
OLD_PWA = ("if ('serviceWorker' in navigator) { window.addEventListener('load', function () {"
           " navigator.serviceWorker.register('/web/sw.js', { scope: '/web/' }).catch(function () {}); }); }")
OLD_ACTIVE = """async () => {
  for (let i = 0; i < 100; i++) {
    const rs = await navigator.serviceWorker.getRegistrations();
    if (rs.some((r) => r.scope.endsWith('/web/') && r.active)) return true;
    await new Promise((z) => setTimeout(z, 100));
  }
  return false;
}"""
SCOPES = "navigator.serviceWorker.getRegistrations().then((rs) => rs.map((r) => r.scope + '|' + !!r.active))"


@pytest.mark.parametrize("lang,w,h,migrate", [("ru", 390, 844, False), ("kk", 1366, 768, True)])
def test_pages_open_offline_and_run_goes_to_network(server, browser, lang, w, h, migrate):
    base = server.url
    ctx = browser.new_context(viewport={"width": w, "height": h})
    ctx.add_init_script(PROFILE % lang)
    external, errors = [], []
    ctx.on("request", lambda r: None if r.url.startswith((base, "data:", "blob:")) else external.append(r.url))
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    try:
        if migrate:  # как у тех, кто открывал прежнюю версию: регистрация /web/sw.js с областью /web/
            ctx.route("**/web/pwa.js", lambda route: route.fulfill(
                status=200, content_type="text/javascript", body=OLD_PWA))
            pg.goto(base + "/web/ready.html")
            assert pg.evaluate(OLD_ACTIVE)
            assert pg.evaluate(SCOPES) == [base + "/web/|true"]
            ctx.unroute("**/web/pwa.js")
        pg.goto(base + "/")
        scopes = []
        for _ in range(60):  # в итоге одна регистрация — с корня
            scopes = pg.evaluate(SCOPES)
            if scopes == [base + "/|true"]:
                break
            pg.wait_for_timeout(300)
        assert scopes == [base + "/|true"]
        for u in PAGES:
            pg.goto(base + u)

        server.down()
        errors.clear()
        for u in PAGES:
            pg.goto(base + u)
            pg.wait_for_timeout(500)
            assert pg.evaluate("!!navigator.serviceWorker.controller"), u
            assert pg.evaluate("document.body.innerText.trim().length") > 200, u  # не белый экран
            bad = [e for e in errors if not any(n in e for n in NET_ERRORS)]
            assert not bad, (u, bad)
            errors.clear()

        pg.goto(base + "/")
        pg.wait_for_timeout(300)
        pg.fill("#studentAnswer", "35")
        pg.click("#runBtn")
        pg.wait_for_timeout(800)
        want = {"ru": "Сервер не ответил", "kk": "Сервер жауап бермеді"}[lang]
        assert want in pg.inner_text("#formError")

        server.up()  # тот же порт — тот же сайт
        tutor = []
        pg.on("response", lambda r: r.url.endswith("/demo/tutor") and tutor.append((r.status, r.from_service_worker)))
        pg.click("#runBtn")
        for _ in range(30):
            if tutor:
                break
            pg.wait_for_timeout(200)
        assert tutor == [(200, False)]
        assert not external
    finally:
        ctx.close()
