"""Доступность: фокус, контраст и подписи в браузере (Playwright, если установлен; иначе пропуск).

- Тренажёр: после последней подсказки фокус не теряется (на «Попробовать ещё раз» или на поле ответа);
  подсказки в пустых полях — не ниже 4.5:1; вердикт и новые подсказки — в постоянной скрытой role=status.
- «Итог класса»: нули в таблице «По ученикам» читаемы (не ниже 4.5:1) и тише остальных чисел.
- Главная, тёмная тема: строка «Офлайн · ҚАЗ / РУС» на облаке — не ниже 4.5:1 на каждом пикселе фона.
- «Карта ошибок»: контур фокуса клетки — не ниже 3:1 к любой ступени шкалы, в обеих темах.
- Кнопка темы (web/theme.js): постоянная подпись, состояние — в aria-pressed.
- Показ /?tour=1: у кнопки выхода есть имя и на телефоне; после выхода фокус — на выборе задачи.
Контраст считается по вычисленным стилям (computed style) по формуле WCAG; цвета с прозрачностью
накладываются на фон под элементом."""
from __future__ import annotations

import base64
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
DESKTOP = {"width": 1366, "height": 768}
PHONE = {"width": 390, "height": 844}

# Цвет → [r, g, b, a]; фон элемента — наложение непрозрачных и полупрозрачных фонов предков;
# контраст — по WCAG 2.x. Строка вставляется в начало функций page.evaluate.
LUM = r"""
const parse = (c) => {
  let m = c.match(/^rgba?\(([^)]+)\)/);
  if (m) { const p = m[1].split(/[\s,\/]+/).filter(Boolean).map(parseFloat); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; }
  m = c.match(/^color\(srgb ([^)]+)\)/);
  if (m) { const p = m[1].split(/[\s\/]+/).filter(Boolean).map(parseFloat); return [p[0] * 255, p[1] * 255, p[2] * 255, p.length > 3 ? p[3] : 1]; }
  return null;
};
const blend = (t, b) => { const a = t[3]; return [t[0] * a + b[0] * (1 - a), t[1] * a + b[1] * (1 - a), t[2] * a + b[2] * (1 - a), 1]; };
const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
const ratio = (x, y) => { const a = lum(x), b = lum(y); return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); };
const bgOf = (el) => {
  const L = []; let e = el;
  while (e && e.nodeType === 1) { const c = parse(getComputedStyle(e).backgroundColor); if (c && c[3] > 0) { L.push(c); if (c[3] >= 1) break; } e = e.parentElement; }
  let b = [255, 255, 255, 1]; for (let i = L.length - 1; i >= 0; i--) b = blend(L[i], b); return b;
};
const fgOn = (c, bg) => (c[3] < 1 ? blend(c, bg) : c);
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


def _open(browser, url, *, lang="ru", theme="light", viewport=DESKTOP, extra=None):
    """Новая вкладка: язык, тема и ключи localStorage — до первой загрузки страницы."""
    ctx = browser.new_context(viewport=viewport, reduced_motion="reduce")
    store = {"tutor.ui": json.dumps(lang), "tutor.theme": theme, "tutor.obSkipped": "true", **(extra or {})}
    ctx.add_init_script(
        "try { if (!sessionStorage.getItem('__a11y')) { var s = %s; for (var k in s) localStorage.setItem(k, s[k]);"
        " sessionStorage.setItem('__a11y', '1'); } } catch (e) {}" % json.dumps(store))
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.goto(url, wait_until="networkidle")
    pg.wait_for_function("document.documentElement.lang === %s" % json.dumps(lang))
    return ctx, pg, errors


def _active(pg) -> str:
    return pg.evaluate("document.activeElement ? (document.activeElement.id || document.activeElement.tagName) : ''")


# ---------------------------------------------------------------- тренажёр: фокус после подсказок

def _wrong_answer(pg):
    pg.fill("#answer", "1")
    pg.click("#check")
    pg.wait_for_selector("#feedback:not([hidden])")


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_practice_last_hint_moves_focus_to_retry(base_url, browser, lang):
    ctx, pg, errors = _open(browser, base_url + "/web/practice.html", lang=lang)
    _wrong_answer(pg)
    assert _active(pg) == "next-hint"           # после неверного ответа — «Следующая подсказка»
    for _ in range(10):
        if pg.is_hidden("#next-hint"):
            break
        pg.keyboard.press("Enter")              # открывает подсказку кнопкой в фокусе
    assert pg.is_hidden("#next-hint")
    focus = _active(pg)
    ctx.close()
    assert focus == "retry"                     # не BODY: фокус не потерян
    assert not errors


def test_practice_last_hint_after_retry_focuses_answer(base_url, browser):
    ctx, pg, errors = _open(browser, base_url + "/web/practice.html")
    _wrong_answer(pg)
    assert pg.is_visible("#next-hint")
    pg.click("#retry")                          # «Попробовать ещё раз» скрывается, поле ответа открыто
    for _ in range(10):
        if pg.is_hidden("#next-hint"):
            break
        pg.focus("#next-hint")
        pg.keyboard.press("Enter")
    focus = _active(pg)
    ctx.close()
    assert focus == "answer"
    assert not errors


# ---------------------------------------------------------------- «Итог класса»: нули в таблице

ZEROS = """() => {""" + LUM + """
  const z = [...document.querySelectorAll('.class-table td.zero')];
  const n = document.querySelector('.class-table td.num:not(.zero)');
  return { count: z.length,
           ratios: z.map((e) => { const bg = bgOf(e); return ratio(fgOn(parse(getComputedStyle(e).color), bg), bg); }),
           zeroWeight: z.length ? +getComputedStyle(z[0]).fontWeight : 0,
           numWeight: n ? +getComputedStyle(n).fontWeight : 0 };
}"""


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_class_summary_zeros_readable(base_url, browser, theme):
    ctx, pg, errors = _open(browser, base_url + "/", theme=theme)
    pg.fill("#studentAnswer", "5")
    pg.click("#runBtn")
    pg.wait_for_selector("#dialog .tail .next", timeout=8000)
    pg.click("#lessonBtn")
    pg.click("#classOpenLesson")
    pg.wait_for_selector(".class-table td.zero")
    res = pg.evaluate(ZEROS)
    ctx.close()
    assert res["count"] > 0
    assert min(res["ratios"]) >= 4.5, res          # читаемо: AA для обычного текста
    assert res["zeroWeight"] < res["numWeight"]    # и тише остальных чисел
    assert not errors


# ---------------------------------------------------------------- главная, тёмная тема: «Офлайн · ҚАЗ / РУС» на облаке

def _ratio(a, b) -> float:
    def lum(c):
        f = [(v / 255 / 12.92) if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c[:3]]
        return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]
    x, y = lum(a), lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def _over(top, bottom):
    a = top[3]
    return [top[i] * a + bottom[i] * (1 - a) for i in range(3)]


# Самый яркий пиксель «живого облака» (web/glow.js, шейдер): цвет — «lite» (.561, .706, 1), смешанный
# с прожилками (.93, .96, 1) не больше чем на 0,6; непрозрачность не больше 0,9; под холстом — лист #0F1013.
_LITE, _VEIN = (0.561, 0.706, 1.0), (0.93, 0.96, 1.0)
GLOW_MAX = _over([255 * (l * 0.4 + v * 0.6) for l, v in zip(_LITE, _VEIN)] + [0.9], (15, 16, 19))

STATUS = """() => {""" + LUM + """
  const e = document.querySelector('.hero .hero-status');
  const cs = getComputedStyle(e);
  return { glowDark: e.parentElement.classList.contains('glow-dark'), color: parse(cs.color), bg: parse(cs.backgroundColor) };
}"""

PIX_MIN = """async ([src, fg]) => {""" + LUM + """
  const img = new Image(); img.src = src; await img.decode();
  const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
  const x = c.getContext('2d'); x.drawImage(img, 0, 0);
  const d = x.getImageData(0, 0, c.width, c.height).data;
  let min = 99;
  for (let i = 0; i < d.length; i += 4) min = Math.min(min, ratio(fg, [d[i], d[i + 1], d[i + 2]]));
  return min;
}"""


@pytest.mark.parametrize("viewport", [DESKTOP, PHONE], ids=["1366", "390"])
def test_hero_status_contrast_on_dark_glow(base_url, browser, viewport):
    ctx, pg, errors = _open(browser, base_url + "/", theme="dark", viewport=viewport)
    pg.wait_for_selector(".hero.glow-dark .hero-status")
    pg.locator(".hero .hero-status").scroll_into_view_if_needed()
    st = pg.evaluate(STATUS)
    # 1) по вычисленным стилям: текст на плашке, лежащей на самом ярком пикселе облака
    assert st["bg"] and st["bg"][3] > 0, st
    assert _ratio(st["color"], _over(st["bg"], GLOW_MAX)) >= 4.5, st
    # 2) по пикселям: текст прозрачный, каждый пиксель фона под строкой — не ниже 4.5:1 к цвету текста
    pg.add_style_tag(content=".hero .hero-status { color: transparent !important; }"
                             " .hero .hero-status::before { visibility: hidden; }")
    png = pg.locator(".hero .hero-status").screenshot()
    low = pg.evaluate(PIX_MIN, ["data:image/png;base64," + base64.b64encode(png).decode(), st["color"]])
    ctx.close()
    assert low >= 4.5, low
    assert not errors


# ---------------------------------------------------------------- тренажёр: подсказки в пустых полях

PLACEHOLDERS = """() => {""" + LUM + """
  return ['answer', 'student'].map((id) => {
    const e = document.getElementById(id);
    const ph = getComputedStyle(e, '::placeholder');
    const c = parse(ph.color); c[3] *= +ph.opacity;
    const bg = bgOf(e);
    return { id, text: e.placeholder, ratio: ratio(fgOn(c, bg), bg) };
  });
}"""


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_practice_placeholder_contrast(base_url, browser, theme, lang):
    ctx, pg, errors = _open(browser, base_url + "/web/practice.html", lang=lang, theme=theme)
    pg.wait_for_selector("#answer:not([disabled])")
    res = pg.evaluate(PLACEHOLDERS)
    ctx.close()
    for r in res:
        assert r["text"], r                      # подсказка есть
        assert r["ratio"] >= 4.5, r
    assert not errors


# ---------------------------------------------------------------- тренажёр: вердикт озвучивается

LIVE = """() => {
  const e = document.getElementById('fb-live');
  if (!e) return null;
  const cs = getComputedStyle(e), r = e.getBoundingClientRect();
  return { role: e.getAttribute('role'), live: e.getAttribute('aria-live'), hidden: e.hidden || cs.display === 'none'
             || cs.visibility === 'hidden' || !!e.closest('[hidden], [aria-hidden="true"]'),
           w: r.width, h: r.height, text: e.textContent,
           feedbackLive: document.getElementById('feedback').getAttribute('aria-live'),
           insideFeedback: !!e.closest('#feedback') };
}"""
VERDICT = {"ru": "Пока неверно", "kk": "Әзірге дұрыс емес"}


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_practice_verdict_in_permanent_status(base_url, browser, lang):
    ctx, pg, errors = _open(browser, base_url + "/web/practice.html", lang=lang)
    pg.wait_for_selector("#answer:not([disabled])")
    before = pg.evaluate(LIVE)
    # область есть в дереве доступности ещё до ответа: не hidden, не внутри скрытого #feedback
    assert before and before["role"] == "status" and before["live"] == "polite"
    assert not before["hidden"] and not before["insideFeedback"]
    assert before["w"] <= 1 and before["h"] <= 1          # визуально скрыта
    assert before["text"] == ""
    assert before["feedbackLive"] is None                  # одна живая область — без двойной озвучки
    _wrong_answer(pg)
    pg.wait_for_function("document.getElementById('fb-live').textContent.length > 0")
    text = pg.evaluate("document.getElementById('fb-live').textContent")
    assert text.startswith(VERDICT[lang]), text
    assert pg.evaluate("document.getElementById('diagnosis').textContent") in text
    # следующая подсказка — диктору только она
    hint_n = pg.evaluate("document.querySelectorAll('#hints li').length")
    pg.click("#next-hint")
    pg.wait_for_function("document.querySelectorAll('#hints li').length > %d" % hint_n)
    new_hint = pg.evaluate("[...document.querySelectorAll('#hints li')].pop().textContent")
    pg.wait_for_function("document.getElementById('fb-live').textContent.length > 0")
    text = pg.evaluate("document.getElementById('fb-live').textContent")
    assert text.startswith(new_hint[:20]) and VERDICT[lang] not in text, text
    # новая задача — область очищается
    pg.click("#skip")
    pg.wait_for_function("document.getElementById('fb-live').textContent === ''")
    ctx.close()
    assert not errors


# ---------------------------------------------------------------- «Карта ошибок» в кабинете: фокус на синих клетках

FOCUS_RING = """() => {""" + LUM + """
  // на компьютере контур рисует кнопка с числом, на телефоне — вся плитка (td)
  const a = document.activeElement, td = a.closest('td');
  const host = getComputedStyle(td).outlineStyle !== 'none' ? td : a, cs = getComputedStyle(host);
  const ring = parse(cs.outlineColor);
  const m = cs.boxShadow.match(/(rgba?\\([^)]+\\)|color\\([^)]+\\))/);
  const inner = m ? parse(m[1]) : null;
  // все ступени шкалы и клетки без заливки: контур должен отличаться от каждой
  const cells = {};
  document.querySelectorAll('.errmap td.em-cell').forEach((td) => {
    const lvl = (td.className.match(/em-l\\d|em-zero|em-sum/) || ['em-l0'])[0];
    if (!(lvl in cells)) { const bg = bgOf(td); cells[lvl] = ratio(fgOn(ring, bg), bg); }
  });
  const cellBg = bgOf(td);
  return { fv: a.matches(':focus-visible'), cls: td.className, host: host === td ? 'td' : 'button', style: cs.outlineStyle,
           width: parseFloat(cs.outlineWidth), cells,
           innerVsRing: inner ? ratio(fgOn(inner, cellBg), fgOn(ring, cellBg)) : 0 };
}"""


@pytest.mark.parametrize("viewport", [DESKTOP, PHONE], ids=["1366", "390"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_errmap_cell_focus_ring_contrast(base_url, browser, theme, viewport):
    ctx, pg, errors = _open(browser, base_url + "/web/teacher.html", theme=theme, viewport=viewport)
    pg.click("#demo")
    cell = pg.locator(".errmap .em-l4 button.em-n").first
    cell.wait_for()
    cell.focus()
    pg.keyboard.press("Shift+Tab")              # фокус с клавиатуры — для :focus-visible
    pg.keyboard.press("Tab")
    res = pg.evaluate(FOCUS_RING)
    ctx.close()
    assert res["fv"] and "em-l4" in res["cls"], res
    assert res["host"] == ("td" if viewport is PHONE else "button"), res
    assert res["style"] == "solid" and res["width"] >= 2, res
    assert "em-l4" in res["cells"] and len(res["cells"]) >= 3, res
    for lvl, r in res["cells"].items():
        assert r >= 3, (lvl, res)                # контур виден на любой клетке карты
    assert res["innerVsRing"] >= 3, res          # двойной контур: внутренняя полоса отделена от внешней
    assert not errors


# ---------------------------------------------------------------- кнопка темы: постоянная подпись + aria-pressed

THEME_LABEL = {"ru": "Тёмная тема", "kk": "Қараңғы режим"}
THEME_STATE = """() => { const b = document.getElementById('themeBtn');
  return { label: b.getAttribute('aria-label'), title: b.title, pressed: b.getAttribute('aria-pressed'),
           theme: document.documentElement.dataset.theme }; }"""


@pytest.mark.parametrize("page", ["practice.html", "teacher.html", "poll.html", "ready.html"])
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_theme_button_constant_label_with_pressed_state(base_url, browser, page, lang):
    ctx, pg, errors = _open(browser, base_url + "/web/" + page, lang=lang)
    light = pg.evaluate(THEME_STATE)
    pg.click("#themeBtn")
    dark = pg.evaluate(THEME_STATE)
    pg.click("#themeBtn")
    back = pg.evaluate(THEME_STATE)
    ctx.close()
    # подпись не меняется — меняется только состояние: «Тёмная тема, нажата» = тёмная тема включена
    for st in (light, dark, back):
        assert st["label"] == THEME_LABEL[lang] and st["title"] == THEME_LABEL[lang], st
    assert light["theme"] == "light" and light["pressed"] == "false"
    assert dark["theme"] == "dark" and dark["pressed"] == "true"
    assert back == light
    assert not errors


def test_theme_button_label_follows_page_language(base_url, browser):
    ctx, pg, errors = _open(browser, base_url + "/web/practice.html", lang="ru")
    pg.click("#themeBtn")
    pg.click("button[data-lang='kk']")
    pg.wait_for_function("document.documentElement.lang === 'kk'")
    st = pg.evaluate(THEME_STATE)
    ctx.close()
    assert st["label"] == THEME_LABEL["kk"] and st["pressed"] == "true", st
    assert not errors


# ---------------------------------------------------------------- показ /?tour=1: кнопка выхода и фокус после выхода

@pytest.mark.parametrize("viewport", [DESKTOP, PHONE], ids=["1366", "390"])
def test_tour_exit_button_name(base_url, browser, viewport):
    ctx, pg, errors = _open(browser, base_url + "/?tour=1&n=2", viewport=viewport)
    pg.wait_for_selector(".zt-root .zt-exit")
    # обложка двуязычная: имя кнопки — на двух языках, как у остальных двуязычных кнопок показа
    cover = pg.get_by_role("button", name="Шығу · Выход", exact=True)
    assert cover.count() == 1 and cover.is_visible()
    assert pg.get_by_role("button", name="Esc", exact=True).count() == 0
    pg.keyboard.press("ArrowRight")             # задача 1 — по-русски
    pg.wait_for_selector(".zt-meta[lang='ru']")
    assert pg.get_by_role("button", name="Выход", exact=True).count() == 1
    pg.keyboard.press("2")                      # задача 2 — қазақша
    pg.wait_for_selector(".zt-meta[lang='kk']")
    assert pg.get_by_role("button", name="Шығу", exact=True).count() == 1
    ctx.close()
    assert not errors


@pytest.mark.parametrize("how", ["esc", "button", "begin"])
def test_tour_exit_returns_focus_to_task_picker(base_url, browser, how):
    ctx, pg, errors = _open(browser, base_url + "/?tour=1&n=1")
    pg.wait_for_selector(".zt-root .zt-exit")
    if how == "esc":
        pg.keyboard.press("Escape")
    elif how == "button":
        pg.click(".zt-root .zt-exit")
    else:                                       # последний слайд: «Сабақты бастау · Начать заниматься»
        pg.keyboard.press("End")
        pg.click(".zt-root .zt-begin")
    pg.wait_for_function("!document.querySelector('.zt-root')")
    focus = _active(pg)
    ctx.close()
    assert focus == "sampleSelect"              # не BODY: ученик продолжает с выбора задачи
    assert not errors
