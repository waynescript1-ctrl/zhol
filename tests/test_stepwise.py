"""Главная ученика: в «Объяснить» шаги решения открываются по одному, примеры — сначала на языке интерфейса.

«Объяснить»: разбор ошибки виден сразу, шаги — по кнопке «Ещё подсказка» / «Тағы кеңес» (ключ next тона),
проверочный вопрос — после последнего шага; итог занятия пишет, сколько шагов открыто.
Строки — через node (временный .js, tests/_node.py), код — по тексту web/app.js, поведение — в браузере
(Playwright, если установлен; иначе пропуск)."""
from __future__ import annotations

import json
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

from _node import run_node

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
APP = (WEB / "app.js").read_text(encoding="utf-8")
PHRASES = (WEB / "phrases.js").read_text(encoding="utf-8")
NODE = shutil.which("node")

DUMP = r"""
const window = {};
%s
const out = {};
for (const lang of ["ru", "kk"]) {
  const U = window.UI[lang];
  out[lang] = {
    sub: U.modeExplainSub,
    hintsAll: U.hintsAll === undefined ? null : String(U.hintsAll),
    steps13: U.hintsSteps(1, 3, 1), steps03: U.hintsSteps(0, 3, 1), steps25x2: U.hintsSteps(2, 5, 2),
    next: ["dos", "ustaz", "short"].map((t) => window.TONE[lang][t].next),
  };
}
process.stdout.write(JSON.stringify(out));
"""


def _fn(name: str) -> str:
    body = APP[APP.index(f"function {name}("):]
    return body[: body.index("\n  }\n")]


@pytest.fixture(scope="module")
def strings():
    if not NODE:
        pytest.skip("node не найден")
    out = run_node(NODE, DUMP % PHRASES)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_explain_mode_caption_is_true(strings):
    assert strings["ru"]["sub"] == "Сразу ошибка, шаги по одному"
    assert strings["kk"]["sub"] == "Қате бірден, қадамдар біртіндеп"
    for lang in ("ru", "kk"):
        assert strings[lang]["hintsAll"] is None   # «показаны сразу» больше не пишется


def test_report_counts_opened_steps(strings):
    ru, kk = strings["ru"], strings["kk"]
    assert ru["steps13"] == "в «Объяснить» открыто 1 из 3 шагов решения"
    assert ru["steps03"] == "в «Объяснить» открыто 0 из 3 шагов решения"
    assert ru["steps25x2"] == "в «Объяснить» открыто 2 из 5 шагов решения за 2 разбора"
    assert kk["steps13"] == "«Түсіндіру» режимінде 3 қадамның 1-еуі ашылды"
    assert kk["steps03"] == "«Түсіндіру» режимінде 3 қадамның бірде-біреуі ашылмады"
    assert kk["steps25x2"] == "«Түсіндіру» режимінде 2 талдаудағы 5 қадамның 2-еуі ашылды"


def test_every_tone_has_next_button(strings):
    assert strings["ru"]["next"][0] == "Ещё подсказка"
    assert strings["kk"]["next"][0] == "Тағы кеңес"
    for lang in ("ru", "kk"):
        assert all(strings[lang]["next"]), lang


def test_explain_block_shows_diagnosis_only():
    fn = _fn("explainBlock")
    assert "sheet.revealed = 1" in fn and "sheet.parts = parts" in fn
    # проверочный вопрос — только когда открыто всё (у неверного ответа без шагов — сразу)
    assert "if (sheet.revealed >= hintTotal(r))" in fn
    hint = _fn("renderHint")
    assert 'const explain = r.mode !== "socrates"' in hint and "sheet.parts.push" in hint
    inputs = _fn("renderInputs")
    assert "const complete = sheet.revealed >= total;" in inputs
    assert 'r.mode !== "socrates" ||' not in inputs


def test_samples_only_ui_language():
    # раньше задачи сортировались (сначала язык интерфейса); теперь в списке только они
    fn = _fn("renderSamples")
    assert "const list = sampleList();" in fn
    assert "s.language === state.ui" in _fn("sampleList")


# ------------------------------------------------------------ браузер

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


def _open(browser, base_url, lang):
    pg = browser.new_page(viewport={"width": 1366, "height": 768})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.add_init_script("try { localStorage.setItem('tutor.think', '0'); } catch (e) {}")  # без паузы «Подумай»
    pg.goto(base_url + "/")
    pg.click(f"#onboarding [data-lang={lang}]")
    pg.fill("#obName", "Айгерим")
    pg.click("#obSubmit")
    pg.locator("#sampleSelect option").first.wait_for(state="attached", timeout=10000)
    return pg, errors


def _lang_of_first_option(pg):
    return pg.evaluate("""async () => {
      const list = await (await fetch('/demo/samples')).json();
      const sel = document.getElementById('sampleSelect');
      const lang = (id) => (list.find((s) => s.id === id) || {}).language;
      return { first: lang(sel.options[0].value), picked: lang(sel.value) };
    }""")


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_first_sample_in_ui_language(base_url, browser, lang):
    pg, errors = _open(browser, base_url, lang)
    got = _lang_of_first_option(pg)
    pg.close()
    assert got == {"first": lang, "picked": lang}
    assert not errors


@pytest.mark.parametrize("lang,more,report", [
    ("ru", "Ещё подсказка", r"в «Объяснить» открыто (\d+) из (\d+) шаг"),
    ("kk", "Тағы кеңес", r"«Түсіндіру» режимінде (\d+) қадамның (\d+)-"),
])
def test_explain_steps_one_by_one(base_url, browser, lang, more, report):
    pg, errors = _open(browser, base_url, lang)
    pg.click('[data-mode="explain"]')
    # задача с неверным ответом из набора на языке интерфейса
    sid = pg.evaluate("""async (lang) => {
      const list = await (await fetch('/demo/samples')).json();
      return list.find((s) => s.language === lang && s.student_answer).id;
    }""", lang)
    pg.select_option("#sampleSelect", sid)
    pg.click("#exampleBtn")
    pg.click("#runBtn")
    nxt = pg.locator(".tail .next")
    nxt.wait_for(timeout=20000)
    assert pg.locator(".entry.diag").count() == 1          # разбор ошибки виден сразу
    assert pg.locator(".entry.path li").count() == 0       # шагов ещё нет
    assert pg.locator(".entry.check").count() == 0         # проверочного вопроса тоже
    assert nxt.inner_text().strip() == more
    total = int(pg.inner_text(".tail .soc-count").split("/")[1])
    # «Читать вслух» читает только показанное: пока это один разбор
    assert len(pg.evaluate("() => document.querySelector('.entry.diag').speakEntries().map((n) => n.className)")) == 1
    assert total >= 1
    nxt.click()
    assert pg.locator(".entry.path li").count() == 1
    assert pg.locator(".entry.check").count() == 0 or total == 1
    opened = 1
    while pg.locator(".tail .next").count():
        pg.locator(".tail .next").click()
        opened += 1
        assert pg.locator(".entry.path li").count() == opened
    assert opened == total
    assert pg.locator(".entry.check").count() == 1         # после последнего шага
    spoken = pg.evaluate("() => document.querySelector('.entry.diag').speakEntries().map((n) => n.className)")
    assert len(spoken) == 3 and "path" in spoken[1] and "check" in spoken[2]
    pg.click("#lessonBtn")
    m = re.search(report, pg.inner_text("#lessonView"))
    pg.close()
    assert m, "в итоге нет строки о шагах"
    if lang == "ru":
        assert (int(m.group(1)), int(m.group(2))) == (total, total)
    else:
        assert (int(m.group(2)), int(m.group(1))) == (total, total)
    assert not errors
