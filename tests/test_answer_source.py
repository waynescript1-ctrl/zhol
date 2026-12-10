"""Откуда разбор: «модель», «эталон» или «шаблон».

POST /demo/tutor ставит X-Tutor-Source: model | reference | template и, как POST /tutor,
X-Tutor-Fallback: 1 для любого ответа не от модели. Тело ответа то же. На листе разбора —
метка «Ответ: …» / «Жауап: …» на языке интерфейса (web/app.js, sourceTag); проверка в браузере —
через Playwright, если он установлен."""
from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.demo import answer_source
from app.tutor import TutorAnswer

ROOT = Path(__file__).resolve().parent.parent
GOOD = TutorAnswer("Знак перепутан при переносе слагаемого.", ["Перенеси 5 вправо.", "Раздели на 2."],
                   "Что меняется при переносе через знак «=»?")
SAMPLE = {"sample_id": "2", "student_answer": "18"}


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


class _Model:   # любой бэкенд, кроме RuleBackend
    pass


def _fake_answer(srv, stats):
    """tutor.answer, который, как настоящий, пишет last_stats в поток вызова."""
    def answer(row):
        srv.tutor._tls.stats = dict(stats)
        return GOOD, ""
    return answer


def test_rule_backend_is_template(client):
    r = client.post("/demo/tutor", json=SAMPLE)
    assert r.status_code == 200
    assert r.headers["X-Tutor-Source"] == "template"
    assert r.headers["X-Tutor-Fallback"] == "1"
    assert set(r.json()) == {"diagnosis", "hint_steps", "check_question"}


FIELDS = {"diagnosis", "hint_steps", "check_question"}


def test_bodies_have_exactly_three_fields(client):
    """Источник — только в заголовках: тела /demo/tutor и /tutor — ровно три поля по ТЗ."""
    demo = client.post("/demo/tutor", json=SAMPLE)
    tutor = client.post("/tutor", json={"subject": "math", "language": "ru", "task": "2x + 5 = 13",
                                        "correct_answer": "4", "student_answer": "9"})
    assert set(demo.json()) == FIELDS and set(tutor.json()) == FIELDS


def test_reference_lookup(client, monkeypatch):
    import app.server as srv
    monkeypatch.setattr(srv.tutor, "backend", _Model())
    monkeypatch.setattr(srv.tutor, "answer", _fake_answer(srv, {"fallback": True, "ref_lookup": True, "ref_fields": 0}))
    r = client.post("/demo/tutor", json=SAMPLE)
    assert r.headers["X-Tutor-Source"] == "reference"
    assert r.headers["X-Tutor-Fallback"] == "1"
    assert r.json() == GOOD.to_dict()


def test_model_answer(client, monkeypatch):
    import app.server as srv
    monkeypatch.setattr(srv.tutor, "backend", _Model())
    monkeypatch.setattr(srv.tutor, "answer", _fake_answer(srv, {"fallback": False}))
    r = client.post("/demo/tutor", json=SAMPLE)
    assert r.headers["X-Tutor-Source"] == "model"
    assert "X-Tutor-Fallback" not in r.headers
    assert r.json() == GOOD.to_dict()


def test_model_fallback_is_template(client, monkeypatch):
    import app.server as srv
    monkeypatch.setattr(srv.tutor, "backend", _Model())
    monkeypatch.setattr(srv.tutor, "answer", _fake_answer(srv, {"fallback": True}))
    r = client.post("/demo/tutor", json=SAMPLE)
    assert r.headers["X-Tutor-Source"] == "template" and r.headers["X-Tutor-Fallback"] == "1"


def test_answer_source_rules():
    class T:
        backend = _Model()
        last_stats = None
    t = T()
    assert answer_source(t, GOOD) == "model"
    assert answer_source(t, None) == "template"
    t.last_stats = {"fallback": True}
    assert answer_source(t, GOOD) == "template"
    t.last_stats = {"fallback": True, "ref_lookup": True}
    assert answer_source(t, GOOD) == "reference"


def _source_strings() -> list[tuple[str, str]]:
    """Строки меток из web/phrases.js в порядке файла: сначала словарь kk, потом ru."""
    src = (ROOT / "web" / "phrases.js").read_text(encoding="utf-8")
    return re.findall(r"^\s{4}(src(?:Model|Ref|Tpl)(?:Note)?):\s*\"([^\"]+)\"", src, re.M)


def test_ru_kk_strings_parity():
    pairs = _source_strings()
    names = [k for k, _ in pairs]
    want = ["srcModel", "srcModelNote", "srcRef", "srcRefNote", "srcTpl", "srcTplNote"]
    assert sorted(names) == sorted(want * 2)          # каждая строка — и в kk, и в ru
    vals = dict()
    for k, v in pairs:
        vals.setdefault(k, []).append(v)
    assert vals["srcModel"] == ["Жауап: модель", "Ответ: модель"]
    assert vals["srcRef"] == ["Жауап: эталон", "Ответ: эталон"]
    assert vals["srcTpl"] == ["Жауап: шаблон", "Ответ: шаблон"]
    assert all(len(set(v)) == 2 for k, v in vals.items() if k.endswith("Note"))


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
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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


def _run(browser, base_url, lang, route=None, viewport=(1366, 768)):
    pg = browser.new_page(viewport={"width": viewport[0], "height": viewport[1]})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    if route:
        pg.route("**/demo/tutor", route)
    pg.add_init_script("try { localStorage.setItem('tutor.think', '0'); } catch (e) {}")
    pg.goto(base_url + "/")
    pg.click(f"#onboarding [data-lang={lang}]")
    pg.fill("#obName", "Айгерим")
    pg.click("#obSubmit")
    pg.locator("#sampleSelect option").first.wait_for(state="attached", timeout=10000)
    pg.click('[data-mode="explain"]')
    sid = pg.evaluate("""async (lang) => {
      const list = await (await fetch('/demo/samples')).json();
      return list.find((s) => s.language === lang && s.student_answer).id;
    }""", lang)
    pg.select_option("#sampleSelect", sid)
    pg.click("#exampleBtn")
    pg.click("#runBtn")
    tag = pg.locator(".entry.diag .src-tag")
    tag.wait_for(timeout=20000)
    info = pg.evaluate("""() => {
      const t = document.querySelector('.entry.diag .src-tag');
      const vis = t.firstChild.textContent.trim();
      const r = t.getBoundingClientRect();
      const over = [...document.querySelectorAll('.entry.diag button, .tail button')].some((b) => {
        const q = b.getBoundingClientRect();
        return q.width && !(q.right <= r.left || q.left >= r.right || q.bottom <= r.top || q.top >= r.bottom);
      });
      return { vis, title: t.title, src: t.dataset.src, fs: parseFloat(getComputedStyle(t).fontSize), over,
               overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth };
    }""")
    pg.close()
    return info, errors


def _with_headers(headers, body_extra=None):
    def handle(route):
        resp = route.fetch()
        body = resp.json()
        if body_extra:
            body.update(body_extra)
        route.fulfill(status=200, headers={"content-type": "application/json", **headers}, json=body)
    return handle


@pytest.mark.parametrize("lang,text", [("ru", "Ответ: шаблон"), ("kk", "Жауап: шаблон")])
@pytest.mark.parametrize("viewport", [(390, 844), (1366, 768)])
def test_tag_on_rule_backend(base_url, browser, lang, text, viewport):
    info, errors = _run(browser, base_url, lang, viewport=viewport)
    assert info["vis"] == text and info["src"] == "template"
    assert "train.csv" not in info["title"] and info["title"]
    assert info["fs"] >= 12 and not info["over"] and info["overflow"] <= 0
    assert not errors


@pytest.mark.parametrize("lang,headers,extra,text,src", [
    ("ru", {"X-Tutor-Source": "reference", "X-Tutor-Fallback": "1"}, None, "Ответ: эталон", "reference"),
    ("kk", {"X-Tutor-Source": "model"}, None, "Жауап: модель", "model"),
    # источник — только в заголовках: поле "source" в теле не учитывается
    ("ru", {"X-Tutor-Fallback": "1"}, {"source": "reference"}, "Ответ: шаблон", "template"),
    # только X-Tutor-Fallback: 1 — шаблон; без заголовков — модель
    ("kk", {"X-Tutor-Fallback": "1"}, None, "Жауап: шаблон", "template"),
    ("ru", {}, None, "Ответ: модель", "model"),
])
def test_tag_follows_server(base_url, browser, lang, headers, extra, text, src):
    info, errors = _run(browser, base_url, lang, route=_with_headers(headers, extra))
    assert info["vis"] == text and info["src"] == src
    assert not errors
