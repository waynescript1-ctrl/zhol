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


# технические слова, которых нет в подписях для учителя: они — только в мелкой строке .ready-tech
JARGON = re.compile(r"GET |POST |/health|/demo/|service worker|correct_answer|бэкенд|TUTOR_BACKEND|llamacpp", re.I)


def test_ready_labels_without_jargon():
    for lang in ("ru", "kk"):
        d = _dict(READY_JS, lang)
        bad = {k: v for k, v in d.items() if k != "foot" and JARGON.search(v)}
        assert not bad, (lang, bad)
        # маршруты для техники — в подписи внизу страницы, с пометкой, что это для технической проверки
        assert "/demo/tutor" in d["foot"] and "техни" in d["foot"].lower()


def test_ready_tech_details_are_secondary():
    """Адреса и поля — мелкой строкой (.ready-tech, 12 px) под обычной подписью, не вместо неё."""
    assert '<span class="ready-tech" hidden></span>' in READY_JS
    for tech in ["'GET /health'", "'GET /demo/samples'", "'POST /demo/tutor · sample_id='", "'web/phrases.js'"]:
        assert tech in READY_JS, tech
    css = (WEB / "ready.css").read_text(encoding="utf-8")
    block = css[css.index(".ready-tech {"):]
    block = block[:block.index("}")]
    assert "font-size: 12px" in block and "color: var(--muted)" in block


def test_ready_header_buttons_right_at_any_width():
    """Тема и Рус/Қаз прижаты вправо не только на телефоне: правило вне @media."""
    css = (WEB / "ready.css").read_text(encoding="utf-8")
    flat = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", re.sub(r"/\*.*?\*/", "", css, flags=re.S))
    assert ".topbar .nav-fit ~ .theme-btn { margin-left: auto; }" in flat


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
        # жаргон — только мелкой строкой: подпись и пояснение без него
        server = pg.locator("[data-check=server]")
        assert "/health" not in server.locator(".ready-detail").inner_text()
        assert server.locator(".ready-tech").inner_text() == "GET /health"
        sizes = pg.evaluate("""() => ['.ready-detail', '.ready-tech'].map(s =>
            parseFloat(getComputedStyle(document.querySelector('[data-check=server] ' + s)).fontSize))""")
        assert sizes[1] < sizes[0] and sizes[1] >= 12
        # команды в подсказке — целиком, без переноса посреди «run-native»
        cmds = row.locator(".ready-fix .ready-cmd")
        assert cmds.all_inner_texts() == ["make docker-run", "make run-native"]
        assert cmds.first.evaluate("e => getComputedStyle(e).whiteSpace") == "nowrap"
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
        row = pg.locator("[data-check=backend]")
        assert row.get_attribute("data-state") == "ok"
        assert row.locator(".ready-detail").inner_text() == "Модель подключена"
        assert row.locator(".ready-tech").inner_text() == "GET /demo/info · TUTOR_BACKEND=llamacpp"
        assert row.locator(".ready-fix").is_hidden()
        assert not errors, errors
    finally:
        ctx.close()


@pytest.mark.parametrize("page", ["ready.html", "teacher.html"])
@pytest.mark.parametrize("w,h", [(1366, 768), (1920, 1080), (390, 844)])
def test_header_buttons_on_the_right(base, browser, page, w, h):
    ctx, pg, errors = _page(browser, "kk", w, h)
    try:
        pg.goto(base + "/web/" + page)
        pg.wait_for_timeout(200)
        gap = pg.evaluate("""() => {
            const bar = document.querySelector('.topbar').getBoundingClientRect();
            const lang = document.querySelector('.topbar .lang').getBoundingClientRect();
            const theme = document.getElementById('themeBtn').getBoundingClientRect();
            return { right: bar.right - lang.right, between: lang.left - theme.right };
        }""")
        assert gap["right"] <= 30, gap   # у правого края (поля панели — 14–24 px)
        assert 0 <= gap["between"] <= 24, gap  # тема — рядом с языком
        assert pg.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
    finally:
        ctx.close()


# ---------- «Вопрос классу» ----------

POLL_JS = (WEB / "poll.js").read_text(encoding="utf-8")


def _poll(browser, base, lang="ru", w=1366, h=768, state=None):
    ctx, pg, errors = _page(browser, lang, w, h)
    if state is not None:  # один раз на вкладку: после перезагрузки — то, что сохранила страница
        ctx.add_init_script("if (!sessionStorage.getItem('seeded')) { sessionStorage.setItem('seeded', '1'); "
                            "localStorage.setItem('zhol.poll.v1', %s); }" % json.dumps(json.dumps(state)))
    pg.goto(base + "/web/poll.html")
    return ctx, pg, errors


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_poll_error_hides_while_typing(base, browser, lang):
    ctx, pg, errors = _poll(browser, base, lang)
    try:
        pg.click("#showBtn")
        assert pg.is_visible("#formError")
        assert pg.get_attribute("#question", "aria-invalid") == "true"
        pg.type("#question", "2 + 2 = ?")
        assert pg.is_hidden("#formError")  # причина исправлена — ошибки больше нет
        assert pg.get_attribute("#question", "aria-invalid") is None

        pg.click("#showBtn")  # вариантов нет: вторая ошибка
        assert pg.is_visible("#formError")
        opts = pg.locator("#optList input[type=text]")
        opts.nth(0).type("4")
        assert pg.is_visible("#formError")  # один вариант — ещё мало
        opts.nth(1).type("5")
        assert pg.is_hidden("#formError")
        assert not errors, errors
    finally:
        ctx.close()


STAGE = {"q": "Что покажет амперметр, если сопротивление цепи увеличить вдвое при том же напряжении?",
         "opts": [{"text": "Ток уменьшится вдвое", "typical": False},
                  {"text": "Ток увеличится вдвое", "typical": True},
                  {"text": "Ток не изменится", "typical": False},
                  {"text": "Ток станет равен нулю", "typical": False}],
         "counts": [2, 1, 1, 2], "shown": True}


def _counts(pg):
    return pg.eval_on_selector_all("#stageList .poll-row", "rows => rows.map(r => Number(r.dataset.count))")


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_poll_reset_can_be_undone(base, browser, lang):
    ctx, pg, errors = _poll(browser, base, lang, state=STAGE)
    try:
        assert _counts(pg) == [2, 1, 1, 2]
        pg.click("#resetBtn")
        assert _counts(pg) == [0, 0, 0, 0]
        assert pg.is_visible("#undoBar") and pg.is_visible("#undoBtn")
        assert ("Отменить" if lang == "ru" else "Болдырмау") in pg.inner_text("#live")  # aria-live
        pg.click("#undoBtn")
        assert _counts(pg) == [2, 1, 1, 2]
        assert pg.is_hidden("#undoBar")
        assert pg.inner_text("#live") == ("Счёт возвращён." if lang == "ru" else "Санақ қайтарылды.")
        # сохранено: после перезагрузки тот же счёт
        pg.reload()
        assert _counts(pg) == [2, 1, 1, 2]
        assert not errors, errors
    finally:
        ctx.close()


def test_poll_undo_disappears_after_5_seconds_or_new_vote(base, browser):
    ctx, pg, errors = _page(browser, "ru")
    ctx.add_init_script("localStorage.setItem('zhol.poll.v1', %s);" % json.dumps(json.dumps(STAGE)))
    try:
        pg.clock.install()
        pg.goto(base + "/web/poll.html")
        pg.click("#resetBtn")
        pg.clock.run_for(4000)
        assert pg.is_visible("#undoBar")
        pg.clock.run_for(1100)
        assert pg.is_hidden("#undoBar")  # 5 секунд прошло — сброс окончательный
        assert _counts(pg) == [0, 0, 0, 0]

        pg.click("#resetBtn")  # счёт уже нулевой: отменять нечего
        assert pg.is_hidden("#undoBar")
        pg.keyboard.press("Digit1")
        pg.keyboard.press("Digit1")
        pg.click("#resetBtn")
        assert pg.is_visible("#undoBar")
        pg.keyboard.press("Digit2")  # новый голос — прежний счёт уже не вернуть
        assert pg.is_hidden("#undoBar") and _counts(pg) == [0, 1, 0, 0]
        assert not errors, errors
    finally:
        ctx.close()


def test_poll_stage_compact_rules():
    css = (WEB / "poll.css").read_text(encoding="utf-8")
    assert "@media (min-width: 761px) and (max-height: 800px)" in css
    assert ".poll-stage-on .poll-body .nav,\n.poll-stage-on .poll-body .poll-lang { display: none; }" in css


@pytest.mark.parametrize("lang", ["ru", "kk"])
@pytest.mark.parametrize("w,h", [(1366, 768), (1280, 720), (1920, 1080)])
def test_poll_stage_fits_screen(base, browser, lang, w, h):
    """Экран класса целиком в окне: вопрос, четыре варианта, «Всего рук», кнопки и подсказка — без прокрутки;
    разделы сайта и Рус/Қаз на экране класса скрыты, на экране ввода — видны."""
    ctx, pg, errors = _poll(browser, base, lang, w, h, state=STAGE)
    try:
        m = pg.evaluate("""() => ({
            sh: document.documentElement.scrollHeight, ih: innerHeight,
            sw: document.documentElement.scrollWidth, iw: innerWidth,
            bottom: Math.max(...['#total', '.poll-actions', '.poll-keys'].map(s =>
                document.querySelector(s).getBoundingClientRect().bottom)),
            text: parseFloat(getComputedStyle(document.querySelector('.poll-row-text')).fontSize),
            count: parseFloat(getComputedStyle(document.querySelector('.poll-count')).fontSize)})""")
        assert m["sh"] <= m["ih"] and m["bottom"] <= m["ih"], m
        assert m["sw"] <= m["iw"], m
        assert m["text"] >= 20 and m["count"] >= 28, m
        assert pg.is_hidden(".topbar .nav") and pg.is_hidden(".poll-lang")
        assert pg.is_visible("#themeBtn")
        pg.click("#editBtn")
        assert pg.is_visible(".topbar .nav") and pg.is_visible(".poll-lang")
        assert not errors, errors
    finally:
        ctx.close()


def _fs(pg):
    return pg.evaluate("""() => ({on: !!document.fullscreenElement,
        cls: document.documentElement.classList.contains('poll-fs'),
        label: document.getElementById('fsBtn').textContent,
        stage: !document.getElementById('showView').hidden,
        topbar: getComputedStyle(document.querySelector('.topbar')).display})""")


def _wait_fs(pg, on: bool):
    """Полный экран включился (выключился) и страница это отметила (событие fullscreenchange)."""
    pg.wait_for_function("on => !!document.fullscreenElement === on && "
                         "document.documentElement.classList.contains('poll-fs') === on", arg=on)


def test_poll_fullscreen_without_libraries():
    assert "requestFullscreen" in POLL_JS and "e.code === 'KeyF'" in POLL_JS
    html = (WEB / "poll.html").read_text(encoding="utf-8")
    assert '<button type="button" class="poll-btn" id="fsBtn" hidden>' in html
    assert html.count("<script src=") == 3  # pwa.js, theme.js, poll.js — ничего лишнего
    for lang in ("ru", "kk"):
        d = _dict(POLL_JS, lang)
        assert "F —" in d["keys"] and "F —" not in d["keys_nofs"]


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_poll_fullscreen_button_and_keys(base, browser, lang):
    ctx, pg, errors = _poll(browser, base, lang, state=STAGE)
    try:
        on, off = ("На весь экран", "Выйти из полного экрана") if lang == "ru" else ("Толық экран", "Толық экраннан шығу")
        assert pg.is_visible("#fsBtn") and _fs(pg)["label"] == on
        pg.click("#fsBtn")
        _wait_fs(pg, True)
        s = _fs(pg)
        assert s["cls"] and s["label"] == off and s["topbar"] == "none"  # в полном экране только экран класса
        pg.keyboard.press("Digit3")  # голоса клавишами работают и в полном экране
        assert _counts(pg) == [2, 1, 2, 2]
        pg.keyboard.press("Escape")  # Esc — выход из полного экрана, вопрос остаётся на экране
        _wait_fs(pg, False)
        s = _fs(pg)
        assert not s["cls"] and s["stage"] and s["label"] == on and s["topbar"] != "none"
        pg.keyboard.press("KeyF")
        _wait_fs(pg, True)
        pg.keyboard.press("KeyF")
        _wait_fs(pg, False)
        pg.keyboard.press("Escape")  # вышли по F — следующий Esc сразу ведёт к вводу
        assert not _fs(pg)["stage"]
        pg.click("#showBtn")
        pg.keyboard.press("KeyF")
        _wait_fs(pg, True)
        pg.click("#editBtn")  # к вводу — полный экран закрывается
        _wait_fs(pg, False)
        assert not _fs(pg)["stage"]
        pg.keyboard.press("KeyF")  # на экране ввода F — обычная буква
        assert not _fs(pg)["on"]
        assert not errors, errors
    finally:
        ctx.close()


def test_poll_typical_mark_is_used_on_class_screen():
    """Пометка «типичная ошибка» не пропадает зря: на экране класса её показывает кнопка (после подсчёта)."""
    for lang in ("ru", "kk"):
        d = _dict(POLL_JS, lang)
        assert d["reveal"] in d["typical_hint"]  # подсказка при вводе называет кнопку так же, как она подписана
    assert "classList.toggle('poll-row-typical', on)" in POLL_JS


def _typical(pg):
    return pg.evaluate("""() => [...document.querySelectorAll('#stageList .poll-row')].map(r =>
        r.classList.contains('poll-row-typical') ? r.querySelector('.poll-row-note').textContent : '')""")


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_poll_reveal_typical_mistake(base, browser, lang):
    ctx, pg, errors = _poll(browser, base, lang, state=STAGE)
    try:
        note = "типичная ошибка — разберите" if lang == "ru" else "жиі кездесетін қате — талдаңыз"
        show, hide = (("Показать типичную ошибку", "Скрыть типичную ошибку") if lang == "ru"
                      else ("Жиі кездесетін қатені көрсету", "Жиі кездесетін қатені жасыру"))
        assert _typical(pg) == ["", "", "", ""]  # до кнопки класс пометку не видит
        assert pg.inner_text("#revealBtn") == show
        pg.click("#revealBtn")
        assert _typical(pg) == ["", note, "", ""]
        assert pg.inner_text("#revealBtn") == hide
        assert ("Б" if lang == "ru" else "B") in pg.inner_text("#live")
        pg.reload()  # сохраняется вместе со счётом
        assert _typical(pg) == ["", note, "", ""]

        pg.click("#resetBtn")  # голосуют заново — пометка снова скрыта
        assert _typical(pg) == ["", "", "", ""]
        pg.click("#undoBtn")  # отмена сброса возвращает и её
        assert _typical(pg) == ["", note, "", ""]
        pg.click("#revealBtn")
        assert _typical(pg) == ["", "", "", ""]
        assert pg.inner_text("#revealBtn") == show

        pg.click("#revealBtn")
        pg.click("#editBtn")  # новый показ начинается со скрытой пометки
        pg.click("#showBtn")
        assert _typical(pg) == ["", "", "", ""]
        assert not errors, errors
    finally:
        ctx.close()


def test_poll_no_reveal_button_without_mark(base, browser):
    plain = dict(STAGE, opts=[dict(o, typical=False) for o in STAGE["opts"]], reveal=True)
    ctx, pg, errors = _poll(browser, base, "ru", state=plain)
    try:
        assert pg.is_hidden("#revealBtn")
        assert _typical(pg) == ["", "", "", ""]
        assert not errors, errors
    finally:
        ctx.close()


# ---------- масштаб 200 %: фокус не под шапкой, у галочек свои имена ----------

FOCUS_POS = """() => { const a = document.activeElement, bar = document.querySelector('.topbar');
  const r = a.getBoundingClientRect(), b = bar.getBoundingClientRect();
  const sticky = getComputedStyle(bar).position === 'sticky';
  const key = a.id || a.tagName + ':' + [...document.querySelectorAll(a.tagName)].indexOf(a);
  return { name: key, inBar: !!a.closest('.topbar'),
           top: r.top, bottom: r.bottom, barBottom: sticky ? b.bottom : 0, ih: innerHeight }; }"""


@pytest.mark.parametrize("lang", ["ru", "kk"])
@pytest.mark.parametrize("w,h", [(683, 384), (683, 600), (1366, 500)])
def test_poll_focus_not_under_sticky_header(base, browser, lang, w, h):
    """1366×768 при масштабе 200 % — окно 683×384: Tab и Shift+Tab по форме — поле, вариант, галочка
    видны целиком, не под шапкой (липкой — на 683×600 она в две строки)."""
    ctx, pg, errors = _poll(browser, base, lang, w, h)
    try:
        pg.click("#addOpt")
        pg.click("#addOpt")
        pg.focus("#showBtn")
        seen = set()
        for key in ["Shift+Tab"] * 15 + ["Tab"] * 15:
            pg.keyboard.press(key)
            f = pg.evaluate(FOCUS_POS)
            if f["inBar"]:
                continue
            seen.add(f["name"])
            assert f["top"] >= f["barBottom"] - 0.5 and f["bottom"] <= f["ih"] + 0.5, (key, f)
        assert len(seen) >= 12  # прошли вопрос, 4 поля, 4 галочки, «Убрать», «Показать классу»
        assert not errors, errors
    finally:
        ctx.close()


def test_poll_scroll_padding_follows_header():
    css = (WEB / "poll.css").read_text(encoding="utf-8")
    assert "html { scroll-padding-top: calc(var(--poll-head, 72px) + 8px); }" in css
    assert "@media (max-width: 800px) { html { scroll-padding-top: calc(var(--poll-head, 130px) + 8px); } }" in css
    assert "root.style.setProperty('--poll-head'" in POLL_JS and "new ResizeObserver(syncHead)" in POLL_JS


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_poll_typical_checkboxes_have_unique_names(base, browser, lang):
    ctx, pg, errors = _poll(browser, base, lang)
    try:
        pg.click("#addOpt")
        names = pg.eval_on_selector_all("#optList .poll-typical input", "cs => cs.map(c => c.getAttribute('aria-label'))")
        want = (["Вариант А: типичная ошибка", "Вариант Б: типичная ошибка", "Вариант В: типичная ошибка"] if lang == "ru"
                else ["A нұсқасы: жиі кездесетін қате", "B нұсқасы: жиі кездесетін қате", "C нұсқасы: жиі кездесетін қате"])
        assert names == want
        # видимая подпись входит в имя (голосовое управление находит галочку по ней)
        visible = pg.inner_text("#optList .poll-typical span")
        assert all(visible in n for n in names)
        assert not errors, errors
    finally:
        ctx.close()
