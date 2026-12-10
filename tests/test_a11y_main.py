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


# ------------------------------------------------------------ 1. после окна знакомства фокус — в форме, а не на <body>

ACTIVE = "() => { const a = document.activeElement; return a && a !== document.body ? a.id || a.tagName : 'BODY'; }"


def _closed(pg):
    """Окно закрыто и событие close уже обработано (оно приходит отдельной задачей после close())."""
    pg.wait_for_function("() => !document.getElementById('onboarding').open")
    pg.evaluate("() => new Promise((r) => setTimeout(r, 50))")


def _focus_after_close(pg, want, timeout=3000):
    """Фокус после закрытия окна. Обработчик close — отдельная задача; под нагрузкой (модель
    на тех же ядрах) она может прийти позже 50 мс, поэтому ждём нужный фокус до 3 с.
    Если фокус так и не вернулся — тест падает, как раньше."""
    try:
        pg.wait_for_function("(w) => (" + ACTIVE + ")() === w", arg=want, timeout=timeout)
    except Exception:  # noqa: BLE001 — итог проверяет assert ниже
        pass
    return pg.evaluate(ACTIVE)


def test_onboarding_close_focus_static():
    i = APP.index('$("onboarding").addEventListener("close"')
    block = APP[i: APP.index("\n  });\n", i)]
    assert "taskStart()" in block and "menuBtn" in block
    start = _fn("taskStart")
    assert '"sampleSelect"' in start and '"studentAnswer"' in start


@pytest.mark.parametrize("size", [PHONE, DESK])
@pytest.mark.parametrize("how", ["skip", "start"])
def test_onboarding_close_moves_focus_to_task(base_url, browser, size, how):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, size, "ru", skip=False)
    pg.wait_for_selector("#onboarding[open]")
    if how == "skip":
        pg.focus("#obSkip")
    else:
        pg.fill("#obName", "Аян")
        pg.focus("#obSubmit")
    pg.keyboard.press("Enter")
    _closed(pg)
    assert _focus_after_close(pg, "sampleSelect") == "sampleSelect"
    pg.keyboard.press("Tab")  # первый Tab — дальше по форме задачи, а не с начала страницы
    assert pg.evaluate("() => !!document.activeElement.closest('.task-panel')")
    ctx.close()
    assert not errors, errors


def test_onboarding_from_phone_menu_returns_to_menu_button(base_url, browser):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, PHONE, "kk")
    pg.click("#menuBtn")
    pg.click("#profileChip")
    pg.wait_for_selector("#onboarding[open]")
    pg.keyboard.press("Escape")  # знакомство пропущено — Esc закрывает окно
    _closed(pg)
    assert _focus_after_close(pg, "menuBtn") == "menuBtn"
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ 2. меню «☰»: фокус ушёл из меню — меню закрыто

MENU = """() => { const a = document.activeElement, r = a.getBoundingClientRect();
  const hit = document.elementFromPoint(r.x + r.width / 2, r.y + Math.min(r.height / 2, 10));
  return { open: document.getElementById('menuBtn').getAttribute('aria-expanded') === 'true',
           inMenu: !!a.closest('#topMenu, #menuBtn'), id: a.id || a.tagName,
           covered: !!hit && !a.contains(hit) && !!hit.closest('#topMenu') }; }"""


def test_menu_closes_on_focus_leave_static():
    assert '$("topMenu").addEventListener("focusout", leaveMenu)' in APP
    assert '$("menuBtn").addEventListener("focusout", leaveMenu)' in APP
    i = APP.index("const leaveMenu")
    assert "e.relatedTarget" in APP[i: i + 300] and "setMenu(false)" in APP[i: i + 300]


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_menu_tab_out_closes_menu(base_url, browser, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, PHONE, lang)
    pg.focus("#menuBtn")
    pg.keyboard.press("Enter")
    pg.wait_for_function("() => document.getElementById('menuBtn').getAttribute('aria-expanded') === 'true'")
    seen = []
    for _ in range(12):  # Tab по пунктам меню: пока фокус в меню, оно открыто
        pg.keyboard.press("Tab")
        s = pg.evaluate(MENU)
        seen.append(s["id"])
        if not s["inMenu"]:
            break
        assert s["open"], seen
    assert not s["inMenu"] and not s["open"] and not s["covered"], (seen, s)
    assert pg.locator("#topMenu").is_hidden()
    # Shift+Tab с кнопки «☰» при открытом меню — тоже закрывает
    pg.focus("#menuBtn")
    pg.keyboard.press("Enter")
    pg.focus("#menuBtn")
    pg.keyboard.press("Shift+Tab")
    s = pg.evaluate(MENU)
    assert not s["inMenu"] and not s["open"], s
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ 3. диктор: одна тихая строка вместо «живого» листа

# все изменения текста в «живых» областях страницы: [id или класс области, текст области]
LIVE_LOG = r"""() => { window.__live = [];
  const liveOf = (n) => { const e = n.nodeType === 1 ? n : n.parentElement;
    return e && e.closest('[aria-live]:not([aria-live=off]),[role=status],[role=alert],[role=log]'); };
  new MutationObserver((ms) => ms.forEach((m) => { const r = liveOf(m.target); if (!r) return;
    const t = (r.textContent || '').replace(/\s+/g, ' ').trim();
    if (t) window.__live.push([r.id || r.className || r.tagName, t]); }))
  .observe(document.body, { childList: true, subtree: true, characterData: true }); }"""
TAKE = "() => window.__live.splice(0)"
SPOKEN = r"""(sel) => { const b = document.querySelector(sel + ' > .body').cloneNode(true);
  b.querySelectorAll('.stamp, .src-tag, .speak-btn').forEach((n) => n.remove());
  b.querySelectorAll('p, li, div').forEach((n) => n.append(' '));
  return b.textContent.replace(/\s+/g, ' ').trim(); }"""
THINKING = {"ru": "Репетитор думает…", "kk": "Репетитор ойланып жатыр…"}


def _status(log):
    return [t.replace("\u00a0", "").strip() for who, t in log if who == "srStatus"]


def test_dialog_is_not_live_static():
    page = re.search(r'<section class="page" id="page"[^>]*>', INDEX).group(0)
    assert "aria-live" not in page
    assert re.search(r'<p class="visually-hidden" id="srStatus" role="status"></p>', INDEX)
    assert INDEX.index('id="srStatus"') > INDEX.index('<div class="page-inner" id="dialog"></div>\n  </section>')
    busy = _fn("busy")
    assert 'role: "status"' not in busy and "announce(" in busy
    assert '"soc-count", "aria-live"' not in APP
    assert "tellNew(ev, before)" in _fn("addEvent")


@pytest.mark.parametrize("size,lang", [(DESK, "ru"), (PHONE, "kk")])
def test_run_announces_only_new_reply(base_url, browser, size, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, size, lang)
    assert pg.evaluate("() => document.getElementById('dialog').closest('[aria-live],[role=status],[role=log]')") is None
    pg.evaluate(LIVE_LOG)
    _run(pg, mode="explain")
    pg.wait_for_function("() => document.getElementById('srStatus').textContent.trim().length > 0 && !document.getElementById('waiting')")
    log = pg.evaluate(TAKE)
    said = _status(log)
    # «думает» — один раз и без счётчика секунд, потом — сам разбор ошибки; форма внизу листа не зачитывается
    assert said == [THINKING[lang], pg.evaluate(SPOKEN, "#dialog .entry.diag")], log
    assert [who for who, _ in log] == ["srStatus", "srStatus"], log
    assert pg.evaluate("() => document.getElementById('srStatus').lang") == lang
    ctx.close()
    assert not errors, errors


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_hints_announced_and_pause_still_spoken(base_url, browser, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, DESK, lang, think=True)
    _run(pg, mode="socrates")
    pg.evaluate(LIVE_LOG)
    pg.click("#dialog .tail .next")   # подсказка 1 — без паузы
    pg.wait_for_function("() => document.getElementById('srStatus').textContent.includes(document.querySelector('.steps li.fresh').textContent)")
    hint = pg.evaluate("() => document.querySelector('.steps li.fresh').textContent.replace(/\\s+/g, ' ').trim()")
    # пауза перед следующей: строка web/think.js рядом с кнопкой — «живая», видна диктору
    pause = {"ru": "Подсказка будет доступна через 2 секунды", "kk": "Келесі кеңес 2 секундтан кейін ашылады"}[lang]
    ready = {"ru": "Подсказка доступна", "kk": "Келесі кеңес дайын"}[lang]
    pg.wait_for_function(f"() => [...document.querySelectorAll('[aria-live=polite]')].some((n) => n.textContent === {pause!r})")
    region = pg.evaluate("""() => { const n = [...document.querySelectorAll('#dialog [aria-live=polite]')].find((x) => x.textContent);
      return { hidden: !!n.closest('[aria-hidden=true],[hidden]'), inStatus: !!n.closest('#srStatus') }; }""")
    assert region == {"hidden": False, "inStatus": False}
    pg.wait_for_function(f"() => [...document.querySelectorAll('[aria-live=polite]')].some((n) => n.textContent === {ready!r})", timeout=5000)
    log = pg.evaluate(TAKE)
    assert _status(log) == [hint], log
    assert [t for _, t in log if t in (pause, ready)] == [pause, ready], log
    # следующая подсказка — снова одна строка с её текстом
    pg.click("#dialog .tail .next")
    pg.wait_for_function("() => document.querySelectorAll('.steps li').length >= 2")
    pg.wait_for_timeout(100)
    li = pg.evaluate("() => document.querySelector('.steps li.fresh').textContent.replace(/\\s+/g, ' ').trim()")
    said = _status(pg.evaluate(TAKE))
    assert len(said) == 1 and said[0].startswith(li), said
    ctx.close()
    assert not errors, errors


def test_correct_answer_announces_verdict(base_url, browser):  # noqa: F811
    from app.demo import SAMPLES

    ctx, pg, errors = _page(browser, base_url, DESK, "ru")
    sid = pg.input_value("#sampleSelect")
    right = next(s["correct_answer"] for s in SAMPLES if s["id"] == sid)
    pg.evaluate(LIVE_LOG)
    _run(pg, answer=right)
    pg.wait_for_function("() => !document.getElementById('waiting') && document.getElementById('srStatus').textContent.includes('Получилось')")
    said = _status(pg.evaluate(TAKE))
    # вердикт — коротко: «Получилось!» и строка репетитора; разбор «почему верно» остаётся на листе
    assert said[0] == THINKING["ru"] and said[1] == pg.evaluate(SPOKEN, "#dialog .entry.success"), said
    assert said[1].startswith("Получилось!") and len(said) == 2
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ 6. h1, всё содержимое в <main>, фокус на заголовок итога

def test_heading_and_main_static():
    assert INDEX.count("<h1") == 1 and INDEX.count("<main") == 1
    main = INDEX[INDEX.index("<main"): INDEX.index("</main>")]
    assert re.search(r'<h1 class="visually-hidden" data-i18n="appHeading">Жол — репетитор</h1>', main)
    for part in ('id="workView"', 'id="lessonView"', 'id="srStatus"'):
        assert part in main, part
    assert re.search(r'<h2 id="lessonTitle" tabindex="-1"', main)
    phrases = (WEB / "phrases.js").read_text(encoding="utf-8")
    assert 'appHeading: "Жол — репетитор"' in phrases and 'appHeading: "«Жол» репетиторы"' in phrases
    assert '$("lessonTitle").focus(' in _fn("openLesson")
    assert "#lessonTitle:focus { outline: none; }" in STYLE


@pytest.mark.parametrize("size", [PHONE, DESK])
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_landmarks_headings_and_summary_focus(base_url, browser, size, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, size, lang)
    s = pg.evaluate("""() => ({
      mains: document.querySelectorAll('main').length,
      inMain: ['workView', 'lessonView', 'classView', 'srStatus'].map((id) => !!document.getElementById(id).closest('main')),
      headings: [...document.querySelectorAll('h1, h2')].filter((h) => !h.closest('[hidden], dialog'))
        .map((h) => h.tagName + ':' + h.textContent.trim()),
      over: document.documentElement.scrollWidth - innerWidth })""")
    assert s["mains"] == 1 and all(s["inMain"]), s
    assert s["headings"][0] == "H1:" + {"ru": "Жол — репетитор", "kk": "«Жол» репетиторы"}[lang], s
    assert s["headings"][1:] == ["H2:" + {"ru": "Задача", "kk": "Есеп"}[lang],
                                 "H2:" + {"ru": "Диалог с репетитором", "kk": "Репетитормен сұхбат"}[lang]], s
    assert s["over"] <= 0
    if size == DESK:
        # одноэкранный стол: <main> — от шапки до низа окна, лист разбора — до низа <main>
        geo = pg.evaluate("""() => { const m = document.getElementById('main').getBoundingClientRect(),
          t = document.querySelector('.top').getBoundingClientRect(), p = document.getElementById('page').getBoundingClientRect();
          return [Math.round(m.top - t.bottom), Math.round(innerHeight - m.bottom), Math.round(m.bottom - p.bottom),
                  document.documentElement.scrollHeight - innerHeight]; }""")
        assert geo[0] == 0 and geo[1] == 0 and 0 < geo[2] <= 40 and geo[3] <= 0, geo
    _run(pg)
    pg.focus("#lessonBtn")
    pg.keyboard.press("Enter")
    pg.wait_for_selector("#lessonView:not([hidden])")
    assert pg.evaluate(ACTIVE) == "lessonTitle"
    title = pg.evaluate("() => { const r = document.getElementById('lessonTitle').getBoundingClientRect(); return [r.top, r.bottom, innerHeight]; }")
    assert 0 <= title[0] and title[1] <= title[2], title
    pg.keyboard.press("Tab")
    assert pg.evaluate(ACTIVE) == "copyBtn"
    if size == DESK:
        # итог прокручивается сам, страница — нет
        sc = pg.evaluate("""() => { const v = document.getElementById('lessonView'); v.scrollTop = 99999;
          return [v.scrollTop > 0, document.documentElement.scrollHeight - innerHeight]; }""")
        assert sc[0] and sc[1] <= 0, sc
    # «назад» браузера при фокусе в итоге — фокус на кнопке «Итог занятия», не на <body>
    pg.focus("#copyBtn")
    pg.go_back()
    pg.wait_for_selector("#lessonView", state="hidden")
    assert pg.evaluate(ACTIVE) == "lessonBtn"
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ кнопка темы: постоянная подпись + aria-pressed (как web/theme.js)

THEME_LABEL = {"ru": "Тёмная тема", "kk": "Қараңғы режим"}
THEME_STATE = """() => { const b = document.getElementById('themeBtn');
  return { label: b.getAttribute('aria-label'), title: b.title, text: b.querySelector('.theme-label').textContent,
           pressed: b.getAttribute('aria-pressed'), theme: document.documentElement.dataset.theme || 'system' }; }"""


def test_theme_button_constant_label_static():
    sync = _fn("syncTheme")
    assert 'const label = t("themeDark");' in sync and 'setAttribute("aria-pressed", String(isDark()))' in sync
    assert "themeLight" not in APP and "themeLight" not in (WEB / "phrases.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("size", [PHONE, DESK])
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_theme_button_constant_label_with_pressed_state(base_url, browser, size, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, size, lang, theme="light")
    if size == PHONE:
        pg.click("#menuBtn")
    light = pg.evaluate(THEME_STATE)
    pg.click("#themeBtn")
    dark = pg.evaluate(THEME_STATE)
    other = "kk" if lang == "ru" else "ru"
    pg.click(f'.top [data-lang="{other}"]')   # язык сменился — подпись на новом языке, состояние то же
    switched = pg.evaluate(THEME_STATE)
    pg.click("#themeBtn")
    back = pg.evaluate(THEME_STATE)
    for st in (light, dark):
        assert st["label"] == st["title"] == st["text"] == THEME_LABEL[lang], st
    assert light["pressed"] == "false" and dark["pressed"] == "true" and dark["theme"] == "dark"
    assert switched["label"] == switched["text"] == THEME_LABEL[other] and switched["pressed"] == "true", switched
    assert back["label"] == THEME_LABEL[other] and back["pressed"] == "false" and back["theme"] == "light", back
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ 7. поля ввода: рамка ≥3:1 до фокуса, заметное кольцо фокуса

def _rgb(css: str) -> tuple[float, float, float]:
    nums = [float(x) for x in re.findall(r"[\d.]+", css)[:3]]
    return nums[0], nums[1], nums[2]


def _contrast(a: str, b: str) -> float:
    def lum(c):
        ch = [v / 255 for v in _rgb(c)]
        ch = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in ch]
        return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]
    hi, lo = sorted([lum(a), lum(b)], reverse=True)
    return (hi + 0.05) / (lo + 0.05)


FIELD = """(sel) => { const n = document.querySelector(sel), cs = getComputedStyle(n);
  let bg = n.parentElement; while (bg && ['transparent', 'rgba(0, 0, 0, 0)'].includes(getComputedStyle(bg).backgroundColor)) bg = bg.parentElement;
  return { border: cs.borderTopColor, width: cs.borderTopWidth, shadow: cs.boxShadow, outside: getComputedStyle(bg).backgroundColor,
           inside: cs.backgroundColor }; }"""


def test_field_border_and_ring_static():
    assert "border-color: var(--line-strong); }" not in STYLE[STYLE.index("input[type=text], select { min-height: var(--ctl)"):][:200]
    assert "box-shadow: 0 0 0 3px var(--pen-tint)" not in STYLE
    assert re.search(r"\.task-panel input\[type=text\]:focus, \.task-panel select:focus, \.task-panel textarea:focus \{\s*"
                     r"background-color: var\(--paper\); box-shadow: var\(--ring\);", STYLE)
    assert "--ring: 0 0 0 2px var(--pen-line);" in STYLE


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [PHONE, DESK])
def test_field_border_and_focus_ring_contrast(base_url, browser, theme, size):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, size, "ru", theme=theme)
    for sel in ("#sampleSelect", "#studentAnswer"):
        f = pg.evaluate(FIELD, sel)
        # до фокуса: рамка видна и к фону панели, и к фону самого поля
        assert _contrast(f["border"], f["outside"]) >= 3 and _contrast(f["border"], f["inside"]) >= 3, (sel, f)
        pg.focus(sel)
        f = pg.evaluate(FIELD, sel)
        ring = re.match(r"(rgba?\([^)]*\)) 0px 0px 0px 2px", f["shadow"])
        assert ring, (sel, f)
        assert _contrast(ring.group(1), f["outside"]) >= 3 and _contrast(f["border"], f["outside"]) >= 3, (sel, f)
        pg.evaluate("() => document.activeElement.blur()")
    _run(pg)   # поле «Новый ответ» на листе разбора — та же рамка
    f = pg.evaluate(FIELD, "#dialog form.retry input")
    assert _contrast(f["border"], f["outside"]) >= 3 and _contrast(f["border"], f["inside"]) >= 3, f
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ 8. выключенная кнопка A−/A+: серый цвет вместо прозрачности

def test_text_size_disabled_without_opacity_static():
    rule = re.search(r"\.text-size-ctl button:disabled \{([^}]*)\}", STYLE).group(1)
    assert "opacity: 1" in rule and "color: var(--muted)" in rule and ".45" not in rule


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_text_size_disabled_reads(base_url, browser, theme):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, DESK, "kk", theme=theme, skip=False)
    pg.wait_for_selector("#onboarding[open]")
    s = pg.evaluate("""() => { const d = document.getElementById('textSizeDown'), u = document.getElementById('textSizeUp');
      const cd = getComputedStyle(d), cu = getComputedStyle(u), probe = document.createElement('span');
      probe.style.color = 'var(--muted)'; d.after(probe); const muted = getComputedStyle(probe).color; probe.remove();
      return { disabled: d.disabled, opacity: cd.opacity, color: cd.color, bg: cd.backgroundColor, muted,
               upBg: cu.backgroundColor, upDisabled: u.disabled }; }""")
    assert s["disabled"] and not s["upDisabled"], s
    assert s["opacity"] == "1" and s["color"] == s["muted"], s
    assert _contrast(s["color"], s["bg"]) >= 4.5, s
    assert s["bg"] != s["upBg"], s   # выключенная отличается от включённой подложкой
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------ масштаб 200 %: Tab не прячет элемент под липкой «Разобрать»

COVERED = r"""() => { const a = document.activeElement, r = a.getBoundingClientRect();
  const hit = document.elementFromPoint(r.x + r.width / 2, r.y + Math.min(r.height / 2, 12));
  return { id: a.id || a.textContent.trim().slice(0, 20), dock: document.getElementById('runBtn').classList.contains('dock'),
           under: !!hit && hit !== a && !a.contains(hit) && hit.closest('#runBtn') !== null }; }"""


def test_docked_run_button_keeps_focus_visible_static():
    phone = (WEB / "phone.css").read_text(encoding="utf-8")
    assert re.search(r"html:has\(#runBtn\.primary\.dock\) \{ scroll-padding-bottom: calc\(72px", phone)


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_docked_run_button_does_not_cover_focus(base_url, browser, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, (683, 384), lang)   # 1366×768 при масштабе 200 %
    # ученик уже видел выбор режима (прокрутил вниз и вернулся) — «Разобрать» прилипает к низу экрана
    # (ждём «Подставить пример ошибки»: она приходит после /demo/check и сдвигает панель)
    pg.wait_for_selector("#exampleBtn:not([hidden])")
    pg.evaluate("""async () => { const tick = () => new Promise((r) => requestAnimationFrame(() => r()));
      for (let i = 0; i < 5 && !document.getElementById('runBtn').classList.contains('dock'); i++) {
        scrollTo(0, document.body.scrollHeight); dispatchEvent(new Event('scroll')); await tick();
        scrollTo(0, 0); dispatchEvent(new Event('scroll')); await tick(); } }""")
    assert pg.evaluate("() => document.getElementById('runBtn').classList.contains('dock')")
    pg.focus("#studentAnswer")   # проверка идёт при прилипшей кнопке
    seen = []
    for _ in range(12):
        pg.keyboard.press("Tab")
        s = pg.evaluate(COVERED)
        seen.append(s)
        assert not s["under"], seen
        if s["id"] == "runBtn":
            break
    ctx.close()
    assert not errors, errors
