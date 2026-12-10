"""Кнопка «Проектор» на телефоне (390×844) и на компьютере (1366×768), ru и kk.

Главная: на телефоне кнопка — в меню «☰» (web/shell.css), как разделы, ученик и тема; при закрытом меню
её не видно, после открытия — строка 44 px с подписью «Проектор». Тренажёр и кабинет учителя:
кнопка-значок 44 px в верхней панели. Режим включается и адресом ?projector=1.
Приветствие главной в режиме проектора: подписи трёх шагов «01/02/03» на одном уровне, даже если
заголовок шага переносится (kk на 390). Анкета ученика на телефоне: кнопки «Рус/Қаз» не ниже 44 px.
Поведение — в браузере (Playwright, если установлен; иначе пропуск)."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1366, "height": 768}
LABEL = "Проектор"          # ru и kk пишутся одинаково (web/phrases.js, projBtn)
ARIA = {"ru": "Режим проектора", "kk": "Проектор режимі"}

BOX = """() => {
  const b = document.getElementById('projBtn');
  if (!b) return null;
  const r = b.getBoundingClientRect();
  return { menu: !!b.closest('#topMenu'), w: r.width, h: r.height, x: r.x, right: r.right,
           text: b.textContent.trim(), aria: b.getAttribute('aria-label') || '',
           pressed: b.getAttribute('aria-pressed'),
           on: document.documentElement.classList.contains('projector'),
           overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth };
}"""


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


def _open(browser, url, viewport, lang):
    pg = browser.new_page(viewport=viewport)
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    # язык и профиль ученика — заранее, чтобы на главной не открывалось первое знакомство
    profile = json.dumps({"name": "Айгерим", "group": "", "goal": "", "tone": "dos"})
    pg.add_init_script(
        "try { localStorage.setItem('tutor.ui', %s); localStorage.setItem('tutor.profile', %s); } catch (e) {}"
        % (json.dumps(json.dumps(lang)), json.dumps(profile)))
    pg.goto(url)
    pg.wait_for_function("document.getElementById('projBtn') && document.documentElement.lang === %s"
                         % json.dumps(lang))
    return pg, errors


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_main_phone_projector_in_menu(base_url, browser, lang):
    pg, errors = _open(browser, base_url + "/", PHONE, lang)
    closed = pg.evaluate(BOX)
    assert closed["menu"]                      # кнопка — в меню «☰», а не потеряна
    assert closed["w"] == 0                    # меню закрыто — кнопки не видно
    pg.click("#menuBtn")
    box = pg.evaluate(BOX)
    assert box["h"] >= 44 and box["w"] >= 44
    assert box["x"] >= 0 and box["right"] <= PHONE["width"]
    assert box["text"] == LABEL and box["aria"].startswith(ARIA[lang])
    assert box["overflow"] <= 0
    pg.click("#projBtn")
    box = pg.evaluate(BOX)
    pg.close()
    assert box["on"] and box["pressed"] == "true"
    assert box["overflow"] <= 0
    assert not errors


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_main_desktop_projector_in_header(base_url, browser, lang):
    pg, errors = _open(browser, base_url + "/", DESKTOP, lang)
    box = pg.evaluate(BOX)
    pg.close()
    assert box["w"] > 0 and box["h"] > 0 and box["right"] <= DESKTOP["width"]
    assert box["text"] == LABEL and box["aria"].startswith(ARIA[lang])
    assert box["overflow"] <= 0
    assert not errors


@pytest.mark.parametrize("page", ["/web/practice.html", "/web/teacher.html"])
@pytest.mark.parametrize("viewport", [PHONE, DESKTOP], ids=["390", "1366"])
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_practice_and_teacher_projector_in_top_bar(base_url, browser, page, viewport, lang):
    pg, errors = _open(browser, base_url + page, viewport, lang)
    box = pg.evaluate(BOX)
    pg.close()
    assert box["w"] > 0 and box["x"] >= 0 and box["right"] <= viewport["width"]
    if viewport is PHONE:
        assert box["w"] >= 44 and box["h"] >= 44
    assert box["aria"].startswith(ARIA[lang])   # значок без подписи: название — в aria-label
    assert box["overflow"] <= 0
    assert not errors


@pytest.mark.parametrize("page", ["/", "/web/practice.html", "/web/teacher.html"])
def test_projector_by_address_on_phone(base_url, browser, page):
    pg, errors = _open(browser, base_url + page + "?projector=1", PHONE, "ru")
    box = pg.evaluate(BOX)
    pg.close()
    assert box["on"] and box["pressed"] == "true"
    assert box["overflow"] <= 0
    assert not errors


STEPS = """() => [...document.querySelectorAll('.hero-steps li')].map((li) => {
  const s = li.querySelector(':scope > span').getBoundingClientRect();
  const m = li.querySelector('small').getBoundingClientRect();
  return [Math.round(s.top), Math.round(s.height), Math.round(m.top)];
})"""


@pytest.mark.parametrize("projector", ["0", "1"])
@pytest.mark.parametrize("viewport", [{"width": 360, "height": 780}, PHONE, DESKTOP], ids=["360", "390", "1366"])
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_welcome_steps_aligned(base_url, browser, lang, viewport, projector):
    pg, errors = _open(browser, base_url + "/?projector=" + projector, viewport, lang)
    pg.locator(".hero-steps li").nth(2).wait_for()
    steps = pg.evaluate(STEPS)
    overflow = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    pg.close()
    assert len(steps) == 3
    assert len({top for top, _, _ in steps}) == 1, steps        # номера и заголовки — с одной высоты
    assert len({cap for _, _, cap in steps}) == 1, steps        # подписи — на одном уровне
    if projector == "1" and viewport["width"] < 640:
        assert len({h for _, h, _ in steps}) == 1, steps        # номер у всех трёх — на своей строке
    assert overflow <= 0
    assert not errors


@pytest.mark.parametrize("viewport", [{"width": 360, "height": 780}, PHONE], ids=["360", "390"])
def test_onboarding_language_buttons_44px_on_phone(base_url, browser, viewport):
    pg = browser.new_page(viewport=viewport)
    errors = []
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.goto(base_url + "/")
    sizes = pg.evaluate("""() => [...document.querySelectorAll('#onboarding .ob-lang button')]
      .map((b) => [b.offsetWidth, b.offsetHeight])""")   # размер без анимации открытия окна
    pg.close()
    assert len(sizes) == 2
    assert all(w >= 44 and h >= 44 for w, h in sizes), sizes
    assert not errors
