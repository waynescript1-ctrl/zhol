"""Мелочи на телефоне и на 1366: знакомство, шапка главной, тур, кабинет, уверенность во время разбора.

Статическая часть — по коду web/. Браузерная (Playwright, если установлен; иначе пропуск) — на rule-бэкенде:
360×740, 390×844 и 1366×768, ru и kk."""
from __future__ import annotations

import re
import json
import shutil
from pathlib import Path

import pytest

from tests._node import run_node
from tests.test_run_reach import base_url, browser  # noqa: F401  (фикстуры)

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
STYLE = (WEB / "style.css").read_text(encoding="utf-8")
SHELL = (WEB / "shell.css").read_text(encoding="utf-8")
APP = (WEB / "app.js").read_text(encoding="utf-8")
PHRASES = (WEB / "phrases.js").read_text(encoding="utf-8")

PHONES = [(360, 740), (390, 844)]


def _media(css: str, query: str) -> str:
    """Тела всех блоков @media с этим условием, склеенные."""
    out = []
    for m in re.finditer(r"@media\s*" + re.escape(query) + r"\s*\{", css):
        i, depth = m.end(), 1
        while depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        out.append(css[m.end():i - 1])
    return "\n".join(out)


def _page(browser, base_url, w, h, lang, theme="light"):  # noqa: F811
    mob = w < 800
    ctx = browser.new_context(viewport={"width": w, "height": h}, has_touch=mob, is_mobile=mob, color_scheme=theme)
    ctx.add_init_script(f"localStorage.setItem('tutor.ui', JSON.stringify('{lang}'))")
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    return ctx, pg, errors


def _settle(pg):
    """Окно знакомства появляется с лёгким масштабом (0,98 → 1): размеры меряем после анимаций."""
    pg.wait_for_function("() => !document.getAnimations().some((a) => a.playState === 'running')")


# ------------------------------------------------------------ знакомство: карточки «Как с тобой говорить?»

# слова, разорванные переносом посередине: у одного слова больше одной строки
BROKEN_WORDS = """() => [...document.querySelectorAll('.tone-pick label > span')].flatMap((card) => {
  const out = [], range = document.createRange(), tw = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = tw.nextNode())) {
    const re = /\\S+/g; let m;
    while ((m = re.exec(node.textContent))) {
      range.setStart(node, m.index); range.setEnd(node, m.index + m[0].length);
      if ([...range.getClientRects()].filter((r) => r.width > 0).length > 1) out.push(m[0]);
    }
  }
  return out;
})"""


def test_tone_cards_static():
    # неразрывный дефис U+2011 в «по‑дружески» держал слово целиком и рвал его посередине
    assert "‑" not in PHRASES
    assert 'toneDos: "по-дружески, тепло"' in PHRASES
    narrow = _media(STYLE, "(max-width: 400px)")
    assert re.search(r"\.tone-pick\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1fr\)", narrow)
    assert re.search(r"\.tone-pick label > span\s*\{[^}]*flex-direction:\s*row[^}]*min-height:\s*44px", narrow)


@pytest.mark.parametrize("w,h", PHONES)
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_tone_cards_phone(base_url, browser, w, h, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, w, h, lang)
    pg.goto(base_url + "/")
    pg.wait_for_selector("#onboarding[open]")
    _settle(pg)
    cards = pg.evaluate("() => [...document.querySelectorAll('.tone-pick label')].map((l) => {"
                        " const r = l.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.height)]; })")
    assert len(cards) == 3
    assert len({x for x, _ in cards}) == 1, cards  # одна колонка
    assert all(hh >= 44 for _, hh in cards), cards
    assert pg.evaluate(BROKEN_WORDS) == []
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ знакомство: липкий низ с кнопками

# кнопка видна целиком и сверху её ничто не закрывает: внутри окна, внутри экрана, в центре — она сама
BTN_SEEN = """(id) => {
  const d = document.getElementById('onboarding').getBoundingClientRect();
  const b = document.getElementById(id), r = b.getBoundingClientRect();
  const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  return r.top >= d.top && r.bottom <= d.bottom + 0.5 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth
    && !!hit && b.contains(hit) && b.scrollWidth <= b.clientWidth + 1 && r.height >= 44;
}"""


def test_onboarding_sticky_actions_static():
    body = "".join(m.group(1) for m in re.finditer(r"\n\.ob-actions\s*\{([^}]*)\}", STYLE))
    assert "position: sticky" in body and "bottom: 0" in body
    assert "background: var(--paper-solid)" in body and "border-top: 1px solid" in body
    # окно не выше видимой части экрана и на телефоне с плавающей панелью браузера
    assert "max-height: calc(100dvh - 1.5rem)" in STYLE


@pytest.mark.parametrize("w,h", [(360, 740), (390, 844), (1366, 768)])
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_onboarding_actions_always_visible(base_url, browser, w, h, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, w, h, lang)
    pg.goto(base_url + "/")
    pg.wait_for_selector("#onboarding[open]")
    _settle(pg)
    scrolls = pg.evaluate("() => { const d = document.getElementById('onboarding'); return d.scrollHeight > d.clientHeight + 1; }")
    if w == 360:
        assert scrolls  # 360×740: анкета выше окна — тот самый случай, ради которого низ липкий
    for pos in ("0", "d.scrollHeight / 2", "d.scrollHeight"):
        pg.evaluate(f"() => {{ const d = document.getElementById('onboarding'); d.scrollTop = {pos}; }}")
        for bid in ("obSkip", "obSubmit"):
            assert pg.evaluate(BTN_SEEN, bid), (pos, bid)
    assert pg.evaluate("() => document.documentElement.scrollWidth - innerWidth") <= 0
    pg.click("#obSkip")  # нажимается без прокрутки
    assert pg.evaluate("() => document.getElementById('onboarding').open") is False
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ шапка: «Итог занятия» / «← К задаче» без многоточия

LABELS = {"ru": ("Итог занятия", "К задаче", "Итог занятия", "К задаче"),
          "kk": ("Сабақ қорытындысы", "Есепке оралу", "Қорытынды", "Есепке")}


def test_lesson_button_labels_static():
    node = shutil.which("node")
    if not node:
        pytest.skip("нет node")
    out = run_node(node, "globalThis.window = globalThis;\n"
                   f"require({json.dumps(str(WEB / 'phrases.js'))});\n"
                   "const k = ['lessonBtn', 'backToTask', 'lessonBtnShort', 'backToTaskShort'];\n"
                   "process.stdout.write(JSON.stringify(Object.fromEntries(['ru', 'kk'].map((l) => [l, k.map((x) => UI[l][x])]))));\n")
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert got == {lang: list(v) for lang, v in LABELS.items()}
    # полная подпись — в title; короткая скрыта от экранного диктора, полная скрыта только с экрана
    body = APP[APP.index("function renderViewChrome()"):]
    body = body[: body.index("\n  }\n")]
    assert '$("lessonBtn").title = full;' in body
    assert '"lb-short", "aria-hidden": "true"' in body
    narrow = _media(SHELL, "(max-width: 480px)")
    assert re.search(r"\.lb-full\s*\{[^}]*position: absolute[^}]*clip: rect\(0 0 0 0\)", narrow)
    assert ".top .lesson-btn .lb-short { display: inline; }" in narrow
    assert ".top .lesson-btn .lb-short { display: none; }" in SHELL


HEADER_BTN = """() => {
  const b = document.getElementById('lessonBtn'), t = document.getElementById('lessonBtnText');
  const shown = [...t.children].filter((c) => c.getBoundingClientRect().width > 1).map((c) => c.textContent);
  return { shown, title: b.title, cut: t.scrollWidth > t.clientWidth + 1,
           inView: b.getBoundingClientRect().right <= innerWidth, over: document.documentElement.scrollWidth - innerWidth };
}"""


def _start_task(pg, base_url):
    """Первая задача из списка, неверный ответ «1», режим «Объяснить»: в занятии одна задача."""
    pg.goto(base_url + "/")
    pg.wait_for_selector("#onboarding[open]")
    pg.click("#obSkip")
    pg.wait_for_function("() => document.querySelectorAll('#sampleSelect option').length > 0")
    pg.fill("#studentAnswer", "1")
    pg.click("[data-mode=explain]")


@pytest.mark.parametrize("w,h", PHONES + [(1366, 768)])
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_lesson_button_fits(base_url, browser, w, h, lang):  # noqa: F811
    full, back, short, back_short = LABELS[lang]
    ctx, pg, errors = _page(browser, base_url, w, h, lang)
    _start_task(pg, base_url)
    pg.click("#runBtn")
    pg.wait_for_selector("#lessonCount:not([hidden])")
    r = pg.evaluate(HEADER_BTN)
    assert r["shown"] == [short if w <= 480 else full], r
    assert r["title"] == full and not r["cut"] and r["inView"] and r["over"] <= 0, r
    assert pg.get_by_role("button", name=full).count() == 1  # имя кнопки для диктора — полное
    pg.click("#lessonBtn")
    pg.wait_for_selector("#lessonView:not([hidden])")
    r = pg.evaluate(HEADER_BTN)
    assert r["shown"] == ["← " + (back_short if w <= 480 else back)], r
    assert r["title"] == back and not r["cut"] and r["inView"] and r["over"] <= 0, r
    assert pg.get_by_role("button", name=back).count() == 1
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ тур на 1366: подсказки клавиш не мельче 12 px

def test_tour_kbd_static():
    tour = (WEB / "tour.css").read_text(encoding="utf-8")
    rule = re.search(r"\.zt-root kbd\s*\{([^}]*)\}", tour).group(1)
    assert "font-size: max(12px, .82em)" in rule


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_tour_kbd_size(base_url, browser, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, 1366, 768, lang)
    pg.goto(base_url + "/?tour=1")
    pg.wait_for_selector(".zt-root kbd")
    sizes = pg.evaluate("() => [...document.querySelectorAll('.zt-root kbd')].filter((k) => k.getClientRects().length)"
                        ".map((k) => parseFloat(getComputedStyle(k).fontSize))")
    assert len(sizes) >= 5 and min(sizes) >= 12, sizes  # →, пробел, ←, Esc в нижней строке
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ кабинет: «Верно: 0 из 3» без второго «верно»

TEACHER = (WEB / "teacher.js").read_text(encoding="utf-8")


def test_students_result_cell_static():
    assert "of_right" not in TEACHER  # «{c} из {t} верно» под столбцом «Верно» повторял слово
    row = TEACHER[TEACHER.index("function renderStudents("):]
    row = row[: row.index("\n  }\n")]
    assert "data-label=\"' + esc(t('col_result')) + '\">' + esc(t('of', { c: st.correct, t: st.total }))" in row


# подпись столбца (на телефоне — data-label перед значением, на 1366 — заголовок) и значение: слова не повторяются
RESULT_CELLS = """() => {
  const head = document.querySelector('.students-table thead th:nth-child(2)').textContent.trim();
  return [...document.querySelectorAll('#students-body td.num')].map((td) => {
    const before = getComputedStyle(td, '::before').content;
    const label = before && before !== 'none' ? before.replace(/^"|"$/g, '') : head;
    return { label, text: td.innerText.trim() };
  });
}"""


@pytest.mark.parametrize("w,h", [(360, 740), (390, 844), (1366, 768)])
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_students_result_no_repeat(base_url, browser, w, h, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, w, h, lang)
    pg.goto(base_url + "/web/teacher.html")
    pg.click("#demo")
    pg.wait_for_selector("#students-body td.num")
    cells = pg.evaluate(RESULT_CELLS)
    assert cells
    for c in cells:
        label = {x.lower() for x in re.findall(r"\w+", c["label"])}
        assert label == {"верно" if lang == "ru" else "дұрыс"}, c
        assert not label & {x.lower() for x in re.findall(r"\w+", c["text"])}, c
        assert re.fullmatch(r"\d+ из \d+" if lang == "ru" else r"\d+ ішінен \d+", c["text"]), c
    assert pg.evaluate("() => document.documentElement.scrollWidth - innerWidth") <= 0
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ главная: один вопрос «Насколько уверен?» во время разбора

def test_top_confidence_hidden_static():
    body = APP[APP.index("function syncForm()"):]
    body = body[: body.index("\n  }\n")]
    assert "topConf.node.hidden = active;" in body
    # значение верхнего выбора читается при «Разобрать» (до сброса) и уходит в журнал первой попытки
    run = APP[APP.index('$("runBtn").addEventListener("click"'):]
    run = run[: run.index("\n  });\n")]
    assert run.index("const conf = !example && topConf ? topConf.value : null;") < run.index("resetTopConf();")


VISIBLE_CONF = """() => [...document.querySelectorAll('.conf')].filter((c) => c.getClientRects().length)
  .map((c) => c.closest('.answer-field') ? 'top' : c.closest('.retry-entry') ? 'sheet' : 'other')"""
LOG_CONF = """() => JSON.parse(sessionStorage.getItem('tutor.lesson')).tasks
  .map((t) => t.log.filter((e) => e.k === 'ans').map((e) => e.conf || null))"""


@pytest.mark.parametrize("w,h", [(390, 844), (1366, 768)])
@pytest.mark.parametrize("lang", ["ru", "kk"])
@pytest.mark.parametrize("mode", ["explain", "socrates"])
def test_one_confidence_block_during_review(base_url, browser, w, h, lang, mode):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, w, h, lang)
    _start_task(pg, base_url)
    pg.click(f"[data-mode={mode}]")
    assert pg.evaluate(VISIBLE_CONF) == ["top"]
    pg.click(".answer-field .conf-seg [data-conf=sure]")
    pg.click("#runBtn")
    pg.wait_for_selector(".tail.retry-entry form.retry input")
    # во время разбора — только блок у поля нового ответа
    assert pg.evaluate(VISIBLE_CONF) == ["sheet"]
    assert pg.evaluate("() => document.querySelector('.answer-field .conf').hidden") is True
    # выбор сверху записан в журнал первой попытки, выбор на листе — во вторую
    pg.click(".tail.retry-entry .conf-seg [data-conf=think]")
    pg.fill(".tail.retry-entry form.retry input", "2")
    pg.click(".tail.retry-entry form.retry button[type=submit]")
    pg.wait_for_function("() => JSON.parse(sessionStorage.getItem('tutor.lesson')).tasks[0].log"
                         ".filter((e) => e.k === 'res').length === 2", timeout=20000)
    assert pg.evaluate(LOG_CONF) == [["sure", "think"]]
    assert pg.evaluate(VISIBLE_CONF) == ["sheet"]
    # задача закончена («Пропустить задачу») — верхний блок снова на месте, без прежнего выбора
    pg.locator(".tail.retry-entry .quiet-links button.link").last.click()
    pg.wait_for_function("() => !document.querySelector('.answer-field .conf').hidden")
    assert pg.evaluate(VISIBLE_CONF) == ["top"]
    assert pg.evaluate("() => document.querySelectorAll('.answer-field .conf [aria-checked=true]').length") == 0
    # итог: уверенная ошибка учтена
    pg.click("#lessonBtn")
    pg.wait_for_selector("#lessonView:not([hidden]) .conf-line")
    assert pg.evaluate("() => document.documentElement.scrollWidth - innerWidth") <= 0
    ctx.close()
    assert not errors, errors
