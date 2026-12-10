"""Кабинет учителя (web/teacher.*): прокрутка к сводке, отступ под шапкой, отчёт CSV из данных страницы,
свой CSV с русскими и казахскими колонками, ключ ответов к листку, печать, скрытие имён, подписи.

Статические проверки — по коду; чистые функции teacher.js — в node (если он есть); поведение страницы —
в браузере (Playwright, если установлен; иначе пропуск)."""
from __future__ import annotations

import csv
import io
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
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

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


# ---------------------------------------------------------------- свой CSV: русские и казахские колонки, шаблон

@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from app.server import app
    with TestClient(app) as c:
        yield c


def post_csv(client, text: str, **params):
    return client.post("/class/check", content=text.encode("utf-8"), params=params,
                       headers={"Content-Type": "text/csv"})


RU_HEAD = "Задача; Верный ответ; Ответ ученика; Ученик; Тема; Предмет"
KK_HEAD = "Есеп; Дұрыс жауап; Оқушы жауабы; Оқушы; Тақырып; Пән"


@pytest.mark.parametrize("head", [RU_HEAD, KK_HEAD, RU_HEAD.upper(), "  задача ;верный_ответ;ОТВЕТ  УЧЕНИКА;ученик;тема;предмет"])
def test_own_csv_with_localized_columns(client, head):
    body = head.replace("; ", ";") + "\nНайдите 15% от 240.;36;36;Аня;проценты;Математика\n" \
                                     "Найдите 15% от 240.;36;3,6;Боря;проценты;Физика\n"
    r = post_csv(client, body)
    assert r.status_code == 200, r.json()
    data = r.json()
    assert data["summary"]["checked"] == 2 and data["summary"]["correct"] == 1
    assert [x["student"] for x in data["rows"]] == ["Аня", "Боря"]
    assert [x["topic"] for x in data["rows"]] == ["проценты", "проценты"]
    # предмет словом — тем же кодом, что в примерах (подпись на странице — на языке интерфейса)
    assert [x["subject"] for x in data["rows"]] == ["math", "physics"]


def test_header_synonyms_yo_and_kk_variants():
    from app.classroom import header_key
    assert header_key("Оқушының жауабы") == "student_answer"
    assert header_key("ОҚУШЫ ЖАУАБЫ") == "student_answer"
    assert header_key("Тип ошибки") == "error_type" and header_key("Қате түрі") == "error_type"
    assert header_key("Тема") == "topic" and header_key("Тақырып") == "topic"
    assert header_key("correct_answer") == "correct_answer" and header_key("Correct Answer") == "correct_answer"
    assert header_key("Своя колонка") == "своя_колонка"


def test_missing_localized_column_named(client):
    r = post_csv(client, "Задача;Ответ ученика\nx;1\n")
    assert r.status_code == 400
    assert r.json()["message"] == "В файле нет нужных колонок: верный ответ (correct_answer)."


def node_value(block_name: str, expr: str) -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("нет node")
    from _node import run_node
    block = JS[JS.index(f"/* {block_name}:begin */"):JS.index(f"/* {block_name}:end */")]
    # JSON: text-режим subprocess превращает \r\n в \n, а переводы строк здесь проверяются
    out = run_node(node, block + f"\nprocess.stdout.write(JSON.stringify({expr}));\n")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_template_csv_passes_class_check(client):
    text = node_value("template", "TEMPLATE_CSV")
    assert text.startswith("﻿") and "\r\n" in text
    lines = text.lstrip("﻿").splitlines()
    assert lines[0] == "student;task;correct_answer;student_answer;topic;subject"
    assert len(lines) == 3
    data = post_csv(client, text).json()
    assert data["summary"]["checked"] == 2
    assert [x["correct"] for x in data["rows"]] == [True, False]
    assert {x["language"] for x in data["rows"]} == {"ru", "kk"}
    # у тем шаблона есть казахские названия: в kk-кабинете они переведены
    from app.classroom import topic_names_kk
    assert {x["topic"] for x in data["rows"]} <= set(topic_names_kk())


def test_template_button_and_hint():
    assert re.search(r'<button[^>]*id="template"[^>]*data-i18n="template"', HTML)
    assert "$('template').addEventListener('click', downloadTemplate)" in JS
    for word in ("«Задача»", "«Верный ответ»", "«Ответ ученика»", "«Есеп»", "«Дұрыс жауап»", "«Оқушы жауабы»"):
        assert word in JS, word
    assert "Разделитель — запятая или точка с запятой" in JS and "Бөлгіш — үтір немесе нүктелі үтір" in JS


# ---------------------------------------------------------------- отчёт CSV в браузере из данных страницы

def browser_csv(data: dict, ui: str, pct: bool) -> str:
    """reportCsv из teacher.js в node: подписи тем и ошибок — те же словари, что у сервера."""
    node = shutil.which("node")
    if not node:
        pytest.skip("нет node")
    from _node import run_node
    from app.classroom import error_type_names, topic_names_kk
    block = JS[JS.index("/* csv:begin */"):JS.index("/* csv:end */")]
    names = {"topics": topic_names_kk(), "errors": error_type_names()[ui]}
    script = block + """
const inp = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const names = { topic: (x) => (inp.ui === 'kk' && x ? inp.names.topics[x] || x : x), error: (k) => inp.names.errors[k] || k };
process.stdout.write(JSON.stringify(reportCsv(inp.data, inp.ui, names, inp.pct)));
"""
    out = run_node(node, script, stdin=json.dumps({"data": data, "ui": ui, "names": names, "pct": pct}))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


EDGE_ROWS = [
    {"student": "Аня", "task": "=1+2", "correct_answer": "3", "student_answer": "-x", "topic": "дроби",
     "subject": "math", "error_type": "sign"},
    {"student": "Боря \"Б\"", "task": "Задача; с точкой с запятой\nи переводом строки", "correct_answer": "4",
     "student_answer": "4", "topic": "производная сложной функции", "subject": "math"},
    {"student": "Вика", "task": "", "correct_answer": "1", "student_answer": "1"},
    {"student": "Гена", "task": "2+2", "correct_answer": "4", "student_answer": "+5", "subject": "physics",
     "error_type": "chain_rule"},
]


@pytest.mark.parametrize("ui", ["ru", "kk"])
@pytest.mark.parametrize("source", ["demo", "edge"])
def test_browser_csv_matches_server_report(client, ui, source):
    """Без колонки процентов файл из браузера байт в байт совпадает с серверным report_csv."""
    if source == "demo":
        body = (WEB / "teacher.demo.csv").read_bytes()
        data = client.post("/class/check", content=body, headers={"Content-Type": "text/csv"}).json()
        server = client.post(f"/class/check?format=csv&sep=semicolon&ui_lang={ui}", content=body,
                             headers={"Content-Type": "text/csv"}).content
    else:
        data = client.post("/class/check", json=EDGE_ROWS).json()
        server = client.post(f"/class/check?format=csv&sep=semicolon&ui_lang={ui}", json=EDGE_ROWS).content
    ours = browser_csv(data, ui, pct=False)
    assert ours.encode("utf-8") == server


@pytest.mark.parametrize("ui,head", [("ru", "Доля верных, %"), ("kk", "Дұрыс жауап үлесі, %")])
def test_browser_csv_has_sortable_percent(client, ui, head):
    import csv
    import io
    body = (WEB / "teacher.demo.csv").read_bytes()
    data = client.post("/class/check", content=body, headers={"Content-Type": "text/csv"}).json()
    text = browser_csv(data, ui, pct=True)
    assert text.startswith("﻿") and text.endswith("\r\n")
    table = list(csv.reader(io.StringIO(text.lstrip("﻿"), newline=""), delimiter=";"))
    heads = [i for i, line in enumerate(table) if head in line[1:]]
    assert len(heads) == 4  # по предметам, темам, языкам и ученикам
    for i in heads:
        col = table[i].index(head)
        for line in table[i + 1:]:
            if not line or not line[0]:
                break
            total, correct = int(line[1]), int(line[2])
            assert line[col] == str(round(100 * correct / total))
    share = next(line for line in table if line and line[0] == head)
    assert share[1] == str(round(100 * data["summary"]["correct"] / data["summary"]["checked"]))


def test_export_button_does_not_recheck():
    fn = JS[JS.index("function exportCsv()"):]
    fn = fn[:fn.index("\n  }\n")]
    assert "fetch(" not in fn and "reportCsv(state.data" in fn
    assert "'synyp-qorytyndysy'" in fn and "'otchet-klassa'" in fn


def test_export_in_browser_without_request(browser, base_url):
    ctx, page, errors = open_page(browser, base_url, lang="kk", reduced="reduce")
    try:
        load_demo(page)
        calls = []
        page.on("request", lambda rq: calls.append(rq.url) if "/class/check" in rq.url else None)
        with page.expect_download() as dl:
            page.click("#export")
        d = dl.value
        assert d.suggested_filename == "synyp-qorytyndysy.csv"
        raw = Path(d.path()).read_bytes()
        assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw
        assert raw.decode("utf-8-sig").splitlines()[0].startswith("№;id;Оқушы;Пән;Тақырып")
        assert "Дұрыс жауап үлесі, %" in raw.decode("utf-8-sig")
        assert calls == [] and not errors, (calls, errors)
    finally:
        ctx.close()


# ---------------------------------------------------------------- листок и ключ: одна страница A4

def pdf_pages(data: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page(?![s\w])", data))


def test_sheet_date_day_first():
    fn = JS[JS.index("async function renderSheet()"):JS.index("function openSheet()")]
    assert "fmtDay(Date.now())" in fn and "toLocaleDateString" not in fn
    assert "margin: 12mm;" in CSS


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_sheet_and_key_fit_one_a4_page(browser, base_url, lang):
    ctx, page, errors = open_page(browser, base_url, lang=lang, reduced="reduce")
    try:
        load_demo(page)
        page.click("#sheet-open")
        page.wait_for_selector("#sheet-print:not([disabled])")
        meta = page.inner_text(".sheet-meta")
        assert re.search(r"\b\d{2}\.\d{2}\.\d{4}\b", meta), meta
        page.emulate_media(media="print")
        assert pdf_pages(page.pdf(format="A4")) == 1
        page.emulate_media(media="screen")
        # ключ: ответы к задачам листка, печать — отдельной страницей
        page.click("#sheet-key-open")
        page.wait_for_selector("#sheet-key-box li")
        n_tasks = page.evaluate("() => document.querySelectorAll('.sheet-tasks > li').length")
        assert page.evaluate("() => document.querySelectorAll('.key-list > li .key-ans').length") == n_tasks
        assert not page.query_selector(".key-list .muted.key-ans")  # у каждой задачи листка есть ответ
        page.evaluate("() => { window.print = () => {}; }")
        page.click("#sheet-key-print")
        page.emulate_media(media="print")
        visible = page.evaluate("""() => ({
          key: !!document.querySelector('#sheet-key-box').getClientRects().length,
          sheet: !!document.querySelector('#sheet .sheet-page').getClientRects().length })""")
        assert visible == {"key": True, "sheet": False}
        assert pdf_pages(page.pdf(format="A4")) == 1
        # после печати (afterprint) режим ключа снимается сам
        assert not page.evaluate("() => document.body.classList.contains('print-key')")
        page.emulate_media(media="screen")
        # обычная «Печать» листка ключ не печатает
        page.click("#sheet-print")
        page.emulate_media(media="print")
        visible = page.evaluate("""() => ({
          key: !!document.querySelector('#sheet-key-box').getClientRects().length,
          sheet: !!document.querySelector('#sheet .sheet-page').getClientRects().length })""")
        assert visible == {"key": False, "sheet": True}
        assert not errors, errors
    finally:
        ctx.close()


# ---------------------------------------------------------------- печать отчёта

def test_report_print_rules():
    tail = CSS[CSS.index("/* ---------- Печать отчёта"):]
    for sel in ("#journal-wrap", ".is-empty", ".em-lead", ".pairs-lead", "#rating > p.muted", ".page-hero"):
        assert sel in tail, sel
    assert "font-size: 11px !important;" in tail
    assert "window.addEventListener('beforeprint', renderPrintHead);" in JS
    for fn in ("function renderErrors", "function renderPairs", "function renderLessons"):
        body = JS[JS.index(fn):]
        assert "classList.toggle('is-empty'" in body[:body.index("\n  }\n")], fn


@pytest.mark.parametrize("lang,title", [("ru", "Отчёт по классу · Жол"), ("kk", "Сынып бойынша қорытынды · Жол")])
def test_report_print_head_and_fonts(browser, base_url, lang, title):
    ctx, page, errors = open_page(browser, base_url, lang=lang, reduced="reduce")
    try:
        load_demo(page)
        page.emulate_media(media="print")
        page.set_viewport_size({"width": 703, "height": 1032})  # ширина A4 без полей 12 мм
        got = page.evaluate("""() => {
          const shown = (s) => { const el = document.querySelector(s); return !!el && !!el.getClientRects().length; };
          const small = [];
          document.querySelectorAll('#errmap *').forEach((el) => {
            if (!el.getClientRects().length) return;
            if (![...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) return;
            const fs = parseFloat(getComputedStyle(el).fontSize);
            if (fs < 11) small.push(el.className + ':' + fs);
          });
          return { head: shown('.print-head'), title: document.getElementById('print-title').textContent,
                   meta: document.getElementById('print-meta').textContent,
                   journal: shown('#journal-wrap'), hero: shown('.page-hero'), help: shown('#rating > p.muted'),
                   map: shown('#errmap'), small };
        }""")
        assert got["head"] and got["title"] == title and got["map"]
        assert re.search(r"\d{2}\.\d{2}\.\d{4}$", got["meta"]), got["meta"]
        assert not got["journal"] and not got["hero"] and not got["help"]
        assert got["small"] == [], got["small"]
        assert pdf_pages(page.pdf(format="A4")) <= 3
        assert not errors, errors
    finally:
        ctx.close()


# ---------------------------------------------------------------- задача, которую решают сейчас

def pure_run(expr: str, data: dict):
    node = shutil.which("node")
    if not node:
        pytest.skip("нет node")
    from _node import run_node
    block = JS[JS.index("/* pure:begin */"):JS.index("/* pure:end */")]
    script = block + "\nconst d = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n" \
                     "process.stdout.write(JSON.stringify(" + expr + "));\n"
    out = run_node(node, script, stdin=json.dumps(data))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def lesson(name, tasks, draft=False, started=1000):
    return {"student": {"name": name, "group": ""}, "started": started, "ended": started + 60, "draft": draft,
            "tasks": tasks}


def task(topic, status, answers):
    return {"subject": "math", "topic": topic, "status": status, "answers": answers}


def test_live_task_of_ongoing_lesson_not_counted():
    """Черновик идущего занятия: последняя «прервана» ещё решается — без итога, в трудное не идёт.
    Та же задача в законченном занятии (или не последняя в черновике) — прервана после неверного ответа."""
    data = {"entries": [
        lesson("Аня", [task("дроби", "unsolved", 1), task("корни", "interrupted", 2)], draft=True),
        lesson("Боря", [task("степени", "interrupted", 1), task("корни", "solvedFirst", 0)], draft=True),
        lesson("Вика", [task("логарифмы", "interrupted", 1)], draft=False),
        lesson("Гена", [task("корни", "solvedFirst", 0)]),
    ]}
    got = pure_run("{ weak: weakTopics(d).map((x) => x.topic).sort(), "
                   "live: d.entries.map((e) => e.tasks.map((x, i) => pureLive(e, i, x))) }", data)
    assert got["weak"] == ["дроби", "логарифмы", "степени"]
    assert got["live"] == [[False, True], [False, False], [False], [False]]
    # пары: у Ани по корням итога нет — в пару с Геной она не попадает
    pairs = pure_run("pairs(d)", data)
    assert all(p["who"] != "Аня" or all(t["topic"] != "корни" for t in p["topics"]) for p in pairs)


def test_lessons_hard_list_skips_live_task(browser, base_url):
    now = 1_765_000_000_000
    journal = {"v": 1, "entries": [
        lesson("Аня", [dict(task("дроби", "unsolved", [{"t": "1/3"}]), task="1/2+1/3", language="ru"),
                       dict(task("корни", "interrupted", [{"t": "5"}]), task="√16", language="ru")],
               draft=True, started=now),
    ]}
    storage = {"tutor.class": json.dumps(journal, ensure_ascii=False)}
    ctx, page, errors = open_page(browser, base_url, lang="ru", reduced="reduce", storage=storage)
    try:
        page.click("#local")
        page.wait_for_selector("#lessons:not([hidden]) .hard-list")
        hard = page.inner_text("#lessons .hard-list")
        assert "дроби" in hard and "корни" not in hard
        assert "но не входит ни в «Где класс ошибался чаще», ни в план" in page.inner_text("#lessons")
        assert not errors, errors
    finally:
        ctx.close()


# ---------------------------------------------------------------- план: без повтора заголовка

def plan_input(client, lang):
    from app.classroom import error_type_names
    d = client.post("/class/check", content=(WEB / "teacher.demo.csv").read_bytes(),
                    headers={"Content-Type": "text/csv"}).json()
    return {"rows": d["rows"], "top_errors": d["summary"]["top_errors"], "students": d["summary"]["students"],
            "entries": [], "errorNames": error_type_names()[lang], "lang": lang}


def test_plan_question_shared_by_those_who_have_one(client):
    """В примере у двух ошибок один и тот же вопрос, у третьей его нет: вопрос — один раз над списком."""
    p = pure_run("plan(d)", plan_input(client, "ru"))
    assert p["question"] == "На каком шаге могла появиться ошибка?"
    assert all(e["question"] == "" for e in p["errors"]) and len(p["errors"]) == 3
    # разные вопросы остаются у своих ошибок
    data = plan_input(client, "ru")
    for r in data["rows"]:
        if r.get("error_type") == "implication_as_and" and r.get("answer"):
            r["answer"]["check_question"] = "Когда импликация ложна?"
    p = pure_run("plan(d)", data)
    assert p["question"] == "" and sorted(e["question"] for e in p["errors"])[1:] == [
        "Когда импликация ложна?", "На каком шаге могла появиться ошибка?"]
    # единственный вопрос — у своей ошибки, не над списком
    data = plan_input(client, "ru")
    for r in data["rows"]:
        if r.get("error_type") == "implication_as_and" and r.get("answer"):
            r["answer"]["check_question"] = ""
    p = pure_run("plan(d)", data)
    assert p["question"] == "" and [bool(e["question"]) for e in p["errors"]] == [True, False, False]


def test_plan_renders_no_discuss_line():
    fn = JS[JS.index("function renderPlan()"):JS.index("let planFrom = null;")]
    assert "plan_discuss" not in JS and "Разберите с классом" not in JS and "Сыныппен талдаңыз" not in JS
    assert "(e.question ? '<p class=\"plan-q\">" in fn


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_plan_items_have_heading_once(browser, base_url, lang):
    ctx, page, errors = open_page(browser, base_url, lang=lang, reduced="reduce")
    try:
        load_demo(page)
        page.click("#plan-open")
        page.wait_for_selector("#plan:not([hidden]) .plan-errors li")
        items = page.evaluate("""() => [...document.querySelectorAll('#plan .plan-errors > li')].map((li) => ({
          head: li.querySelector('.plan-err-name').textContent,
          rest: [...li.querySelectorAll('p:not(.plan-err-name)')].map((p) => p.textContent) }))""")
        assert len(items) == 3
        for it in items:
            assert all(it["head"].lower() not in r.lower() for r in it["rest"]), it
        # вопрос проверки на языке кабинета (ui_lang) у ошибок примера один — он над списком, один раз
        assert page.eval_on_selector_all("#plan .plan-q", "els => els.length") == 1
        assert page.query_selector("#plan .plan-q-shared")
        assert not errors, errors
    finally:
        ctx.close()


# ---------------------------------------------------------------- подписи

def i18n(lang: str) -> dict:
    """Строки словаря I18N кабинета (ru или kk) как есть: ключ → текст."""
    body = JS[JS.index("const I18N = {"):JS.index("const LANG_KEY")]
    ru, kk = body.index("\n    ru: {"), body.index("\n    kk: {")
    part = body[ru:kk] if lang == "ru" else body[kk:]
    return {k: v.replace("\\'", "'") for k, v in re.findall(r"^      (\w+): '((?:[^'\\]|\\.)*)',?$", part, re.M)}


def test_labels_natural_ru_kk():
    ru, kk = i18n("ru"), i18n("kk")
    assert ru["lessons_hard_item"] == "{n} {wn} · {s} {w}" and kk["lessons_hard_item"] == "{n} есеп · {s} оқушы"
    assert "wn: ruPlural(h.n, 'задача', 'задачи', 'задач')" in JS
    assert "w: ruPlural(h.who.size, 'ученик', 'ученика', 'учеников')" in JS
    for k in ("lessons_files_src", "em_from_merged", "lessons_title_merged"):
        assert "ПК" not in ru[k] and "+" not in ru[k] and "+" not in kk[k] and "файлдар:" not in kk[k], k
    assert ru["open"] == ru["col_open"] == "Ответы" and kk["col_open"] == "Жауаптар"
    assert not any(v in ("Записи", "Жазбалар") for v in list(ru.values()) + list(kk.values()))
    assert ru["print_report"] == "Печать отчёта" and kk["print_report"] == "Қорытындыны басып шығару"
    assert 'id="print" data-i18n="print_report"' in (WEB / "teacher.html").read_text(encoding="utf-8")


def test_support_threshold_explained():
    from app.classroom import HELP_BELOW
    assert HELP_BELOW == 0.6  # «меньше, чем 3 из 5» в подсказке держится на этом пороге
    ru, kk = i18n("ru"), i18n("kk")
    assert ru["support_hint"] == "Верных ответов меньше, чем 3 из 5"
    assert kk["support_hint"] == "Дұрыс жауаптары 5 ішінен 3-тен аз"
    assert "меньше, чем 3 из 5" in ru["help_note"] and "5 ішінен 3-тен аз" in kk["help_note"]
    assert """title="' + esc(t('support_hint'))""" in JS


@pytest.mark.parametrize("lang,item", [("ru", r"^\d+ (задача|задачи|задач) · \d+ (ученик|ученика|учеников)$"),
                                       ("kk", r"^\d+ есеп · \d+ оқушы$")])
def test_lessons_labels_in_page(browser, base_url, lang, item):
    ctx, page, errors = open_page(browser, base_url, lang=lang, reduced="reduce")
    try:
        load_demo(page)
        chip = page.get_attribute("#help-first .chip.support", "title")
        assert chip == i18n(lang)["support_hint"]
        assert page.inner_text("#print") == i18n(lang)["print_report"]
        page.click("#local")
        page.click("#lessons-demo")
        page.wait_for_selector("#lessons .hard-list li")
        counts = page.eval_on_selector_all("#lessons .hard-list .hard-n", "els => els.map((e) => e.textContent)")
        assert counts and all(re.match(item, c) for c in counts), counts
        assert not errors, errors
    finally:
        ctx.close()


# ---------------------------------------------------------------- пример класса: пары и физика

def test_demo_class_has_pairs_and_physics(client):
    """В примере класса видны «Пары взаимопомощи» (помощник сам справляется: не «Нужна поддержка»)
    и есть физика на обоих языках: мёртвая петля, h = 2,5R (2,5 · 2,6 = 6,5 м; 2,5 · 5,1 = 12,75 м)."""
    from app.classroom import DEMO_ANSWERS
    demo = list(csv.DictReader(io.StringIO((WEB / "teacher.demo.csv").read_text(encoding="utf-8"))))
    phys = [r for r in demo if r["subject"] == "physics"]
    assert {r["language"] for r in phys} == {"ru", "kk"} and 1 <= len(phys) <= 2
    assert DEMO_ANSWERS["48"] == "6,5" and DEMO_ANSWERS["65"] == "12,75"
    assert 2.5 * 2.6 == pytest.approx(6.5) and 2.5 * 5.1 == pytest.approx(12.75)
    got = pure_run("pairs(d)", plan_input(client, "ru"))
    assert [(p["who"], p["mate"], [t["topic"] for t in p["topics"]]) for p in got] == [
        ("Дана", "Нурлан", ["мёртвая петля"]),
        ("Ерлан", "Айгерим", ["расчёт по недостатку"]),
        ("Мадина", "Айгерим", ["расчёт по недостатку"]),
    ]
    data = client.post("/class/check", content=(WEB / "teacher.demo.csv").read_bytes(),
                       headers={"Content-Type": "text/csv"}).json()
    helpers = {s["key"]: s["needs_help"] for s in data["summary"]["students"]}
    assert helpers["Нурлан"] is False and helpers["Айгерим"] is False


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_demo_pairs_shown(browser, base_url, lang):
    ctx, page, errors = open_page(browser, base_url, lang=lang, reduced="reduce")
    try:
        load_demo(page)
        page.wait_for_selector("#pairs:not([hidden])")
        text = page.inner_text("#pairs")
        assert "Нурлан" in text and "Айгерим" in text
        assert ("мёртвая петля" if lang == "ru" else "өлі тұзақ") in text
        assert not errors, errors
    finally:
        ctx.close()


# ---------------------------------------------------------------- «Скрыть имена»

DEMO_NAMES = ("Айгерим", "Нурлан", "Дана", "Ерлан", "Мадина")
NAMES_JS = """() => {
  const sel = ['#help-first', '#students-body', '#pairs', '#student-card:not([hidden])', '#errmap', '#lessons',
               '#journal-list', '#plan:not([hidden])'];
  return sel.map((s) => document.querySelector(s)).filter(Boolean).map((el) => el.textContent).join('\\n');
}"""


def test_names_toggle_markup_and_texts():
    ru, kk = i18n("ru"), i18n("kk")
    assert ru["names_hide"] == "Скрыть имена" and kk["names_hide"] == "Аттарды жасыру"
    assert ru["alias"] == "Ученик {i}" and kk["alias"] == "{i}-оқушы"
    html = (WEB / "teacher.html").read_text(encoding="utf-8")
    assert re.search(r'<button[^>]*id="names-btn"[^>]*aria-pressed="false"', html)
    assert re.search(r'<button[^>]*id="plan-names"[^>]*aria-pressed="false"', html)
    assert "const NAMES_KEY = 'tutor.teacher.hideNames';" in JS and "sessionStorage.setItem(NAMES_KEY" in JS
    # отчёт CSV — с настоящими именами (файл учителя), пары и план считаются по ним же
    fn = JS[JS.index("function exportCsv()"):]
    assert "personName" not in fn[:fn.index("\n  }\n")]
    pure = JS[JS.index("/* pure:begin */"):JS.index("/* pure:end */")]
    assert "personName" not in pure


@pytest.mark.parametrize("lang,alias", [("ru", "Ученик "), ("kk", "-оқушы")])
def test_hide_names_everywhere(browser, base_url, lang, alias):
    ctx, page, errors = open_page(browser, base_url, lang=lang, reduced="reduce")
    try:
        load_demo(page)
        page.click("#local")
        page.click("#lessons-demo")
        page.wait_for_selector("#lessons .hard-list li")
        page.click("#students-body .open-btn")  # карточка ученика и запись в журнале
        assert any(n in page.evaluate(NAMES_JS) for n in DEMO_NAMES)
        page.click("#names-btn")
        assert page.get_attribute("#names-btn", "aria-pressed") == "true"
        page.click("#plan-open")
        page.wait_for_selector("#plan:not([hidden]) .plan-people li")
        assert page.get_attribute("#plan-names", "aria-pressed") == "true"
        text = page.evaluate(NAMES_JS)
        assert not [n for n in DEMO_NAMES if n in text], text
        assert alias in text
        assert page.evaluate("() => sessionStorage.getItem('tutor.teacher.hideNames')") == "1"
        # обратно — из панели плана
        page.click("#plan-names")
        assert any(n in page.evaluate(NAMES_JS) for n in DEMO_NAMES)
        assert page.get_attribute("#names-btn", "aria-pressed") == "false"
        assert not errors, errors
    finally:
        ctx.close()


def test_aliases_numbered_by_first_appearance(browser, base_url):
    ctx, page, errors = open_page(browser, base_url, lang="ru", reduced="reduce")
    try:
        page.evaluate("() => sessionStorage.setItem('tutor.teacher.hideNames', '1')")
        page.reload()
        load_demo(page)
        names = page.eval_on_selector_all("#students-body td.name", "els => els.map((e) => e.textContent)")
        # в файле по порядку: Айгерим, Нурлан, Дана, Ерлан, Мадина; в таблице — по доле верных
        assert names == ["Ученик 3", "Ученик 4", "Ученик 5", "Ученик 1", "Ученик 2"], names
        assert not errors, errors
    finally:
        ctx.close()


def test_projector_hides_names_by_default(browser, base_url):
    ctx, page, errors = open_page(browser, base_url, lang="kk", reduced="reduce", storage={"tutor.projector": "1"})
    try:
        load_demo(page)
        text = page.evaluate(NAMES_JS)
        assert not [n for n in DEMO_NAMES if n in text] and "1-оқушы" in text
        assert page.get_attribute("#names-btn", "aria-pressed") == "true"
        # учитель показал имена — выбор сильнее режима проектора и живёт до закрытия вкладки
        page.click("#names-btn")
        page.reload()
        load_demo(page)
        assert any(n in page.evaluate(NAMES_JS) for n in DEMO_NAMES)
        assert not errors, errors
    finally:
        ctx.close()


# ---------------------------------------------------------------- план и листок: панель и блок в конце

def test_plan_buttons_in_bar_and_at_bottom():
    html = (WEB / "teacher.html").read_text(encoding="utf-8")
    hero = html[html.index('<div class="page-hero-actions'):html.index("</section>", html.index("page-hero-actions"))]
    assert 'id="plan-open"' not in hero and 'id="sheet-open"' not in hero
    bar = html[html.index('id="class-actions"'):]
    bar = bar[:bar.index("</div>")]
    assert all(f'id="{i}"' in bar for i in ("plan-open", "sheet-open", "names-btn"))
    assert 'id="plan-open-end"' in html and 'id="sheet-open-end"' in html
    tail = CSS[CSS.index("/* ---------- План и листок: панель"):]
    assert "position: sticky;" in tail and "top: calc(var(--hdr-h, 60px) / var(--page-zoom, 1));" in tail
    assert "--page-zoom: 1.28;" in (WEB / "projector.css").read_text(encoding="utf-8")


@pytest.mark.parametrize("viewport,sticky", [({"width": 1366, "height": 768}, True), ({"width": 390, "height": 844}, False)])
def test_plan_bar_sticky_on_wide_screen(browser, base_url, viewport, sticky):
    ctx, page, errors = open_page(browser, base_url, viewport=viewport, reduced="reduce")
    try:
        load_demo(page)
        page.evaluate("() => document.getElementById('pairs').scrollIntoView()")
        page.wait_for_timeout(200)
        got = page.evaluate("""() => {
          const bar = document.getElementById('class-actions').getBoundingClientRect();
          const head = document.querySelector('.topbar').getBoundingClientRect();
          const end = document.getElementById('next');
          return { top: bar.top, bottom: bar.bottom, head: head.bottom, visible: bar.bottom > 0,
                   end: !!end.getClientRects().length,
                   stick: parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--stick-h')) };
        }""")
        if sticky:
            assert got["visible"] and abs(got["top"] - got["head"]) <= 1, got
            assert not got["end"] and abs(got["stick"] - got["bottom"]) <= 1, got
        else:
            assert not got["visible"] and got["end"], got
            page.click("#plan-open-end")
            page.wait_for_selector("#plan:not([hidden])")
        assert not errors, errors
    finally:
        ctx.close()


def test_plan_bar_under_header_in_projector(browser, base_url):
    ctx, page, errors = open_page(browser, base_url, viewport={"width": 1920, "height": 1080}, reduced="reduce",
                                  storage={"tutor.projector": "1"})
    try:
        load_demo(page)
        page.evaluate("() => document.getElementById('pairs').scrollIntoView()")
        page.wait_for_timeout(200)
        top, head = page.evaluate("""() => [document.getElementById('class-actions').getBoundingClientRect().top,
                                            document.querySelector('.topbar').getBoundingClientRect().bottom]""")
        assert abs(top - head) <= 1.5, (top, head)
        assert not errors, errors
    finally:
        ctx.close()


# ---------------------------------------------------------------- подписи отчёта CSV: как на экране

def test_csv_labels_match_screen_and_server():
    """Колонки отчёта названы так же, как на экране: «Разбор репетитора» / «Репетитор талдауы» (sumDiag),
    «Нужна поддержка» / «Қолдау керек» (чип у ученика) — одинаково в браузере и на сервере."""
    from app.classroom import LABELS
    block = JS[JS.index("/* csv:begin */"):JS.index("/* csv:end */")]
    ru, kk = i18n("ru"), i18n("kk")
    phrases = (WEB / "phrases.js").read_text(encoding="utf-8")
    assert 'sumDiag: "Разбор репетитора"' in phrases and 'sumDiag: "Репетитор талдауы"' in phrases
    for ui, diag in (("ru", "Разбор репетитора"), ("kk", "Репетитор талдауы")):
        assert LABELS[ui]["diagnosis"] == diag and f"diagnosis: '{diag}'" in block
        help_word = (ru if ui == "ru" else kk)["support"]
        assert LABELS[ui]["needs_help"] == help_word and f"needs_help: '{help_word}'" in block
    assert "Диагноз" not in block and "Көмек керек" not in block and "Нужна помощь" not in block


@pytest.mark.parametrize("head", ["№;id;Ученик;Задача;Ответ ученика;Верно;Диагноз",
                                  "№;id;Оқушы;Есеп;Оқушының жауабы;Дұрыс;Диагноз"])
def test_old_report_with_diagnosis_column_still_recognized(client, head):
    """Отчёт, скачанный до переименования колонки («Диагноз»), загруженный обратно, узнаётся как отчёт."""
    body = ("﻿" + head + "\r\n1;;Аня;2+2;5;нет;x\r\n").encode("utf-8")
    new = client.post("/class/check?ui_lang=ru", content=body, headers={"Content-Type": "text/csv"}).json()
    report = client.post("/class/check?format=csv&sep=semicolon&ui_lang=ru",
                         content=b"task,correct_answer,student_answer\n2+2,4,5\n",
                         headers={"Content-Type": "text/csv"}).content
    fresh = client.post("/class/check?ui_lang=ru", content=report, headers={"Content-Type": "text/csv"}).json()
    hint = fresh["message"].split(". ", 1)[1]
    assert new["error"] == "columns" and new["message"].endswith(hint)


def test_kk_wording_fixes():
    kk = i18n("kk")
    assert kk["print_title"] == "Сынып бойынша қорытынды · Жол"
    assert kk["log_template"] == "CSV шаблоны жүктеп алынды" and kk["log_export"].endswith("жүктеп алынды")
    assert kk["dyn_lead"].startswith("Оқушының әр сабақта бірден шығарған есептерінің саны. Төменде")
    block = JS[JS.index("/* template:begin */"):JS.index("/* template:end */")]
    assert "'Нұрлан;" in block and "Нурлан" not in block
