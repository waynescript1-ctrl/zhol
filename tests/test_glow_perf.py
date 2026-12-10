"""«Живое облако» (web/glow.js) не занимает главный поток (Playwright, если установлен; иначе пропуск).

- Холст отдан фоновому потоку (OffscreenCanvas в Worker): контекст WebGL и кадры — там.
- Кадров не больше 30 в секунду.
- Медленные кадры (медиана замера > 8 мс) — облако останавливается на текущем кадре, и решение
  действует на следующих страницах той же вкладки (sessionStorage); быстрые — анимация идёт.
- Без OffscreenCanvas рисуется на странице: тот же замер и та же остановка.
- Скрытая вкладка — ни одного кадра; prefers-reduced-motion — один неподвижный кадр.
Медленный кадр подставляется в браузере: в потоке — подменой времени в ответе потока, на странице —
задержкой readPixels (замер ждёт видеокарту чтением одного пикселя)."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DESKTOP = {"width": 1366, "height": 768}

# Счётчик кадров: в поток уходит сообщение {st}; на странице — вызов drawArrays / ellipse (Canvas2D).
COUNT = """
window.__frames = 0;
(function () {
  if (window.Worker) {
    var pm = Worker.prototype.postMessage;
    Worker.prototype.postMessage = function (m) { if (m && m.st) window.__frames++; return pm.apply(this, arguments); };
  }
  var da = WebGLRenderingContext.prototype.drawArrays;
  WebGLRenderingContext.prototype.drawArrays = function () { window.__frames++; return da.apply(this, arguments); };
})();
"""

# Время кадра, которое «прислал» поток: COST мс вместо настоящего.
WORKER_COST = """
(function () {
  var d = Object.getOwnPropertyDescriptor(Worker.prototype, 'onmessage');
  Object.defineProperty(Worker.prototype, 'onmessage', { configurable: true,
    get: function () { return d.get.call(this); },
    set: function (h) { d.set.call(this, function (e) {
      if (e.data && e.data.done && e.data.cost >= 0) e.data.cost = COST;
      return h.call(this, e);
    }); } });
})();
"""

# Рисование на странице: OffscreenCanvas нет; readPixels (ожидание видеокарты) длится COST мс.
LOCAL_SLOW = """
delete HTMLCanvasElement.prototype.transferControlToOffscreen;
(function () {
  var rp = WebGLRenderingContext.prototype.readPixels;
  WebGLRenderingContext.prototype.readPixels = function () {
    var t = performance.now(); while (performance.now() - t < COST) {}
    return rp.apply(this, arguments);
  };
})();
"""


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
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:  # браузер Playwright не установлен
            pytest.skip(f"chromium: {e}")
        yield br
        br.close()


def _open(browser, url, *scripts, reduced=False):
    ctx = browser.new_context(viewport=DESKTOP, service_workers="block",
                              reduced_motion="reduce" if reduced else "no-preference")
    ctx.add_init_script(COUNT)
    for s in scripts:
        ctx.add_init_script(s)
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.goto(url, wait_until="load")
    pg.wait_for_selector(".glow-canvas[data-mode]", state="attached", timeout=15000)
    return ctx, pg, errors


def _canvas(pg):
    return pg.evaluate("(() => { const c = document.querySelector('.glow-canvas');"
                       " return { mode: c.dataset.mode || '', thread: c.dataset.thread || '', still: c.dataset.still || '' }; })()")


def _frames_in(pg, ms):
    a = pg.evaluate("window.__frames")
    pg.wait_for_timeout(ms)
    return pg.evaluate("window.__frames") - a


@pytest.mark.parametrize("path", ["/", "/web/teacher.html"])
def test_worker_draws_at_most_30_fps(base_url, browser, path):
    ctx, pg, errors = _open(browser, base_url + path, WORKER_COST.replace("COST", "1"))
    c = _canvas(pg)
    assert c["thread"] == "worker" and c["mode"] == "webgl", c
    n = _frames_in(pg, 2000)
    c = _canvas(pg)
    ctx.close()
    assert 4 <= n <= 64, n  # 2 с: не больше 30 кадров в секунду (+ один на границе окна), и анимация идёт
    assert c["still"] == "", c
    assert not errors


def test_slow_frames_stop_on_one_frame_and_stay_stopped(base_url, browser):
    ctx, pg, errors = _open(browser, base_url + "/", WORKER_COST.replace("COST", "20"))
    pg.wait_for_selector(".glow-canvas[data-still='1']", state="attached", timeout=10000)
    assert _frames_in(pg, 1000) == 0
    assert pg.evaluate("sessionStorage.getItem('zhol.glow.still')") == "1"
    # следующая страница той же вкладки: сразу неподвижный кадр, без нового замера
    pg.goto(base_url + "/web/teacher.html", wait_until="load")
    pg.wait_for_selector(".glow-canvas[data-still='1'][data-mode]", state="attached", timeout=10000)
    pg.wait_for_timeout(1000)
    drawn = pg.evaluate("window.__frames")
    ctx.close()
    assert 1 <= drawn <= 2, drawn
    assert not errors


def test_local_renderer_measures_and_stops_too(base_url, browser):
    ctx, pg, errors = _open(browser, base_url + "/", LOCAL_SLOW.replace("COST", "20"))
    c = _canvas(pg)
    assert c["thread"] == "" and c["mode"] == "webgl", c
    pg.wait_for_selector(".glow-canvas[data-still='1']", state="attached", timeout=10000)
    n = _frames_in(pg, 1000)
    ctx.close()
    assert n == 0, n
    assert not errors


def test_local_renderer_fast_frames_keep_animating(base_url, browser):
    ctx, pg, errors = _open(browser, base_url + "/", LOCAL_SLOW.replace("COST", "0"))
    pg.wait_for_timeout(2000)  # замер 33 кадров при 30 fps ≈ 1,1 с
    c = _canvas(pg)
    n = _frames_in(pg, 1000)
    ctx.close()
    assert c["still"] == "", c
    assert 2 <= n <= 32, n
    assert not errors


def test_hidden_tab_draws_nothing(base_url, browser):
    ctx, pg, errors = _open(browser, base_url + "/", WORKER_COST.replace("COST", "1"))
    pg.evaluate("Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });"
                "document.dispatchEvent(new Event('visibilitychange'))")
    pg.wait_for_timeout(200)
    hidden = _frames_in(pg, 1000)
    pg.evaluate("delete document.hidden; document.dispatchEvent(new Event('visibilitychange'))")
    shown = _frames_in(pg, 1000)
    ctx.close()
    assert hidden == 0, hidden
    assert shown > 0
    assert not errors


def test_reduced_motion_one_still_frame(base_url, browser):
    ctx, pg, errors = _open(browser, base_url + "/", reduced=True)
    pg.wait_for_timeout(500)
    drawn = pg.evaluate("window.__frames")
    later = _frames_in(pg, 1500)
    ctx.close()
    assert 1 <= drawn <= 2, drawn
    assert later == 0, later
    assert not errors


def test_worker_does_not_keep_network_busy(base_url, browser):
    """Код потока передаётся адресом data:, не Blob: страница доходит до «сеть свободна» и во второй вкладке."""
    for _ in range(2):
        ctx = browser.new_context(viewport=DESKTOP, service_workers="block")
        pg = ctx.new_page()
        pg.goto(base_url + "/", wait_until="networkidle", timeout=15000)
        thread = pg.evaluate("document.querySelector('.glow-canvas').dataset.thread || ''")
        ctx.close()
        assert thread == "worker"
