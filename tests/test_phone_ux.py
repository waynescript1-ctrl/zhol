"""Главная с телефона: «Пропустить» в знакомстве, клавиатура полей ответа, пауза «Подумай» 2 с
с пропуском, необязательный ход мысли со 2-й ошибки, безличная kk-строка confWrongNote.

Статическая часть — по коду web/. Браузерная (Playwright, если установлен; иначе пропуск):
390×844 и 1366×768, ru и kk — первый вход → «Пропустить» → задача → «−5; 19» → подсказки
(пауза, повторное нажатие открывает сразу) → две неверные попытки → ответ без хода мысли → итог."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from tests._node import run_node
from tests.test_run_reach import base_url, browser  # noqa: F401  (фикстуры)

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
APP = (WEB / "app.js").read_text(encoding="utf-8")
HTML = (WEB / "index.html").read_text(encoding="utf-8")
PRACTICE = (WEB / "practice.html").read_text(encoding="utf-8")
THINK = (WEB / "think.js").read_text(encoding="utf-8")


NODE = shutil.which("node")


def _ui():
    if not NODE:
        pytest.skip("нет node")
    out = run_node(NODE,
        "globalThis.window = globalThis;\n"
        f"require({json.dumps(str(WEB / 'phrases.js'))});\n"
        "const U = globalThis.UI;\n"
        "const pick = (l) => ({ obSkip: U[l].obSkip, profileEmpty: U[l].profileEmpty, profileFill: U[l].profileFill,\n"
        "  studentAnswer: U[l].studentAnswer, thinkAgain: U[l].thinkAgain, thoughtNeed: U[l].thoughtNeed,\n"
        "  thoughtFill: U[l].thoughtFill === undefined ? null : U[l].thoughtFill, confWrongNote: U[l].confWrongNote });\n"
        "process.stdout.write(JSON.stringify({ ru: pick('ru'), kk: pick('kk') }));\n"
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_phrases_ru_kk():
    ui = _ui()
    assert ui["ru"]["obSkip"] == "Пропустить" and ui["kk"]["obSkip"] == "Өткізіп жіберу"
    for lang in ("ru", "kk"):
        row = ui[lang]
        assert all(isinstance(v, str) and v for k, v in row.items() if k != "thoughtFill"), row
        assert row["thoughtFill"] is None  # пустой ход мысли больше не ошибка
        assert "число" not in row["studentAnswer"] and "сан" not in row["studentAnswer"]
    assert ui["kk"]["confWrongNote"] == "Сенімді болған жауаптарды қайта тексерген жөн."


def test_skip_button_in_dialog():
    m = re.search(r'<button[^>]*id="obSkip"[^>]*>', HTML)
    assert m and 'type="button"' in m.group(0) and 'data-i18n="obSkip"' in m.group(0)
    assert 'const OB_SKIP_KEY = "tutor.obSkipped"' in APP
    # знакомство само не открывается, «Разобрать» не требует анкету, Esc закрывает после пропуска
    assert "if (needOnboarding() && new URLSearchParams" in APP
    assert "if (needOnboarding()) { openOnboarding(); return; }" in APP
    assert 'addEventListener("cancel", (e) => { if (needOnboarding()) e.preventDefault(); })' in APP
    assert "tutor.obSkipped" in (WEB / "class.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("src,field", [(HTML, "studentAnswer"), (PRACTICE, "answer")])
def test_answer_field_keyboard(src, field):
    tag = re.search(rf'<input id="{field}"[^>]*>', src).group(0)
    # ответы бывают «−5; 19», «(2; 4)», «1215/2»: цифровая клавиатура iOS их не наберёт
    assert 'inputmode="text"' in tag and "decimal" not in tag
    for attr in ('autocomplete="off"', 'autocapitalize="off"', 'autocorrect="off"', 'spellcheck="false"'):
        assert attr in tag


def test_think_pause_two_seconds_and_skip():
    assert "const PAUSE_S = 2;" in THINK
    assert "return 5" not in THINK and "return 3" not in THINK
    assert "L.thinkAgain" in THINK and "stopImmediatePropagation" in THINK
    assert 'localStorage.getItem(KEY) !== "0"' in THINK  # выключение в профиле осталось


def test_thought_optional_from_second_wrong():
    body = APP[APP.index("function retryBox()"):]
    body = body[: body.index("\n  }\n")]
    assert "thoughtFill" not in body
    assert "if (th && th.length < THOUGHT_MIN)" in body
    assert "thought: th || undefined" in body  # пустая мысль не попадает в журнал


OVER = "() => document.documentElement.scrollWidth - innerWidth"
WAIT_IDLE = "() => !document.querySelector('#waiting') && !!document.querySelector('.tail.retry-entry form.retry input')"


@pytest.mark.parametrize("w,h", [(390, 844), (1366, 768)])
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_phone_flow(base_url, browser, w, h, lang):  # noqa: F811
    ctx = browser.new_context(viewport={"width": w, "height": h}, has_touch=w < 800)
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.goto(base_url + "/")
    pg.wait_for_selector("#onboarding[open]")
    pg.click(f"#onboarding [data-lang={lang}]")
    skip = pg.locator("#obSkip")
    assert skip.bounding_box()["height"] >= 44
    assert pg.evaluate(OVER) <= 0
    skip.click()
    assert pg.evaluate("() => document.getElementById('onboarding').open") is False
    pg.reload()
    pg.wait_for_timeout(500)
    assert pg.evaluate("() => document.getElementById('onboarding').open") is False
    chip = pg.evaluate("() => { const c = document.getElementById('profileChip'); return [c.hidden, c.textContent]; }")
    assert chip == [False, "Профиль" if lang == "ru" else "Профилім"]

    fe = pg.evaluate("() => { const o = [...document.querySelectorAll('#sampleSelect option')]"
                     ".find((o) => o.textContent.includes('Fe₂O₃')); return o ? o.value : null; }")
    if not fe:
        ctx.close()
        pytest.skip("нет задачи Fe₂O₃ в списке")
    pg.select_option("#sampleSelect", fe)
    pg.fill("#studentAnswer", "−5; 19")
    pg.click("[data-mode=socrates]")
    pg.click("#runBtn")
    pg.wait_for_selector(".tail .next", timeout=20000)
    count = lambda: pg.inner_text(".soc-count")  # noqa: E731
    c0 = count()
    pg.click(".tail .next")  # первая подсказка — без паузы
    pg.wait_for_function(f"() => document.querySelector('.soc-count').textContent !== {json.dumps(c0)}")
    c1 = count()
    assert pg.get_attribute(".tail .next", "aria-disabled") == "true"
    # кнопка во время отсчёта — aria-disabled: Playwright считает её неактивной, жмём без его ожидания
    pg.click(".tail .next", force=True)  # первое нажатие во время отсчёта — подсказка, что можно не ждать
    assert count() == c1
    assert pg.inner_text(".think-why") in ("Нажми ещё раз — подсказка откроется сразу.",
                                           "Тағы бір рет бас — кеңес бірден ашылады.")
    pg.click(".tail .next", force=True)  # второе — открывает сразу
    pg.wait_for_function(f"() => document.querySelector('.soc-count').textContent !== {json.dumps(c1)}")
    # следующая пауза кончается сама примерно через 2 с
    if pg.locator(".tail .next").count():
        t0 = pg.evaluate("Date.now()")
        pg.wait_for_function("() => { const b = document.querySelector('.tail .next');"
                             " return !b || b.getAttribute('aria-disabled') !== 'true'; }", timeout=4000)
        assert pg.evaluate("Date.now()") - t0 < 2600

    for a in ("40",):  # «−5; 19» и «40» — две неверные: дальше над ответом поле «Мой ход мысли»
        pg.fill(".tail.retry-entry form.retry input", a)
        pg.click(".tail.retry-entry form.retry button[type=submit]")
        pg.wait_for_timeout(300)
        pg.wait_for_function(WAIT_IDLE, timeout=20000)
    assert pg.locator("textarea.need-thought").count() == 1
    pg.fill(".tail.retry-entry form.retry input", "41")  # ход мысли пустой
    pg.click(".tail.retry-entry form.retry button[type=submit]")
    pg.wait_for_function("() => (JSON.parse(sessionStorage.getItem('tutor.lesson')) || { tasks: [] }).tasks"
                         ".some((t) => t.log.some((e) => e.k === 'ans' && e.text === '41'))", timeout=20000)
    logged = pg.evaluate("() => JSON.parse(sessionStorage.getItem('tutor.lesson')).tasks"
                         ".flatMap((t) => t.log.filter((e) => e.k === 'ans').map((e) => 'thought' in e))")
    assert len(logged) == 3 and not any(logged)
    assert pg.evaluate(OVER) <= 0

    pg.click("#lessonBtn")
    pg.wait_for_selector("#lessonView:not([hidden])")
    text = pg.inner_text("#lessonView")
    for bad in ("undefined", "null", ", ,", "«»"):
        assert bad not in text, bad
    assert pg.evaluate(OVER) <= 0
    ctx.close()
    assert not errors, errors
