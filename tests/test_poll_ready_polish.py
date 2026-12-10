"""«Готовность к показу» (web/ready.html) и «Вопрос классу» (web/poll.html): поведение для учителя.

Без браузера — по тексту файлов; в браузере (Playwright, если установлен; иначе пропуск) — на
rule-сервере, как его видит учитель: без модели готовность не говорит «Готово к показу».
"""
from __future__ import annotations

import json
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
WEB = ROOT / "web"
READY_JS = (WEB / "ready.js").read_text(encoding="utf-8")


def _dict(js: str, lang: str) -> dict[str, str]:
    start = js.index(f"    {lang}: {{\n")
    end = js.index("\n    }", start)
    return dict(re.findall(r"(\w+):\s*'((?:[^'\\]|\\.)*)'", js[start:end]))


# ---------- без браузера ----------

def test_ready_rule_backend_is_warning_not_ok():
    fn = READY_JS[READY_JS.index("function checkBackend("):READY_JS.index("function checkSamplesAndTutor(")]
    assert "name === 'rule'" in fn and "set('backend', 'warn', 'backend_rule'" in fn
    ru, kk = _dict(READY_JS, "ru"), _dict(READY_JS, "kk")
    assert ru["backend_rule"] == "Модель не подключена: ответы по шаблонам. Для показа запустите модель."
    assert kk["backend_rule"] == "Модель қосылмаған: жауаптар шаблон бойынша. Көрсету үшін модельді іске қосыңыз."
    # итог с предупреждениями — не «Готово к показу»
    for d in (ru, kk):
        assert not d["sum_warn"].startswith(d["sum_ok"]), d["sum_warn"]
    # как запустить модель — цели, которые есть в Makefile
    targets = set(re.findall(r"^([\w-]+):", (ROOT / "Makefile").read_text(encoding="utf-8"), re.M))
    for t in re.findall(r"make ([\w-]+)", ru["backend_rule_fix"] + kk["backend_rule_fix"]):
        assert t in targets, t


# ---------- в браузере ----------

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


def _page(browser, lang="ru", w=1366, h=768):
    ctx = browser.new_context(viewport={"width": w, "height": h})
    ctx.add_init_script("localStorage.setItem('tutor.ui', %s);" % json.dumps(json.dumps(lang)))
    pg = ctx.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    return ctx, pg, errors


def _ready_done(pg):
    pg.wait_for_function("document.getElementById('summary').dataset.state !== 'wait' && !document.getElementById('again').disabled",
                         timeout=30000)


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_ready_without_model_warns(base, browser, lang):
    ctx, pg, errors = _page(browser, lang)
    try:
        pg.goto(base + "/web/ready.html")
        _ready_done(pg)
        row = pg.locator("[data-check=backend]")
        assert row.get_attribute("data-state") == "warn"
        assert pg.get_attribute("#summary", "data-state") == "warn"
        summary = pg.inner_text("#summaryText")
        assert summary != ("Готово к показу" if lang == "ru" else "Көрсетуге дайын")
        assert ("Модель не подключена" if lang == "ru" else "Модель қосылмаған") in row.inner_text()
        assert not row.locator(".ready-fix").is_hidden()
        assert not errors, errors
    finally:
        ctx.close()


def test_ready_with_model_is_ok(base, browser):
    """Сервер с моделью (ответ /demo/info подменён): пункт зелёный, предупреждения о шаблонах нет."""
    ctx, pg, errors = _page(browser, "ru")
    try:
        pg.route("**/demo/info", lambda r: r.fulfill(status=200, content_type="application/json",
                                                     body='{"backend": "llamacpp", "samples": 10}'))
        pg.goto(base + "/web/ready.html")
        _ready_done(pg)
        assert pg.get_attribute("[data-check=backend]", "data-state") == "ok"
        assert "шаблон" not in pg.inner_text("[data-check=backend]")
    finally:
        ctx.close()
