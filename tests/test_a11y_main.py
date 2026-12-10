"""Доступность главной «Жол» с клавиатуры и с экранным диктором.

Статическая часть — по коду web/. Браузерная (Playwright, если установлен; иначе пропуск) — на rule-бэкенде,
телефон 390×844 и большой экран 1366×768, ru и kk."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.test_run_reach import base_url, browser  # noqa: F401  (фикстуры)

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
INDEX = (WEB / "index.html").read_text(encoding="utf-8")
APP = (WEB / "app.js").read_text(encoding="utf-8")
STYLE = (WEB / "style.css").read_text(encoding="utf-8")
SHELL = (WEB / "shell.css").read_text(encoding="utf-8")

PHONE, DESK = (390, 844), (1366, 768)


def _fn(name: str) -> str:
    """Тело функции app.js (до закрывающей скобки на уровне функции)."""
    body = APP[APP.index(f"function {name}("):]
    return body[: body.index("\n  }\n")]


def _page(browser, base_url, size, lang="ru", theme="light", skip=True, think=False):  # noqa: F811
    w, h = size
    mob = w < 800
    ctx = browser.new_context(viewport={"width": w, "height": h}, has_touch=mob, is_mobile=mob,
                              color_scheme=theme, reduced_motion="reduce")
    init = f"localStorage.setItem('tutor.ui', JSON.stringify('{lang}'));"
    init += f"localStorage.setItem('tutor.think', '{1 if think else 0}');"
    if skip:
        init += "localStorage.setItem('tutor.obSkipped', 'true');"
    ctx.add_init_script(init)
    pg = ctx.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.goto(base_url + "/")
    pg.wait_for_function("() => document.querySelectorAll('#sampleSelect option').length > 0")
    return ctx, pg, errors


def _run(pg, answer="1", mode="explain"):
    """Ответ в верхнее поле и «Разобрать»; ждём поля ввода внизу листа."""
    pg.fill("#studentAnswer", answer)
    pg.click(f"[data-mode={mode}]")
    pg.click("#runBtn")
    pg.wait_for_selector("#dialog .tail.retry-entry, #dialog .tail.next-entry")


# ------------------------------------------------------------ 4. «Итог занятия» / «← К задаче»: подпись-действие

def test_lesson_button_is_action_not_toggle_static():
    btn = re.search(r'<button[^>]*id="lessonBtn"[^>]*>', INDEX).group(0)
    assert "aria-pressed" not in btn
    chrome = _fn("renderViewChrome")
    assert 'setAttribute("aria-pressed"' not in chrome and 'classList.toggle("is-back"' in chrome
    assert '.lesson-btn[aria-pressed="true"]' not in STYLE and ".lesson-btn.is-back" in STYLE
    assert '.lesson-btn:not([aria-pressed' not in SHELL and ".top .lesson-btn:not(.is-back):has(.count[hidden])" in SHELL


@pytest.mark.parametrize("size", [PHONE, DESK])
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_lesson_button_label_says_what_it_does(base_url, browser, size, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, size, lang)
    _run(pg)
    full, back = {"ru": ("Итог занятия", "К задаче"), "kk": ("Сабақ қорытындысы", "Есепке оралу")}[lang]
    btn = pg.locator("#lessonBtn")
    assert btn.get_attribute("aria-pressed") is None
    # имя: полная подпись и число задач в занятии
    assert pg.get_by_role("button", name=re.compile("^" + full + r" \d+$")).count() == 1
    btn.click()
    pg.wait_for_selector("#lessonView:not([hidden])")
    assert btn.get_attribute("aria-pressed") is None and "is-back" in btn.get_attribute("class")
    assert pg.get_by_role("button", name=re.compile("^← " + back + r" \d+$")).count() == 1
    assert btn.is_visible()
    btn.click()
    pg.wait_for_selector("#lessonView", state="hidden")
    assert "is-back" not in btn.get_attribute("class")
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ 5. «Рус/Қаз»: lang у подписи, имя на языке интерфейса

def test_language_buttons_lang_static():
    buttons = re.findall(r'<button type="button" data-lang="(ru|kk)"([^>]*)>', INDEX)
    assert len(buttons) == 4  # шапка и знакомство
    for code, rest in buttons:
        assert f'lang="{code}"' in rest, (code, rest)
    quick = re.search(r'<button[^>]*id="langQuick"[^>]*>(.*?)</button>', INDEX)
    assert " lang=" not in quick.group(0).split(">")[0] and re.search(r'<span lang="(ru|kk)">', quick.group(1))
    ui = APP[APP.index("function applyUi()"):]
    ui = ui[: ui.index("\n  }\n")]
    assert '$("langQuick").lang' not in ui and 'el("span", { lang: other }' in ui


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_language_buttons_lang_live(base_url, browser, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, PHONE, lang)
    other = "kk" if lang == "ru" else "ru"
    state = """() => { const q = document.getElementById('langQuick'), s = q.querySelector('span');
      return { btnLang: q.getAttribute('lang'), inherited: q.closest('[lang]').lang, spanLang: s && s.lang,
               text: q.textContent.trim(), label: q.getAttribute('aria-label'),
               switch: [...document.querySelectorAll('[data-lang]')].map((b) => [b.dataset.lang, b.lang]) }; }"""
    s = pg.evaluate(state)
    assert s["btnLang"] is None and s["inherited"] == lang and s["spanLang"] == other
    assert s["text"] == {"ru": "Рус", "kk": "Қаз"}[other]
    assert s["label"] == {"ru": "Переключить на казахский", "kk": "Орысшаға ауыстыру"}[lang]
    assert all(code == lang_attr for code, lang_attr in s["switch"]), s["switch"]
    pg.click("#langQuick")
    pg.wait_for_function(f"() => document.documentElement.lang === '{other}'")
    s = pg.evaluate(state)
    assert s["btnLang"] is None and s["inherited"] == other and s["spanLang"] == lang
    assert s["label"] == {"ru": "Переключить на казахский", "kk": "Орысшаға ауыстыру"}[other]
    ctx.close()
    assert not errors, errors
