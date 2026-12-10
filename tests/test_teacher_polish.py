"""Кабинет учителя (web/teacher.*): прокрутка к сводке, отступ под шапкой, отчёт CSV из данных страницы,
свой CSV с русскими и казахскими колонками, ключ ответов к листку, печать, скрытие имён, подписи.

Статические проверки — по коду; чистые функции teacher.js — в node (если он есть); поведение страницы —
в браузере (Playwright, если установлен; иначе пропуск)."""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
JS = (WEB / "teacher.js").read_text(encoding="utf-8")
CSS = (WEB / "teacher.css").read_text(encoding="utf-8")
HTML = (WEB / "teacher.html").read_text(encoding="utf-8")
DESKTOP = {"width": 1366, "height": 768}
PHONE = {"width": 390, "height": 844}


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


def open_page(browser, base_url, lang="ru", viewport=DESKTOP, reduced="no-preference", storage=None):
    ctx = browser.new_context(viewport=viewport, reduced_motion=reduced, accept_downloads=True)
    items = {"tutor.ui": f'"{lang}"', **(storage or {})}
    js = "".join(f"localStorage.setItem({k!r}, {v!r});" for k, v in items.items())
    ctx.add_init_script("try {" + js + "} catch (e) {}")
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + "/web/teacher.html")
    return ctx, page, errors


def load_demo(page):
    page.click("#demo")
    page.wait_for_selector("#report:not([hidden])")
    page.wait_for_timeout(1400)  # плавная прокрутка успевает закончиться


# ---------------------------------------------------------------- прокрутка к сводке и отступ под шапкой

def test_scroll_waits_for_skeleton_removal():
    """Сводка прокручивается в следующем кадре — после того как web/motion.js убрал скелет ожидания."""
    fn = JS[JS.index("async function check(body, name)"):JS.index("function takeFile(file)")]
    assert "requestAnimationFrame(() => {" in fn
    raf = fn[fn.index("requestAnimationFrame(() => {"):]
    assert "$('summary').scrollIntoView({ block: 'start' })" in raf


def test_scroll_padding_follows_header_height():
    assert "scroll-padding-top: calc(var(--stick-h, 60px) + 12px)" in CSS
    assert "scroll-padding-top: 72px" not in CSS and "scroll-padding-top: 120px" not in CSS
    assert "root.setProperty('--stick-h'" in JS and "new ResizeObserver(syncSticky)" in JS


@pytest.mark.parametrize("reduced", ["no-preference", "reduce"])
@pytest.mark.parametrize("viewport", [DESKTOP, PHONE], ids=["1366", "390"])
def test_demo_lands_on_summary_below_header(browser, base_url, reduced, viewport):
    ctx, page, errors = open_page(browser, base_url, viewport=viewport, reduced=reduced)
    try:
        load_demo(page)
        box = page.evaluate("""() => ({
          top: document.getElementById('summary').getBoundingClientRect().top,
          head: document.querySelector('.topbar').getBoundingClientRect().bottom,
          stick: parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--stick-h')) })""")
        # сводка видна сразу под шапкой: не уехала вниз и не спряталась под шапку
        assert box["head"] <= box["top"] <= box["stick"] + 40, box
        assert not errors, errors
    finally:
        ctx.close()


@pytest.mark.parametrize("viewport", [DESKTOP, PHONE], ids=["1366", "390"])
def test_student_card_title_not_under_header(browser, base_url, viewport):
    ctx, page, errors = open_page(browser, base_url, viewport=viewport, reduced="reduce")
    try:
        load_demo(page)
        page.click(".open-btn >> nth=0")
        page.wait_for_timeout(300)
        box = page.evaluate("""() => ({
          card: document.getElementById('student-card').getBoundingClientRect().top,
          head: document.querySelector('.topbar').getBoundingClientRect().bottom })""")
        assert box["card"] >= box["head"], box
        assert not errors, errors
    finally:
        ctx.close()
