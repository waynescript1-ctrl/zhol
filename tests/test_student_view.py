"""Главная страница глазами ученика.

1. Подписи задач в списке различимы: условие целиком или без хвоста «Ответ округлите…»,
   числа из начала условия не теряются, двух одинаковых подписей нет (sampleSelect).
2. В списке — только задачи на языке интерфейса; при смене языка список перестраивается,
   «Случайная задача» берёт задачу тоже на языке интерфейса.
3. Учительское («Задача учителя», «История занятия», «Итог для учителя») — только в режиме
   учителя: /?teacher=1, запоминается в sessionStorage вкладки; ссылка — из кабинета учителя.
4. Режим «socrates» в интерфейсе называется «С вопросами» / «Сұрақтармен»; ключ данных прежний.

Статическая часть — по коду web/. Функция подписей проверяется в node на задачах из
app/demo.py. Браузерная часть (Playwright, если установлен) — 390×844 и 1366×768, ru и kk."""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
APP = (WEB / "app.js").read_text(encoding="utf-8")
HTML = (WEB / "index.html").read_text(encoding="utf-8")
CSS = (WEB / "style.css").read_text(encoding="utf-8")
PHRASES = (WEB / "phrases.js").read_text(encoding="utf-8")


def _fn(src: str, head: str) -> str:
    body = src[src.index(head):]
    return body[: body.index("\n  }\n") + 4]


# ---------------------------------------------------------------- 1. подписи задач

def _labels(samples: list[dict]) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node не установлен")
    code = (
        'const oneLine = (s) => String(s || "").replace(/\\s+/g, " ").trim();\n'
        + APP[APP.index("  const LABEL_MAX"):APP.index("  function sampleLabels(list)")]
        + _fn(APP, "  function sampleLabels(list)")
        + "\nconst list = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));\n"
        + "process.stdout.write(JSON.stringify(Object.fromEntries(sampleLabels(list))));\n"
    )
    with tempfile.TemporaryDirectory() as d:
        js, data = Path(d) / "labels.js", Path(d) / "samples.json"
        js.write_text(code, encoding="utf-8")
        data.write_text(json.dumps(samples, ensure_ascii=False), encoding="utf-8")
        out = subprocess.run([node, str(js), str(data)], capture_output=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


def _demo_samples() -> list[dict]:
    from app.demo import SAMPLES
    return [{"id": s["id"], "language": s["language"], "task": s["task"]} for s in SAMPLES]


def test_labels_distinct_and_keep_numbers():
    samples = _demo_samples()
    for lang in ("ru", "kk"):
        own = [s for s in samples if s["language"] == lang]
        labels = _labels(own)
        assert len(set(labels.values())) == len(own), labels
        for s in own:
            lab, task = labels[s["id"]], " ".join(s["task"].split())
            assert lab == task or (lab.endswith("…") and len(lab) <= 102), lab
            # числа первого предложения условия — в подписи (ими похожие задачи и отличаются)
            first = re.split(r"(?<=[.?!])\s+", task)[0]
            for num in re.findall(r"\d+(?:[.,]\d+)*", first):
                assert num in lab, (num, lab)
    # список и обрезка по длине: начало не повторяется, середина с числами не вырезается
    assert len(set(_labels(samples).values())) == len(samples)


def test_labels_same_start_get_full_text():
    """Две задачи, одинаковые до обрезки: у обеих полный текст — различимы по числам в конце."""
    head = "Тело брошено вертикально вверх с поверхности земли и через некоторое время упало обратно на землю."
    samples = [
        {"id": "a", "language": "ru", "task": head + " Найдите время полёта, если начальная скорость 20 м/с."},
        {"id": "b", "language": "ru", "task": head + " Найдите время полёта, если начальная скорость 30 м/с."},
    ]
    labels = _labels(samples)
    assert labels["a"] != labels["b"]
    assert "20 м/с" in labels["a"] and "30 м/с" in labels["b"]


def test_answer_tail_dropped_with_ellipsis():
    samples = [{"id": "63", "language": "ru", "task": "Груз массой 1,5 кг подвешен на пружине жёсткостью 160 Н/м. "
                "Найдите период колебаний. Ответ округлите до сотых, в секундах."}]
    assert _labels(samples)["63"] == "Груз массой 1,5 кг подвешен на пружине жёсткостью 160 Н/м. Найдите период колебаний. …"


def test_select_shows_no_language_suffix_and_full_text_when_cut():
    render = _fn(APP, "  function renderSamples()")
    assert "sampleLabels(list)" in render and 't("langs")' not in render
    assert "shorten(s.task, 56)" not in APP
    # полное условие под списком — когда подпись не равна условию
    assert "o.text === oneLine(s.task)" in _fn(APP, "  function syncTaskText()")


# ---------------------------------------------------------------- 2. язык списка

def test_list_filtered_by_ui_language():
    lst = _fn(APP, "  function sampleList()")
    assert "s.language === state.ui" in lst
    # задачу в работе на листе не теряем
    assert "sheet.x.sampleId" in lst
    render = _fn(APP, "  function renderSamples()")
    assert "state.listLang !== state.ui" in render and "!has(keep)" in render


def test_random_button_only_ui_language():
    block = APP[APP.index('$("randomBtn").addEventListener("click"'):]
    block = block[: block.index("\n  });\n")]
    assert "s.language === state.ui" in block
    assert "state.samples.filter((s) => s.id !== cur)" not in block


def test_programmatic_pick_goes_through_select_sample():
    assert '$("sampleSelect").value = ' not in APP


# ---------------------------------------------------------------- 3. режим учителя

def test_teacher_only_markup():
    assert re.search(r'<div class="source-switch teacher-only"', HTML)
    assert re.search(r'<details class="history teacher-only" id="history"', HTML)
    assert ":root:not(.teacher) .teacher-only" in CSS
    assert ":root:not(.teacher):not(.debug) .side-extra" in CSS


def test_teacher_flag_in_session_storage():
    head = APP[APP.index("const TEACHER"):APP.index('classList.toggle("teacher", TEACHER)')]
    assert 'sessionStorage.setItem("tutor.teacher", "1")' in head
    assert 'sessionStorage.removeItem("tutor.teacher")' in head
    assert "localStorage" not in head
    assert 'if (!TEACHER) src = "sample"' in _fn(APP, "  function setSource(src)")


def test_teacher_cabinet_links_to_teacher_mode():
    html = (WEB / "teacher.html").read_text(encoding="utf-8")
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    link = re.search(r'<a class="back-link" href="/\?teacher=1"[^>]*>([^<]+)</a>', html)
    assert link and link.group(1) == "Репетитор — режим учителя"
    assert 'aria-label="Открыть репетитора в режиме учителя" data-i18n-aria="back_aria"' in link.group(0)
    assert "back: 'Репетитор — режим учителя'," in js and "back: 'Репетитор — мұғалім режимі'," in js
    assert "back_aria: 'Открыть репетитора в режиме учителя'," in js
    assert "back_aria: 'Репетиторды мұғалім режимінде ашу'," in js


# ---------------------------------------------------------------- 4. название режима

def test_mode_renamed_but_key_kept():
    assert "Сократ" not in PHRASES.replace("«Сократ»", "")
    assert 'modeSocrates: "С вопросами"' in PHRASES and 'modeSocrates: "Сұрақтармен"' in PHRASES
    assert 'socrates: "С вопросами"' in PHRASES and 'socrates: "Сұрақтармен"' in PHRASES
    assert 'data-mode="socrates"' in HTML
    assert 'r.mode === "socrates"' in APP


# ---------------------------------------------------------------- браузер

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


PROBE = """() => {
  const vis = (e) => !!e && e.getClientRects().length > 0;
  const opts = [...document.querySelectorAll('#sampleSelect option')];
  return {
    custom: vis(document.getElementById('srcCustom')),
    tabs: vis(document.querySelector('.source-switch')),
    history: vis(document.getElementById('history')),
    summary: vis(document.getElementById('historyOpen')),
    side: vis(document.querySelector('.side-extra')),
    langs: [...new Set(opts.map((o) => o.lang))],
    labels: opts.map((o) => o.text),
    selected: document.getElementById('sampleSelect').value,
    first: opts.length ? opts[0].value : '',
    over: document.documentElement.scrollWidth > innerWidth,
    modes: [...document.querySelectorAll('.mode-switch button')].map((b) => [b.querySelector('strong').textContent, b.scrollWidth <= b.clientWidth]),
  };
}"""


def _page(br, base_url, w, h, lang, path="/"):
    ctx = br.new_context(viewport={"width": w, "height": h})
    ctx.add_init_script(
        f"localStorage.setItem('tutor.ui', JSON.stringify('{lang}'));"
        "localStorage.setItem('tutor.profile', JSON.stringify({name: 'Аян', tone: 'dos'}));")
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.goto(base_url + path)
    pg.wait_for_function("document.querySelectorAll('#sampleSelect option').length > 0")
    return ctx, pg, errors


@pytest.mark.parametrize("w,h", [(390, 844), (1366, 768)])
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_student_and_teacher_views(base_url, w, h, lang):
    from playwright.sync_api import sync_playwright

    names = {"ru": ["Объяснить", "С вопросами"], "kk": ["Түсіндіру", "Сұрақтармен"]}[lang]
    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:  # браузер Playwright не установлен
            pytest.skip(f"chromium: {e}")
        ctx, pg, errors = _page(br, base_url, w, h, lang)
        st = pg.evaluate(PROBE)
        # ученик: учительского нет, пустого бокового блока нет
        assert not (st["custom"] or st["tabs"] or st["history"] or st["summary"] or st["side"]), st
        assert st["langs"] == [lang] and len(set(st["labels"])) == len(st["labels"]) and st["labels"]
        assert st["selected"] == st["first"]
        assert not st["over"] and [m[0] for m in st["modes"]] == names and all(m[1] for m in st["modes"])
        # «Случайная задача» — на языке интерфейса
        for _ in range(4):
            pg.click("#randomBtn")
            pg.wait_for_timeout(150)
            assert pg.evaluate("document.getElementById('sampleSelect').selectedOptions[0].lang") == lang
        ctx.close()

        # режим учителя: всё учительское на месте, флаг переживает перезагрузку без параметра
        ctx, pg, errors2 = _page(br, base_url, w, h, lang, "/?teacher=1")
        st = pg.evaluate(PROBE)
        assert st["custom"] and st["tabs"] and st["history"] and st["side"], st
        assert st["langs"] == [lang] and not st["over"]
        pg.goto(base_url + "/")
        pg.wait_for_function("document.querySelectorAll('#sampleSelect option').length > 0")
        assert pg.evaluate(PROBE)["custom"]
        pg.goto(base_url + "/?teacher=0")
        pg.wait_for_function("document.querySelectorAll('#sampleSelect option').length > 0")
        assert not pg.evaluate(PROBE)["custom"]
        ctx.close()
        br.close()
    assert not errors and not errors2


def test_language_switch_rebuilds_list(base_url):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:
            pytest.skip(f"chromium: {e}")
        ctx, pg, errors = _page(br, base_url, 1366, 768, "ru")
        pg.select_option("#sampleSelect", "63")
        pg.click('.top [data-lang="kk"]')
        st = pg.evaluate(PROBE)
        assert st["langs"] == ["kk"] and st["selected"] == st["first"]
        assert pg.evaluate("document.getElementById('sampleTask').lang") == "kk"
        pg.click('.top [data-lang="ru"]')
        st = pg.evaluate(PROBE)
        assert st["langs"] == ["ru"] and st["selected"] == st["first"]
        ctx.close()
        br.close()
    assert not errors


def test_tour_opens_in_student_mode(base_url):
    """Показ /?tour=1 — свой слой поверх страницы: на скрытые элементы не опирается."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:
            pytest.skip(f"chromium: {e}")
        ctx, pg, errors = _page(br, base_url, 390, 844, "ru", "/?tour=1")
        pg.wait_for_selector(".zt-cover")
        assert not pg.evaluate("document.getElementById('srcCustom').getClientRects().length")
        ctx.close()
        br.close()
    assert not errors
